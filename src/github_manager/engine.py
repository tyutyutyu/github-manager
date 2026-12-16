"""Evaluate rules against repositories and turn fixes into one pull request per repository.

Setting and ruleset fixes are not files: they are applied to the repository directly.
"""

import contextlib
import difflib
import traceback
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from fnmatch import fnmatchcase
from typing import Any, NamedTuple, Protocol

from github_manager.config import Config
from github_manager.github import GitHubError, PullRequest, Repo
from github_manager.rules import (
    AgentFiles,
    Finding,
    FindingKind,
    RepoRuleset,
    RequiredCheckChanges,
    required_contexts,
    ruleset_matches,
)
from github_manager.rules.base import COMMON_PROFILE, Rule


class GitHubApi(Protocol):
    def list_repos(self, owner: str) -> list[Repo]: ...
    def branch_sha(self, repo: str, branch: str) -> str | None: ...
    def compare(self, repo: str, base: str, head: str) -> tuple[int, int, set[str]]: ...
    def tree_paths(self, repo: str, sha: str) -> set[str] | None: ...
    def read_file(self, repo: str, path: str, ref: str) -> str | None: ...
    def file_exists(self, repo: str, path: str, ref: str) -> bool: ...
    def read_default_file(self, repo: str, path: str) -> str | None: ...
    def repo_exists(self, repo: str) -> bool: ...
    def reset_branch(self, repo: str, branch: str, sha: str, *, exists: bool) -> None: ...
    def delete_branch(self, repo: str, branch: str) -> None: ...
    def commit_files(
        self, repo: str, branch: str, head_sha: str, message: str, files: dict[str, str]
    ) -> str: ...
    def find_open_pr(self, repo: str, branch: str) -> PullRequest | None: ...
    def create_pr(self, repo: str, base: str, head: str, title: str, body: str) -> PullRequest: ...
    def update_pr(self, repo: str, number: int, title: str, body: str) -> None: ...
    def enable_auto_merge(self, repo: str, pull: PullRequest) -> None: ...
    def disable_auto_merge(self, repo: str, pull: PullRequest) -> None: ...
    def merge_state(self, repo: str, pull: PullRequest) -> str: ...
    def merge_pr(self, repo: str, number: int) -> None: ...
    def close_pr(self, repo: str, number: int, comment: str) -> None: ...
    def repo_settings(self, repo: str) -> dict[str, Any]: ...
    def update_repo_settings(self, repo: str, settings: dict[str, Any]) -> None: ...
    def list_rulesets(self, repo: str) -> list[dict[str, Any]] | None: ...
    def get_ruleset(self, repo: str, ruleset_id: int) -> dict[str, Any]: ...
    def create_ruleset(self, repo: str, payload: dict[str, Any]) -> dict[str, Any]: ...
    def update_ruleset(
        self, repo: str, ruleset_id: int, payload: dict[str, Any]
    ) -> dict[str, Any]: ...


# The `mergeStateStatus` of a pull request that can be merged right away; GitHub refuses
# to enable auto-merge on such a pull request.
MERGEABLE_NOW = "CLEAN"
VERIFY_NOT_REQUIRED = "not enabled: verify is not required"
AUTO_MERGE_CANCELLED = "cancelled: the ruleset does not require verify"
# Only this required workflow check makes a repository eligible for auto-merge.
VERIFY_CHECK = "verify"
# The commit is made on `<branch>-staging`, then the branch is moved onto it in one step: a pull
# request whose head equals the base for a moment is closed by GitHub. A hyphen, not a slash,
# because a ref cannot be both `a/b` and `a/b/c`.
STAGING_SUFFIX = "-staging"


class Outcome(StrEnum):
    COMPLIANT = "compliant"
    NEEDS_FIX = "needs fix"
    SKIPPED = "skipped"
    PR_CREATED = "pull request created"
    PR_UPDATED = "pull request updated"
    PR_UP_TO_DATE = "pull request up to date"
    PR_CLOSED = "obsolete pull request closed"
    SETTINGS_UPDATED = "settings updated"
    ERROR = "error"


@dataclass(frozen=True)
class RulesetChange:
    name: str
    ruleset_id: int | None  # None: the ruleset does not exist yet
    payload: dict[str, Any]
    check_changes: RequiredCheckChanges


