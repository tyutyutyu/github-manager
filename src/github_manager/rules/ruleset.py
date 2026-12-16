"""The default-branch ruleset rule."""

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, ClassVar, Self

from github_manager.rules.base import (
    Finding,
    FindingKind,
    Options,
    RequiredCheckChanges,
    Rule,
    Workspace,
)
from github_manager.rules.workflows import (
    WORKFLOWS_DIR,
    _trusted_caller_checks,
    _workflow_check_problem,
)

RULESET_PREFIX = "github-manager: "
RULESETS_UNAVAILABLE = (
    "rulesets are not available (a private repository on the GitHub Free plan: "
    "upgrade to GitHub Pro or make the repository public)"
)
CHECK_KEPT = "kept: the workflow files cannot be listed"
CHECK_NOT_ADDED = "not added: no workflow certainly runs it"


@dataclass(frozen=True, kw_only=True)
class RepoRuleset(Rule):
    """The default branch must be protected by a ruleset owned by github-manager.

    The ruleset is named `github-manager: <rule id>`; it forbids deleting and force
    pushing the default branch and requires a pull request that can only be squash
    merged, without bypass actors.
    `required_status_checks` maps repository globs (name or OWNER/NAME) to check names;
    a repository gets the union of the checks of every matching glob. Other rulesets are
    never touched. Fixes are applied to the repository directly, not by pull request.

    `required_workflow_check` names a check (e.g. `verify`) that is added to the required
    checks only when a workflow on the default branch certainly runs it on pull requests
    (see `workflow_check_problem`); otherwise a manual finding says what is missing, because
    a required check that never reports blocks every merge. When the workflow files cannot be
    listed, the workflow checks the managed ruleset already requires are kept: a failed listing
    does not prove that the workflow is gone.

    `reusable_workflow_checks` maps a reusable workflow (the `uses` value without its ref) to the
    job of that workflow that is the check. A job named `required_workflow_check` that calls such a
    workflow (non-empty ref, no matrix, a reliable `pull_request` trigger) is a trusted caller; it
    is looked for in the pending content (the default branch plus the writes of earlier rules).
    Where one exists, the required workflow checks are the callers' `<check> / <job>` and the
    plain `required_workflow_check` is not required.
    """

    type_name: ClassVar[str] = "repo_ruleset"
    writes_files: ClassVar[bool] = False

    required_status_checks: dict[str, list[str]] = field(default_factory=dict)
    strict_required_status_checks: bool = False
    required_workflow_check: str | None = None
    reusable_workflow_checks: dict[str, str] = field(default_factory=dict)

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        checks = options.table("required_status_checks", {})
        for pattern, names in checks.items():
            if not pattern:
                raise ValueError("'required_status_checks' patterns must not be empty")
            if (
                not isinstance(names, list)
                or not names
                or not all(isinstance(name, str) and name for name in names)
            ):
                raise ValueError(
                    f"'required_status_checks' {pattern!r} must be a non-empty list "
                    "of non-empty strings"
                )
        required_workflow_check = options.text("required_workflow_check", None)
        callers_given = options.has("reusable_workflow_checks")
        callers = _reusable_workflow_checks(
            options.table("reusable_workflow_checks", {}), required_workflow_check, callers_given
        )
        return cls(
            required_status_checks=checks,
            strict_required_status_checks=options.flag("strict_required_status_checks", False),
            required_workflow_check=required_workflow_check,
            reusable_workflow_checks=callers,
            **common,
        )

    @property
    def ruleset_name(self) -> str:
        return f"{RULESET_PREFIX}{self.id}"

    def checks_for(self, full_name: str) -> list[str]:
        name = full_name.split("/", 1)[-1]
        return sorted(
            {
                check
                for pattern, checks in self.required_status_checks.items()
                if fnmatchcase(name, pattern) or fnmatchcase(full_name, pattern)
                for check in checks
            }
        )

    def workflow_check_problem(self, workspace: Workspace) -> str | None:
        """Why the workflow check cannot be required in this repository; None when it can.

        Also None when the rule has no `required_workflow_check`: use `requires_workflow_check`
        to ask whether the check is required.
        """
        if self.required_workflow_check is None or self._caller_checks(workspace):
            return None
        return _workflow_check_problem(
            workspace, self.required_workflow_check, workspace.default_branch
        )

    def requires_workflow_check(self, workspace: Workspace) -> bool:
        """True when a workflow certainly runs the check, so the managed ruleset requires it.

        False where rulesets are not available, because then no ruleset requires it, and where
        the workflow files cannot be listed, even if the ruleset keeps the check.
        """
        return (
            self.required_workflow_check is not None
            and workspace.rulesets() is not None
            and self.workflow_check_problem(workspace) is None
        )

    def _caller_checks(self, workspace: Workspace) -> list[str]:
        """The checks of the trusted reusable workflow callers in the pending content."""
        if self.required_workflow_check is None:
            return []
        return _trusted_caller_checks(
            workspace,
            self.required_workflow_check,
            self.reusable_workflow_checks,
            workspace.default_branch,
        )

    def _checks(self, full_name: str, workflow_checks: list[str]) -> list[str]:
        return sorted({*self.checks_for(full_name), *workflow_checks})

    def payload(self, full_name: str, checks: list[str] | None = None) -> dict[str, Any]:
        """The ruleset body; `checks` defaults to the matching globs' checks."""
        rules: list[dict[str, Any]] = [
            {"type": "deletion"},
            {"type": "non_fast_forward"},
            {
                "type": "pull_request",
                "parameters": {
                    "required_approving_review_count": 0,
                    "dismiss_stale_reviews_on_push": False,
                    "require_code_owner_review": False,
                    "require_last_push_approval": False,
                    "required_review_thread_resolution": True,
                    "allowed_merge_methods": ["squash"],
                },
            },
        ]
        checks = self.checks_for(full_name) if checks is None else checks
        if checks:
            rules.append(
                {
                    "type": "required_status_checks",
                    "parameters": {
                        "strict_required_status_checks_policy": self.strict_required_status_checks,
                        "do_not_enforce_on_create": False,
                        "required_status_checks": [{"context": check} for check in checks],
                    },
                }
            )
        return {
            "name": self.ruleset_name,
            "target": "branch",
            "enforcement": "active",
            "bypass_actors": [],
            "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
            "rules": rules,
        }

    def apply(self, workspace: Workspace) -> list[Finding]:
        problem = self.workflow_check_problem(workspace)
        workflow_checks = self._caller_checks(workspace)
        if not workflow_checks and self.required_workflow_check is not None and problem is None:
            workflow_checks = [self.required_workflow_check]
        kept = self._kept_workflow_checks(workspace)
        checks = self._checks(workspace.full_name, [*workflow_checks, *kept])
        not_added = self.required_workflow_check if problem and not kept else None
        # A check that the configuration requires is not held back by the listing.
        configured = self.checks_for(workspace.full_name)
        held = [check for check in kept if check not in configured]
        findings = self._sync(workspace, checks, held, not_added)
        if problem:
            state = (
                f"{', '.join(kept)} is kept"
                if kept
                else f"{self.required_workflow_check} is not added"
            )
            message = f"required check {state}: {problem}"
            findings.append(Finding(self.id, message, kind=FindingKind.MANUAL))
        return findings

    def _managed_rulesets(self, workspace: Workspace) -> list[dict[str, Any]] | None:
        """The listed rulesets this rule owns; None when rulesets are not available."""
        listed = workspace.rulesets()
        if listed is None:
            return None
        return [
            item
            for item in listed
            if item.get("source_type") == "Repository" and item.get("name") == self.ruleset_name
        ]

    def derivable_checks(self) -> set[str]:
        """The check names this rule can derive from a workflow: its own and its callers'."""
        check = self.required_workflow_check
        if check is None:
            return set()
        return {check, *(f"{check} / {job}" for job in self.reusable_workflow_checks.values())}

    def current_rulesets(self, workspace: Workspace) -> list[dict[str, Any]]:
        """The managed rulesets as they are now; empty when there is none."""
        return [workspace.ruleset(item["id"]) for item in self._managed_rulesets(workspace) or []]

    def _kept_workflow_checks(self, workspace: Workspace) -> list[str]:
        """The workflow checks the managed ruleset requires, when the files cannot be listed.

        Only checks this rule could have derived from a workflow count, so any other stale
        check is still removed. Empty when the files can be listed.
        """
        derivable = self.derivable_checks()
        if not derivable or workspace.original_paths(WORKFLOWS_DIR) is not None:
            return []
        managed = self._managed_rulesets(workspace)
        if managed is None or len(managed) != 1:
            return []
        return sorted(derivable & required_contexts(workspace.ruleset(managed[0]["id"])))

    def _sync(
        self, workspace: Workspace, checks: list[str], kept: list[str], not_added: str | None
    ) -> list[Finding]:
        managed = self._managed_rulesets(workspace)
        if managed is None:
            return [Finding(self.id, RULESETS_UNAVAILABLE, kind=FindingKind.MANUAL)]
        if len(managed) > 1:
            message = f"multiple rulesets named {self.ruleset_name}"
            return [Finding(self.id, message, kind=FindingKind.MANUAL)]

        wanted = self.payload(workspace.full_name, checks)
        if not managed:
            changes = _required_check_changes(None, wanted, kept, not_added)
            workspace.change_ruleset(self.ruleset_name, None, wanted, changes)
            return [
                Finding(self.id, f"ruleset {self.ruleset_name} is missing", kind=FindingKind.DIRECT)
            ]
        ruleset_id = managed[0]["id"]
        current = workspace.ruleset(ruleset_id)
        if ruleset_matches(current, wanted):
            return []
        changes = _required_check_changes(current, wanted, kept, not_added)
        workspace.change_ruleset(self.ruleset_name, ruleset_id, wanted, changes)
        return [
            Finding(self.id, f"ruleset {self.ruleset_name} is outdated", kind=FindingKind.DIRECT)
        ]