@dataclass(frozen=True)
class RepoReport:
    repo: str
    outcome: Outcome
    findings: list[Finding] = field(default_factory=list)
    diffs: list[str] = field(default_factory=list)
    detail: str = ""
    auto_merge: str = ""  # what happened to auto-merge; empty when it was not considered
    profile: str = COMMON_PROFILE
    # One entry for each ruleset a fix would create or change.
    check_changes: tuple[RequiredCheckChanges, ...] = ()

    @property
    def manual_findings(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.kind is FindingKind.MANUAL]


class _PullRequestSync(NamedTuple):
    """The result of the pull request sync: outcome, detail and the open pull request, if any."""

    outcome: Outcome
    detail: str
    pull: PullRequest | None


class _Applied(NamedTuple):
    """One rule applied to a workspace."""

    findings: list[Finding]
    paths: frozenset[str]


class RepoFileCache:
    """Files of other repositories, read once per run and shared by every workspace."""

    def __init__(self) -> None:
        self._files: dict[tuple[str, str], str | None] = {}
        self._exists: dict[str, bool] = {}

    def read(self, api: GitHubApi, repo: str, path: str) -> str | None:
        key = (repo, path)
        if key not in self._files:
            self._files[key] = api.read_default_file(repo, path)
        return self._files[key]

    def exists(self, api: GitHubApi, repo: str) -> bool:
        key = repo.lower()
        if key not in self._exists:
            self._exists[key] = api.repo_exists(repo)
        return self._exists[key]


class RemoteWorkspace:
    """Files of one commit and the repository settings, read lazily, with local
    changes layered on top."""

    def __init__(
        self,
        api: GitHubApi,
        repo: str,
        sha: str,
        default_branch: str,
        repo_files: RepoFileCache | None = None,
    ) -> None:
        self._api = api
        self._repo_files = repo_files or RepoFileCache()
        self._repo = repo
        self._sha = sha
        self.default_branch = default_branch
        self._paths = api.tree_paths(repo, sha)
        self._original: dict[str, str | None] = {}
        self._looked_up: dict[str, bool] = {}  # `file_exists` answers the tree could not give
        self._written: dict[str, str] = {}
        self._rule_paths: set[str] = set()  # written by the rule being applied
        self._settings: dict[str, Any] | None = None
        self._changed_settings: dict[str, Any] = {}
        self._rulesets: list[dict[str, Any]] | None = None
        self._rulesets_read = False
        self._changed_rulesets: dict[str, RulesetChange] = {}

    @property
    def full_name(self) -> str:
        return self._repo

    def branch_exists(self, branch: str) -> bool:
        return self._api.branch_sha(self._repo, branch) is not None

    def original(self, path: str) -> str | None:
        if path not in self._original:
            if self._paths is not None and path not in self._paths:
                self._original[path] = None
            else:
                self._original[path] = self._api.read_file(self._repo, path, self._sha)
        return self._original[path]

    def read(self, path: str) -> str | None:
        return self._written[path] if path in self._written else self.original(path)

    def file_exists(self, path: str) -> bool:
        if path in self._written:
            return True
        if self._paths is not None:
            return path in self._paths
        if path not in self._looked_up:
            self._looked_up[path] = self._api.file_exists(self._repo, path, self._sha)
        return self._looked_up[path]

    def read_repo_file(self, repo: str, path: str) -> str | None:
        return self._repo_files.read(self._api, repo, path)

    def repo_exists(self, repo: str) -> bool:
        return self._repo_files.exists(self._api, repo)

    def write(self, path: str, content: str) -> None:
        self._written[path] = content
        self._rule_paths.add(path)

    def apply(self, rule: Rule) -> _Applied:
        """The findings of `rule` and the paths it wrote."""
        self._rule_paths = set()
        findings = rule.apply(self)
        return _Applied(findings, frozenset(self._rule_paths))

    def try_apply(self, rule: Rule) -> _Applied:
        """Like `apply`, but the pending files stay as they were."""
        pending = dict(self._written)
        try:
            return self.apply(rule)
        finally:
            self._written = pending

    def paths(self, prefix: str) -> list[str] | None:
        if self._paths is None:
            return None
        return sorted(
            path for path in self._paths | self._written.keys() if path.startswith(prefix)
        )

    def original_paths(self, prefix: str) -> list[str] | None:
        if self._paths is None:
            return None
        return sorted(path for path in self._paths if path.startswith(prefix))

    def setting(self, name: str) -> Any:
        if self._settings is None:
            self._settings = self._api.repo_settings(self._repo)
        original = self._settings.get(name)
        if name not in self._changed_settings:
            return original
        return _merged(original, self._changed_settings[name])

    def change_setting(self, name: str, value: Any) -> None:
        self._changed_settings[name] = _merged(self._changed_settings.get(name), value)

    def setting_changes(self) -> dict[str, Any]:
        current = self._settings or {}
        return {
            name: value
            for name, value in sorted(self._changed_settings.items())
            if _differs(current.get(name), value)
        }

    def rulesets(self) -> list[dict[str, Any]] | None:
        if not self._rulesets_read:
            self._rulesets = self._api.list_rulesets(self._repo)
            self._rulesets_read = True
        return self._rulesets

    def ruleset(self, ruleset_id: int) -> dict[str, Any]:
        return self._api.get_ruleset(self._repo, ruleset_id)

    def change_ruleset(
        self,
        name: str,
        ruleset_id: int | None,
        payload: dict[str, Any],
        check_changes: RequiredCheckChanges,
    ) -> None:
        self._changed_rulesets[name] = RulesetChange(name, ruleset_id, payload, check_changes)

    def ruleset_changes(self) -> list[RulesetChange]:
        return [change for _, change in sorted(self._changed_rulesets.items())]

    def changes(self) -> dict[str, str]:
        return {
            path: content
            for path, content in sorted(self._written.items())
            if content != self.original(path)
        }

    def diff(self, path: str) -> str:
        before = (self.original(path) or "").splitlines(keepends=True)
        after = self._written[path].splitlines(keepends=True)
        return "".join(difflib.unified_diff(before, after, f"a/{path}", f"b/{path}"))


def _merged(base: Any, value: Any) -> Any:
    """`value` on top of `base`; nested dicts (e.g. `security_and_analysis`) merge per key."""
    if isinstance(base, dict) and isinstance(value, dict):
        return {**base, **value}
    return value


def _differs(current: Any, wanted: Any) -> bool:
    """Value inequality; for a nested dict only the requested keys count."""
    if isinstance(wanted, dict):
        if not isinstance(current, dict):
            return True
        return any(_differs(current.get(key), value) for key, value in wanted.items())
    return current != wanted


def select_repos(
    api: GitHubApi, config: Config, only: list[str], owners: list[str] | None = None
) -> list[Repo]:
    """Repositories in scope, across every configured owner.

    `only` entries are `owner/name` or a bare `name` that must be unambiguous;
    `owners` limits the run to some of the configured owners.
    """
    configured = {owner.lower(): owner for owner in config.owners}
    unknown_owners = sorted({owner for owner in owners or [] if owner.lower() not in configured})
    if unknown_owners:
        raise GitHubError(f"owners not in the configuration: {', '.join(unknown_owners)}")
    wanted = {owner.lower() for owner in owners} if owners else set(configured)
    repos = [
        repo for key, owner in configured.items() if key in wanted for repo in api.list_repos(owner)
    ]

    picked = _pick_repos(repos, only)
    return [
        repo
        for repo in sorted(repos, key=lambda repo: repo.full_name.lower())
        if (not only or repo.full_name in picked)
        and not (repo.archived or (repo.fork and not config.include_forks))
        and not _excluded(repo, config.exclude)
    ]


def _pick_repos(repos: list[Repo], only: list[str]) -> set[str]:
    picked: set[str] = set()
    for entry in only:
        key = entry.lower()
        field = "full_name" if "/" in key else "name"
        matches = [repo.full_name for repo in repos if getattr(repo, field).lower() == key]
        if not matches:
            raise GitHubError(f"unknown repository: {entry}")
        if len(matches) > 1:
            raise GitHubError(f"ambiguous repository {entry}: {', '.join(sorted(matches))}")
        picked.update(matches)
    return picked