def _reusable_workflow_checks(
    table: dict[str, Any], check: str | None, given: bool
) -> dict[str, str]:
    """The validated `reusable_workflow_checks` table: workflow reference to the check job."""
    if given and check is None:
        raise ValueError("'reusable_workflow_checks' needs 'required_workflow_check'")
    for workflow, job in table.items():
        if not workflow or "@" in workflow or workflow.startswith("./"):
            raise ValueError(
                f"'reusable_workflow_checks' key {workflow!r} must be a non-empty workflow "
                "reference without '@' (no ref) and not a local workflow"
            )
        if not isinstance(job, str) or not job or "${{" in job:
            raise ValueError(
                f"'reusable_workflow_checks' {workflow!r} must be a non-empty job name "
                "without an expression"
            )
    return dict(table)


def _required_check_changes(
    current: dict[str, Any] | None,
    wanted: dict[str, Any],
    kept: list[str],
    not_added: str | None,
) -> RequiredCheckChanges:
    """The difference between the required checks of `current` (None: no ruleset yet) and of
    the `wanted` payload, with the reason of every check the rule holds back."""
    before = required_contexts(current) if current is not None else set()
    after = required_contexts(wanted)
    # Only a check the compared ruleset requires can be kept.
    held_back = [(check, CHECK_KEPT) for check in kept if check in before]
    # A check that is removed, or required by configuration, is not held back.
    if not_added is not None and not_added not in before | after:
        held_back.append((not_added, CHECK_NOT_ADDED))
    return RequiredCheckChanges(
        wanted["name"],
        removed=tuple(sorted(before - after)),
        added=tuple(sorted(after - before)),
        held_back=tuple(held_back),
    )


def required_contexts(ruleset: dict[str, Any]) -> set[str]:
    """The names of the status checks a ruleset requires."""
    return {
        check["context"]
        for rule in ruleset.get("rules", [])
        if rule["type"] == "required_status_checks"
        for check in rule["parameters"]["required_status_checks"]
    }


def ruleset_matches(current: Any, wanted: Any) -> bool:
    """True when `current` carries everything in `wanted`.

    Only the keys in `wanted` count: GitHub adds defaults of its own (e.g. `required_reviewers`,
    `integration_id`). Lists compare without regard to order.
    """
    if isinstance(wanted, dict):
        return isinstance(current, dict) and all(
            key in current and ruleset_matches(current[key], value) for key, value in wanted.items()
        )
    if isinstance(wanted, list):
        if not isinstance(current, list) or len(current) != len(wanted):
            return False
        remaining = list(current)
        for item in wanted:
            found = next((c for c in remaining if ruleset_matches(c, item)), None)
            if found is None:
                return False
            remaining.remove(found)
        return True
    return current == wanted and type(current) is type(wanted)