class ProfileConflictError(Exception):
    """More than one profile matches the repository."""

    def __init__(self, profiles: list[str]) -> None:
        self.profiles = sorted(profiles)
        super().__init__(f"conflicting profiles: {', '.join(self.profiles)}")


def resolve_profile(config: Config, repo: Repo) -> str:
    """The one profile of `repo`: the defined profile whose pattern matches its name or
    OWNER/NAME, `common` when none does; several matching profiles are an error."""
    matching = [name for name, patterns in config.profiles.items() if _excluded(repo, patterns)]
    if len(matching) > 1:
        raise ProfileConflictError(matching)
    return matching[0] if matching else COMMON_PROFILE


def _rule_applies(rule: Rule, repo: Repo, profile: str) -> bool:
    return profile in rule.profiles and rule.applies_to(repo.name, repo.full_name)


def _excluded(repo: Repo, patterns: list[str]) -> bool:
    return any(
        fnmatchcase(repo.name, pattern) or fnmatchcase(repo.full_name, pattern)
        for pattern in patterns
    )


@dataclass(frozen=True)
class _Evaluation:
    """The rules applied to one repository: the report, plus what the fix steps need."""

    report: RepoReport
    workspace: RemoteWorkspace
    base_sha: str
    changes: dict[str, str]


def process_repo(
    api: GitHubApi,
    config: Config,
    repo: Repo,
    *,
    fix: bool,
    repo_files: RepoFileCache | None = None,
) -> RepoReport:
    """Report of one repository; any error only fails this repository.

    An error in the fix steps keeps the findings and diffs of the evaluation.
    """
    try:
        profile = resolve_profile(config, repo)
    except ProfileConflictError as exc:
        unresolved = ", ".join(exc.profiles)
        return RepoReport(repo.full_name, Outcome.ERROR, detail=str(exc), profile=unresolved)
    collision = _branch_collision(config, repo)
    if collision is not None:
        return RepoReport(repo.full_name, Outcome.ERROR, detail=collision, profile=profile)
    try:
        evaluation = _evaluate(api, config, repo, profile, repo_files)
    except Exception as exc:
        return RepoReport(repo.full_name, Outcome.ERROR, detail=_error_detail(exc), profile=profile)
    if isinstance(evaluation, RepoReport):
        return evaluation
    if not fix:
        return evaluation.report
    try:
        return _fix(api, config, repo, evaluation)
    except Exception as exc:
        return replace(evaluation.report, outcome=Outcome.ERROR, detail=_error_detail(exc))


def _staging_branch(branch: str) -> str:
    return f"{branch}{STAGING_SUFFIX}"


def _branch_collision(config: Config, repo: Repo) -> str | None:
    """Why the configured branch is unsafe here: the engine force-resets and deletes it."""
    staging = _staging_branch(config.branch)
    if repo.default_branch == config.branch:
        return f"configured branch '{config.branch}' is the default branch"
    if repo.default_branch == staging:
        return f"staging branch '{staging}' of '{config.branch}' is the default branch"
    return None


def _error_detail(exc: Exception) -> str:
    """The report detail of a failed repository; an unexpected error also gets a traceback."""
    if isinstance(exc, GitHubError):
        return str(exc)
    traceback.print_exception(exc)
    return f"unexpected {type(exc).__name__}: {exc}"


def _evaluate(
    api: GitHubApi,
    config: Config,
    repo: Repo,
    profile: str,
    repo_files: RepoFileCache | None,
) -> _Evaluation | RepoReport:
    """Apply the rules.

    A repository without commits or with conflicting rules gets a ready report.
    """
    base_sha = api.branch_sha(repo.full_name, repo.default_branch)
    if base_sha is None:
        return RepoReport(
            repo.full_name, Outcome.SKIPPED, detail="empty repository", profile=profile
        )

    workspace = RemoteWorkspace(api, repo.full_name, base_sha, repo.default_branch, repo_files)
    rules = [rule for rule in config.rules if _rule_applies(rule, repo, profile)]
    findings, writers = _apply_rules(rules, workspace)
    changes = workspace.changes()
    report = RepoReport(
        repo.full_name,
        Outcome.NEEDS_FIX if findings else Outcome.COMPLIANT,
        findings=findings,
        diffs=[workspace.diff(path) for path in changes],
        profile=profile,
        check_changes=tuple(change.check_changes for change in workspace.ruleset_changes()),
    )
    conflict = _rule_conflict(rules, workspace, writers)
    if conflict:
        # A fix writes nothing here, so there is no ruleset preview either.
        return replace(report, outcome=Outcome.ERROR, detail=conflict, check_changes=())
    return _Evaluation(report, workspace, base_sha, changes)


def _apply_rules(
    rules: list[Rule], workspace: RemoteWorkspace
) -> tuple[list[Finding], dict[str, set[str]]]:
    """The findings in config order, and the ids of the rules that wrote each path."""
    applied = {id(rule): workspace.apply(rule) for rule in sorted(rules, key=_apply_order)}
    writers: dict[str, set[str]] = {}
    for rule in rules:
        for path in applied[id(rule)].paths:
            writers.setdefault(path, set()).add(rule.id)
    return [finding for rule in rules for finding in applied[id(rule)].findings], writers


def _apply_order(rule: Rule) -> int:
    """Agent files run after the other rules, so they see a pending `AGENTS.md`; ruleset
    rules run last, so they see every pending write."""
    if isinstance(rule, RepoRuleset):
        return 2
    return 1 if isinstance(rule, AgentFiles) else 0


def _rule_conflict(
    rules: list[Rule], workspace: RemoteWorkspace, writers: dict[str, set[str]]
) -> str:
    """Why the file rules cannot all be satisfied together; empty when they can.

    Every rule that writes files is tried again on the pending files: one that still wants
    a change was undone by another rule, so the repository could never become compliant.
    """
    conflicts: dict[str, set[str]] = {}
    for rule in rules:
        if not rule.writes_files:
            continue
        again = workspace.try_apply(rule)
        if any(finding.kind is FindingKind.PULL_REQUEST for finding in again.findings):
            for path in again.paths:
                conflicts.setdefault(path, set(writers.get(path, ()))).add(rule.id)
    return "; ".join(
        f"conflicting rules for {path}: {', '.join(sorted(ids))}"
        for path, ids in sorted(conflicts.items())
    )


def _fix(api: GitHubApi, config: Config, repo: Repo, evaluation: _Evaluation) -> RepoReport:
    """Pull request, settings, rulesets and auto-merge; returns a new report."""
    workspace = evaluation.workspace
    sync = _sync_pull_request(
        api, config, repo, evaluation.base_sha, evaluation.report, evaluation.changes
    )
    outcome, pull = sync.outcome, sync.pull
    cancelled = _cancel_unguarded_auto_merge(api, config, repo, evaluation, pull)
    try:
        applied = _apply_direct_changes(api, repo.full_name, workspace)
    except Exception as exc:
        if not cancelled:
            raise
        # The request is already off, which the error report must not hide.
        return replace(
            evaluation.report,
            outcome=Outcome.ERROR,
            detail=_error_detail(exc),
            auto_merge=cancelled,
        )
    if applied and outcome is Outcome.NEEDS_FIX:
        outcome = Outcome.SETTINGS_UPDATED
    report = replace(evaluation.report, outcome=outcome, detail=sync.detail, auto_merge=cancelled)
    if config.auto_merge and pull is not None and not cancelled:
        report = replace(report, auto_merge=_auto_merge(api, config, repo, workspace, report, pull))
    return report


def _apply_direct_changes(api: GitHubApi, repo: str, workspace: RemoteWorkspace) -> bool:
    """Write the settings, then the rulesets; True when there was anything to write."""
    settings = workspace.setting_changes()
    if settings:
        api.update_repo_settings(repo, settings)
    rulesets = workspace.ruleset_changes()
    for change in rulesets:
        _apply_ruleset(api, repo, change)
    return bool(settings or rulesets)


def _cancel_unguarded_auto_merge(
    api: GitHubApi,
    config: Config,
    repo: Repo,
    evaluation: _Evaluation,
    pull: PullRequest | None,
) -> str:
    """Turn off a pending auto-merge request that `verify` will not guard after this run.

    Runs before the settings and the ruleset are written, and a failure stops the
    repository, so a ruleset is never weakened while the request is pending. `pull` is as
    read before the sync: a rebuilt branch may still have the request.
    """
    if pull is None or not pull.auto_merge or not _loses_verify_guard(config, repo, evaluation):
        return ""
    api.disable_auto_merge(repo.full_name, pull)
    return AUTO_MERGE_CANCELLED


def _loses_verify_guard(config: Config, repo: Repo, evaluation: _Evaluation) -> bool:
    """Whether a pending auto-merge request has to be cancelled.

    Where a managed ruleset requires `verify` now, one ruleset must require it both now and
    after this run, else the writes can leave the request unguarded. Where none does, the
    request is cancelled only with `auto_merge` on, when none will, and not among several
    managed rulesets of one name, which the run does not write.
    """
    workspace = evaluation.workspace
    pending = {change.name: change.payload for change in workspace.ruleset_changes()}
    rules = [
        rule
        for rule in config.rules
        if isinstance(rule, RepoRuleset) and _rule_applies(rule, repo, evaluation.report.profile)
    ]
    contexts = _verify_contexts(rules)
    before: set[str] = set()
    after: set[str] = set()
    ambiguous = False
    for rule in rules:
        name = rule.ruleset_name
        current = rule.current_rulesets(workspace)
        ambiguous = ambiguous or len(current) > 1
        if _requires_any(current, contexts):
            before.add(name)
        if _requires_any([pending[name]] if name in pending else current, contexts):
            after.add(name)
    if before:
        return not before & after
    return config.auto_merge and not after and not ambiguous


def _verify_contexts(rules: Iterable[RepoRuleset]) -> set[str]:
    """`verify` and `verify / <job>` of the trusted reusable workflow callers of the rules."""
    contexts = {VERIFY_CHECK}
    for rule in rules:
        if rule.required_workflow_check == VERIFY_CHECK:
            contexts |= rule.derivable_checks()
    return contexts


def _requires_any(rulesets: Iterable[dict[str, Any]], contexts: set[str]) -> bool:
    """True when one of the rulesets requires one of the status checks."""
    return any(required_contexts(ruleset) & contexts for ruleset in rulesets)


def _auto_merge(
    api: GitHubApi,
    config: Config,
    repo: Repo,
    workspace: RemoteWorkspace,
    report: RepoReport,
    pull: PullRequest,
) -> str:
    """Squash auto-merge of the pull request, only where the managed ruleset requires `verify`.

    Runs after the settings and the ruleset are applied; a failure is returned as text and
    never stops the repository.
    """
    name = repo.full_name
    try:
        if not _verify_required(config, repo, report.profile, workspace, report.findings):
            return VERIFY_NOT_REQUIRED
        # Only a pull request left untouched keeps its state; a rewritten branch may have lost it.
        if pull.auto_merge and report.outcome is Outcome.PR_UP_TO_DATE:
            return "already enabled"
        try:
            api.enable_auto_merge(name, pull)
        except GitHubError:
            if api.merge_state(name, pull) != MERGEABLE_NOW:
                raise
            # Every required condition, the `verify` check included, is met: merge right away.
            api.merge_pr(name, pull.number)
            return "merged (squash)"
        return "enabled (squash)"
    except GitHubError as exc:
        return f"failed: {exc}"


def _verify_required(
    config: Config, repo: Repo, profile: str, workspace: RemoteWorkspace, findings: list[Finding]
) -> bool:
    """True when a ruleset rule requires the `verify` check here and was fully applicable."""
    return any(
        rule.required_workflow_check == VERIFY_CHECK
        and rule.requires_workflow_check(workspace)
        and not any(
            finding.rule_id == rule.id and finding.kind is FindingKind.MANUAL
            for finding in findings
        )
        for rule in config.rules
        if isinstance(rule, RepoRuleset) and _rule_applies(rule, repo, profile)
    )


def _apply_ruleset(api: GitHubApi, repo: str, change: RulesetChange) -> None:
    """Create or replace the ruleset, then read it back; a failed write is never retried."""
    if change.ruleset_id is None:
        ruleset_id = api.create_ruleset(repo, change.payload)["id"]
    else:
        ruleset_id = change.ruleset_id
        api.update_ruleset(repo, ruleset_id, change.payload)
    if not ruleset_matches(api.get_ruleset(repo, ruleset_id), change.payload):
        raise GitHubError(f"ruleset {change.name} on {repo} differs from the request after saving")


def _sync_pull_request(
    api: GitHubApi,
    config: Config,
    repo: Repo,
    base_sha: str,
    report: RepoReport,
    changes: dict[str, str],
) -> _PullRequestSync:
    """Create, refresh or close the pull request; returns the open one, if any."""
    name, branch = repo.full_name, config.branch
    pull = api.find_open_pr(name, branch)
    branch_sha = api.branch_sha(name, branch)

    if not changes:
        if pull is None:
            return _PullRequestSync(report.outcome, "", None)
        api.close_pr(name, pull.number, "The default branch already satisfies the rules.")
        if branch_sha is not None:
            api.delete_branch(name, branch)
        return _PullRequestSync(Outcome.PR_CLOSED, pull.url, None)

    body = _pr_body(report)
    if (
        pull is not None
        and branch_sha is not None
        and _branch_matches(api, name, base_sha, branch_sha, changes)
    ):
        api.update_pr(name, pull.number, config.pr_title, body)
        return _PullRequestSync(Outcome.PR_UP_TO_DATE, pull.url, pull)

    file_findings = [
        finding for finding in report.findings if finding.kind is not FindingKind.DIRECT
    ]
    message = f"{config.commit_message}\n\n" + "\n".join(_finding_lines(file_findings))
    _rebuild_branch(api, name, branch, branch_sha, base_sha, message, changes)
    if pull is not None:
        api.update_pr(name, pull.number, config.pr_title, body)
        return _PullRequestSync(Outcome.PR_UPDATED, pull.url, pull)
    pull = api.create_pr(name, repo.default_branch, branch, config.pr_title, body)
    return _PullRequestSync(Outcome.PR_CREATED, pull.url, pull)


def _rebuild_branch(
    api: GitHubApi,
    repo: str,
    branch: str,
    branch_sha: str | None,
    base_sha: str,
    message: str,
    changes: dict[str, str],
) -> None:
    """Point `branch` at one new commit on top of base, without it ever equalling base.

    The signed commit needs an existing branch, so it is made on a temporary staging branch
    (reused when an interrupted run left it behind), which is always deleted afterwards.
    """
    staging = _staging_branch(branch)
    try:
        api.reset_branch(repo, staging, base_sha, exists=api.branch_sha(repo, staging) is not None)
        oid = api.commit_files(repo, staging, base_sha, message, changes)
        api.reset_branch(repo, branch, oid, exists=branch_sha is not None)
    except BaseException:
        # The original error matters; a failed cleanup must not hide it.
        with contextlib.suppress(GitHubError):
            api.delete_branch(repo, staging)
        raise
    api.delete_branch(repo, staging)


def _branch_matches(
    api: GitHubApi, repo: str, base_sha: str, branch_sha: str, changes: dict[str, str]
) -> bool:
    """True when the branch is exactly one commit on top of base carrying these changes."""
    ahead, behind, paths = api.compare(repo, base_sha, branch_sha)
    return (ahead, behind, paths) == (1, 0, set(changes)) and all(
        api.read_file(repo, path, branch_sha) == text for path, text in changes.items()
    )


def _finding_lines(findings: list[Finding]) -> list[str]:
    return [f"- {finding.rule_id}: {finding.message}" for finding in findings]


def _pr_body(report: RepoReport) -> str:
    fixed = [finding for finding in report.findings if finding.kind is FindingKind.PULL_REQUEST]
    settings = [finding for finding in report.findings if finding.kind is FindingKind.DIRECT]
    lines = [
        "This pull request was opened by **github-manager** to align the repository "
        "with the central rules.",
        "",
        "### Fixed",
        *_finding_lines(fixed),
    ]
    if settings:
        lines += ["", "### Repository settings (applied directly)", *_finding_lines(settings)]
    if report.manual_findings:
        lines += ["", "### Needs manual action", *_finding_lines(report.manual_findings)]
    lines += ["", "_The branch is regenerated on every run; do not push to it by hand._"]
    return "\n".join(lines)
