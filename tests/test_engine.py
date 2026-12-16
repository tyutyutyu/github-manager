from dataclasses import FrozenInstanceError, dataclass, replace
from pathlib import Path
from typing import Any, ClassVar, Self

import pytest

from github_manager.config import Config
from github_manager.engine import (
    AUTO_MERGE_CANCELLED,
    VERIFY_NOT_REQUIRED,
    Outcome,
    RemoteWorkspace,
    RepoFileCache,
    RepoReport,
    process_repo,
    select_repos,
)
from github_manager.github import GitHubError
from github_manager.rules import (
    AgentFiles,
    BranchStrategy,
    DefaultBranchPushOnly,
    FileSync,
    Finding,
    FindingKind,
    PythonVersion,
    RenovatePreset,
    RepoRuleset,
    RepoSettings,
    RepoVisibility,
    RequiredCheckChanges,
    RequiredFiles,
    RequiredLines,
    Rule,
    SelfHostedRunners,
    WorkspaceMembers,
)
from github_manager.rules.base import Options, Workspace

RULE = RequiredLines.from_options(
    {"id": "gi", "path": ".gitignore", "lines": ".env", "exclude": ["skip-rule"]}, Path()
)
CONFIG = Config(owners=["owner"], rules=[RULE], exclude=["legacy-*"])
SETTINGS_RULE = RepoSettings.from_options(
    {"id": "rs", "settings": {"delete_branch_on_merge": True}}, Path()
)
RULESET_RULE = RepoRuleset.from_options(
    {"id": "dr", "required_status_checks": {"owner/app": ["verify"]}}, Path()
)
RULESET_NAME = "github-manager: dr"
VISIBILITY_RULE = RepoVisibility.from_options(
    {"id": "rv", "visibility": {"owner": "private"}}, Path()
)
RUNNERS_RULE = SelfHostedRunners.from_options(
    {"id": "sh", "allowed_runs_on": [["self-hosted"]], "runs_on": ["self-hosted"]}, Path()
)
VERIFY_RULE = RepoRuleset.from_options({"id": "dr", "required_workflow_check": "verify"}, Path())
VERIFY_PATH = ".github/workflows/verify.yml"
VERIFY_WORKFLOW = "on: pull_request\njobs:\n  verify:\n    runs-on: ubuntu-latest\n"
UBUNTU_WORKFLOW = "jobs:\n  test:\n    runs-on: ubuntu-latest\n"
PYTHON_RULE = PythonVersion.from_options({"id": "py"}, Path())
PYTHON_FILES = {
    ".python-version": "3.15.3\n",
    "pyproject.toml": '[project]\nrequires-python = ">=3.15"\n',
    "uv.lock": 'version = 1\nrequires-python = ">=3.15"\n',
}
STAGING = f"{CONFIG.branch}-staging"


def repo_named(api, name):
    return next(repo for repo in api.list_repos("owner") if repo.name == name)


def test_select_repos_filters_and_sorts(fake_github) -> None:
    for name in ("b", "A", "legacy-x"):
        fake_github.add_repo(name, {})
    fake_github.add_repo("archived", {}, archived=True)
    fake_github.add_repo("fork", {}, fork=True)

    assert [repo.name for repo in select_repos(fake_github, CONFIG, [])] == ["A", "b"]
    assert [repo.name for repo in select_repos(fake_github, CONFIG, ["b"])] == ["b"]
    with pytest.raises(GitHubError, match="unknown repository: zzz"):
        select_repos(fake_github, CONFIG, ["zzz"])


def test_select_repos_spans_owners(fake_github) -> None:
    config = Config(owners=["owner", "org"], rules=[RULE], exclude=["org/legacy-*"])
    fake_github.add_repo("app", {})
    fake_github.add_repo("app", {}, owner="org")
    fake_github.add_repo("tool", {}, owner="org")
    fake_github.add_repo("legacy-x", {}, owner="org")
    fake_github.add_repo("stranger", {}, owner="other")

    def names(only, owners=None):
        return [repo.full_name for repo in select_repos(fake_github, config, only, owners)]

    assert names([]) == ["org/app", "org/tool", "owner/app"]
    assert names([], ["ORG"]) == ["org/app", "org/tool"]
    assert names(["tool", "Owner/App"]) == ["org/tool", "owner/app"]
    with pytest.raises(GitHubError, match="ambiguous repository app: org/app, owner/app"):
        names(["app"])
    with pytest.raises(GitHubError, match="owners not in the configuration: other"):
        names([], ["other"])


def test_rule_exclude_matches_full_name() -> None:
    rule = RequiredLines.from_options(
        {"id": "x", "path": "p", "lines": "a", "exclude": ["org/*"]}, Path()
    )
    assert not rule.applies_to("app", "org/app")
    assert rule.applies_to("app", "owner/app")


@pytest.mark.parametrize(
    ("keys", "full_name", "applies"),
    [
        ({}, "org/app", True),
        ({"only": ["app"]}, "org/app", True),
        ({"only": ["other", "ap*"]}, "org/app", True),
        ({"only": ["org/*"]}, "org/app", True),
        ({"only": ["org/*"]}, "owner/app", False),
        ({"only": ["App"]}, "org/app", False),
        ({"only": ["app"], "exclude": ["org/*"]}, "org/app", False),
        ({"only": ["org/*"], "exclude": ["app"]}, "org/app", False),
        ({"only": ["app"], "exclude": ["other"]}, "org/app", True),
        ({"only": []}, "org/app", False),
    ],
)
def test_rule_only_limits_the_repositories(keys, full_name, applies) -> None:
    rule = RequiredLines.from_options({"id": "x", "path": "p", "lines": "a", **keys}, Path())
    assert rule.applies_to("app", full_name) is applies


def test_check_reports_without_writing(fake_github) -> None:
    fake_github.add_repo("app", {".gitignore": "dist/\n"})
    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=False)

    assert report.outcome is Outcome.NEEDS_FIX
    assert "+.env" in report.diffs[0]
    assert not any(call.startswith(("commit", "create", "reset")) for call in fake_github.calls)


def test_compliant_and_excluded_and_empty_repositories(fake_github) -> None:
    fake_github.add_repo(
        "ok", {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    )
    fake_github.add_repo("skip-rule", {})
    fake_github.add_repo("empty", None)

    outcomes = [
        process_repo(fake_github, CONFIG, repo_named(fake_github, name), fix=True).outcome
        for name in ("ok", "skip-rule", "empty")
    ]
    assert outcomes == [Outcome.COMPLIANT, Outcome.COMPLIANT, Outcome.SKIPPED]


def test_fix_lifecycle(fake_github) -> None:
    name = fake_github.add_repo("app", {".gitignore": "dist/\n"}, default_branch="develop")
    repo = repo_named(fake_github, "app")

    first = process_repo(fake_github, CONFIG, repo, fix=True)
    assert first.outcome is Outcome.PR_CREATED
    assert (
        fake_github.files_at(name, CONFIG.branch)[".gitignore"]
        == "dist/\n\n# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"
    )

    fake_github.calls.clear()
    second = process_repo(fake_github, CONFIG, repo, fix=True)
    assert second.outcome is Outcome.PR_UP_TO_DATE
    assert "reset github-manager/compliance" not in fake_github.calls

    # The default branch moves on: the branch is rebuilt on top of it.
    fake_github.repos[name].commits["base2"] = ("base", {".gitignore": "build/\n"})
    fake_github.repos[name].branches["develop"] = "base2"
    number = fake_github.find_open_pr(name, CONFIG.branch).number
    third = process_repo(fake_github, CONFIG, repo, fix=True)
    assert third.outcome is Outcome.PR_UPDATED
    assert fake_github.find_open_pr(name, CONFIG.branch).number == number
    assert not [call for call in fake_github.calls if call.startswith("auto-close")]
    assert (
        fake_github.files_at(name, CONFIG.branch)[".gitignore"]
        == "build/\n\n# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"
    )
    assert fake_github.compare(name, "base2", fake_github.branch_sha(name, CONFIG.branch)) == (
        1,
        0,
        {".gitignore"},
    )
    assert STAGING not in fake_github.repos[name].branches

    # Someone fixes the default branch by hand: the pull request becomes obsolete.
    fake_github.repos[name].commits["base3"] = (
        "base2",
        {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"},
    )
    fake_github.repos[name].branches["develop"] = "base3"
    fourth = process_repo(fake_github, CONFIG, repo, fix=True)
    assert fourth.outcome is Outcome.PR_CLOSED
    assert CONFIG.branch not in fake_github.repos[name].branches
    assert fake_github.find_open_pr(name, CONFIG.branch) is None


def test_stale_branch_without_pull_request_is_reused(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    fake_github.repos[name].branches[CONFIG.branch] = "base"
    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED


def test_new_branch_is_committed_on_staging_then_moved(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED
    assert [call for call in fake_github.calls if not call.startswith("read")] == [
        f"reset {STAGING}",
        "commit ['.gitignore']",
        f"reset {CONFIG.branch}",
        f"delete {STAGING}",
        "create pr",
    ]
    assert STAGING not in fake_github.repos[name].branches


def test_staging_branch_left_by_an_interrupted_run_is_reused(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    fake_github.repos[name].commits["old"] = ("base", {"junk": "x"})
    fake_github.repos[name].branches[STAGING] = "old"

    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED
    assert set(fake_github.files_at(name, CONFIG.branch)) == {".gitignore"}
    assert STAGING not in fake_github.repos[name].branches


@pytest.mark.parametrize("failing", ["commit_files", "reset_branch"])
def test_failed_rebuild_deletes_staging_and_reports_the_error(
    fake_github, monkeypatch, failing
) -> None:
    name = fake_github.add_repo("app", {})
    original = getattr(fake_github, failing)

    def fail(repo, branch, *args, **kwargs):
        if failing == "commit_files" or branch == CONFIG.branch:
            raise GitHubError(f"{failing} broke", 500)
        return original(repo, branch, *args, **kwargs)

    monkeypatch.setattr(fake_github, failing, fail)
    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.ERROR
    assert report.detail == f"{failing} broke"
    assert f"delete {STAGING}" in fake_github.calls
    assert STAGING not in fake_github.repos[name].branches


def test_failed_staging_cleanup_does_not_hide_the_original_error(fake_github, monkeypatch) -> None:
    fake_github.add_repo("app", {})

    def fail_commit(*args, **kwargs):
        raise GitHubError("commit broke", 500)

    def fail_delete(*args, **kwargs):
        raise GitHubError("delete broke", 500)

    monkeypatch.setattr(fake_github, "commit_files", fail_commit)
    monkeypatch.setattr(fake_github, "delete_branch", fail_delete)
    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.ERROR
    assert report.detail == "commit broke"


@pytest.mark.parametrize("fix", [False, True])
@pytest.mark.parametrize("obsolete_pr", [False, True])
@pytest.mark.parametrize(
    ("default_branch", "detail"),
    [
        (CONFIG.branch, f"configured branch '{CONFIG.branch}' is the default branch"),
        (STAGING, f"staging branch '{STAGING}' of '{CONFIG.branch}' is the default branch"),
    ],
)
def test_branch_collision_with_the_default_branch_is_an_error_without_writes(
    fake_github, default_branch, detail, obsolete_pr, fix
) -> None:
    compliant = {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    name = fake_github.add_repo(
        "app", compliant if obsolete_pr else {}, default_branch=default_branch
    )
    fake_github.add_repo("other", {})
    if obsolete_pr:
        fake_github.repos[name].branches.setdefault(CONFIG.branch, "base")
        fake_github.create_pr(name, default_branch, CONFIG.branch, "title", "body")
    branches = dict(fake_github.repos[name].branches)
    pulls = dict(fake_github.pulls[name])
    fake_github.calls.clear()

    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=fix)

    assert (report.outcome, report.detail) == (Outcome.ERROR, detail)
    assert fake_github.calls == []
    assert fake_github.repos[name].branches == branches
    assert fake_github.pulls[name] == pulls

    other = process_repo(fake_github, CONFIG, repo_named(fake_github, "other"), fix=fix)
    assert other.outcome is (Outcome.PR_CREATED if fix else Outcome.NEEDS_FIX)


def test_fake_github_closes_pull_request_whose_head_is_reset_to_the_base(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    fake_github.repos[name].commits["c0"] = ("base", {"a": "1"})
    fake_github.repos[name].branches[CONFIG.branch] = "c0"
    fake_github.create_pr(name, "main", CONFIG.branch, "t", "b")

    fake_github.reset_branch(name, CONFIG.branch, "c0", exists=True)
    assert fake_github.find_open_pr(name, CONFIG.branch) is not None

    fake_github.reset_branch(name, CONFIG.branch, "base", exists=True)
    assert fake_github.find_open_pr(name, CONFIG.branch) is None
    assert fake_github.calls[-1] == "auto-close pr 1"


def test_pull_request_body_lists_manual_findings(fake_github) -> None:
    rules = [RULE, RenovatePreset.from_options({"id": "rn", "preset": "local>o/c"}, Path())]
    config = Config(owners=["owner"], rules=rules)
    name = fake_github.add_repo("app", {"renovate.json": "{broken"})
    process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    _, body, _ = fake_github.pulls[name][1]
    assert "- gi: .gitignore: managed block is missing" in body
    assert "### Needs manual action\n- rn: renovate.json: invalid JSON" in body


def test_api_errors_are_reported_per_repository(fake_github) -> None:
    rule = RequiredLines.from_options({"id": "x", "path": "broken", "lines": "a"}, Path())
    fake_github.add_repo("app", {"broken": ""})
    report = process_repo(
        fake_github,
        Config(owners=["owner"], rules=[rule]),
        repo_named(fake_github, "app"),
        fix=False,
    )
    assert report.outcome is Outcome.ERROR
    assert report.detail == "boom"


@dataclass(frozen=True, kw_only=True)
class ExplodingRule(Rule):
    type_name: ClassVar[str] = "exploding"

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        return cls(**common)

    def apply(self, workspace: Workspace) -> list[Finding]:
        raise RuntimeError("boom")


def test_unexpected_error_fails_only_the_repository_with_a_traceback(fake_github, capsys) -> None:
    config = Config(owners=["owner"], rules=[ExplodingRule(id="boom")])
    fake_github.add_repo("app", {".gitignore": ""})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)

    assert report.outcome is Outcome.ERROR
    assert report.detail.startswith("unexpected RuntimeError: ")
    assert report.findings == []
    err = capsys.readouterr().err
    assert "Traceback (most recent call last)" in err
    assert "RuntimeError" in err


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (GitHubError("commit broke", 500), "commit broke"),
        (KeyError("oid"), "unexpected KeyError: 'oid'"),
    ],
)
def test_error_in_fix_steps_keeps_the_evaluated_findings_and_diffs(
    fake_github, monkeypatch, error, detail
) -> None:
    fake_github.add_repo("app", {".gitignore": "dist/\n"})

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(fake_github, "commit_files", fail)
    report = process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.ERROR
    assert report.detail == detail
    assert [finding.rule_id for finding in report.findings] == ["gi"]
    assert "+.env" in report.diffs[0]


def test_keyboard_interrupt_stops_the_run(fake_github, monkeypatch) -> None:
    fake_github.add_repo("app", {})

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(fake_github, "tree_paths", interrupt)
    with pytest.raises(KeyboardInterrupt):
        process_repo(fake_github, CONFIG, repo_named(fake_github, "app"), fix=False)


def test_branch_strategy_sees_repository_branches(fake_github) -> None:
    rule = BranchStrategy.from_options({"id": "bs"}, Path())
    config = Config(owners=["owner"], rules=[rule])
    name = fake_github.add_repo("app", {}, default_branch="master")
    fake_github.repos[name].branches["develop"] = "base"

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    assert report.outcome is Outcome.NEEDS_FIX
    assert [finding.message for finding in report.manual_findings] == [
        "default branch is 'master', expected 'main'",
        "forbidden branch exists: develop",
    ]


def test_check_does_not_change_settings(fake_github) -> None:
    config = Config(owners=["owner"], rules=[SETTINGS_RULE])
    name = fake_github.add_repo("app", {}, settings={"delete_branch_on_merge": False})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    assert report.outcome is Outcome.NEEDS_FIX
    assert fake_github.repos[name].settings == {"delete_branch_on_merge": False}


def test_fix_applies_settings_without_pull_request(fake_github) -> None:
    config = Config(owners=["owner"], rules=[SETTINGS_RULE])
    name = fake_github.add_repo("app", {}, settings={"delete_branch_on_merge": False})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert fake_github.repos[name].settings == {"delete_branch_on_merge": True}
    assert fake_github.calls == ["settings ['delete_branch_on_merge']"]

    again = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert again.outcome is Outcome.COMPLIANT


def test_fix_applies_settings_next_to_pull_request(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RULE, SETTINGS_RULE])
    name = fake_github.add_repo("app", {}, settings={"delete_branch_on_merge": False})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED
    assert fake_github.repos[name].settings == {"delete_branch_on_merge": True}

    _, body, _ = fake_github.pulls[name][1]
    assert "### Fixed\n- gi: .gitignore: managed block is missing\n\n" in body
    assert (
        "### Repository settings (applied directly)\n"
        "- rs: setting delete_branch_on_merge is false, expected true"
    ) in body


SECURITY_RULE = RepoSettings.from_options(
    {
        "id": "rs",
        "security_and_analysis": {
            "secret_scanning": "enabled",
            "secret_scanning_push_protection": "enabled",
        },
    },
    Path(),
)
DISABLED = {
    "visibility": "public",
    "security_and_analysis": {
        "secret_scanning": {"status": "disabled"},
        "secret_scanning_push_protection": {"status": "disabled"},
    },
}


def disabled_security() -> dict:
    return {
        "visibility": "public",
        "security_and_analysis": {
            "secret_scanning": {"status": "disabled"},
            "secret_scanning_push_protection": {"status": "disabled"},
        },
    }


def test_check_does_not_change_security_settings(fake_github) -> None:
    config = Config(owners=["owner"], rules=[SECURITY_RULE])
    name = fake_github.add_repo("app", {}, settings=DISABLED)

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    assert report.outcome is Outcome.NEEDS_FIX
    assert len(report.findings) == 2
    assert fake_github.repos[name].settings == DISABLED
    assert fake_github.calls == []


def test_fix_updates_security_settings_in_one_call(fake_github) -> None:
    config = Config(owners=["owner"], rules=[SECURITY_RULE])
    name = fake_github.add_repo("app", {}, settings=DISABLED)

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert fake_github.calls == ["settings ['security_and_analysis']"]
    assert fake_github.repos[name].settings["security_and_analysis"] == {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
    }

    again = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert again.outcome is Outcome.COMPLIANT
    assert fake_github.calls == ["settings ['security_and_analysis']"]


def test_fix_merges_security_settings_of_several_rules(fake_github) -> None:
    rules = [
        RepoSettings.from_options(
            {"id": rule_id, "security_and_analysis": {key: "enabled"}}, Path()
        )
        for rule_id, key in [
            ("rs1", "secret_scanning"),
            ("rs2", "secret_scanning_push_protection"),
        ]
    ]
    config = Config(owners=["owner"], rules=rules)
    name = fake_github.add_repo("app", {}, settings=disabled_security())

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert all(finding.kind is FindingKind.DIRECT for finding in report.findings)
    assert len(report.findings) == 2
    assert fake_github.calls == ["settings ['security_and_analysis']"]
    assert fake_github.repos[name].settings["security_and_analysis"] == {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
    }

    again = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert again.outcome is Outcome.COMPLIANT
    assert fake_github.calls == ["settings ['security_and_analysis']"]


def test_fix_leaves_private_repository_security_alone(fake_github) -> None:
    config = Config(owners=["owner"], rules=[SECURITY_RULE])
    fake_github.add_repo("app", {}, settings={"visibility": "private"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.COMPLIANT
    assert fake_github.calls == []


# --- repo_ruleset ------------------------------------------------------------


def ruleset_config(*rules) -> Config:
    return Config(owners=["owner"], rules=list(rules) or [RULESET_RULE])


def test_check_does_not_write_rulesets(fake_github) -> None:
    name = fake_github.add_repo("app", {})

    report = process_repo(fake_github, ruleset_config(), repo_named(fake_github, "app"), fix=False)
    assert report.outcome is Outcome.NEEDS_FIX
    assert [(f.message, f.kind is not FindingKind.MANUAL) for f in report.findings] == [
        (f"ruleset {RULESET_NAME} is missing", True)
    ]
    assert fake_github.repos[name].rulesets == {}
    assert fake_github.calls == []


def test_fix_creates_ruleset_then_second_run_is_compliant(fake_github) -> None:
    config = ruleset_config()
    name = fake_github.add_repo("app", {})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert fake_github.calls == [f"create ruleset {RULESET_NAME}"]
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert ruleset["name"] == RULESET_NAME
    assert ruleset["bypass_actors"] == []
    assert [rule["type"] for rule in ruleset["rules"]] == [
        "deletion",
        "non_fast_forward",
        "pull_request",
        "required_status_checks",
    ]

    again = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert again.outcome is Outcome.COMPLIANT
    assert again.findings == []
    assert fake_github.calls == [f"create ruleset {RULESET_NAME}"]


def test_fix_updates_outdated_ruleset_and_keeps_manual_ones(fake_github) -> None:
    config = ruleset_config()
    name = fake_github.add_repo("app", {})
    payload = RULESET_RULE.payload(name)
    manual = fake_github.add_ruleset(name, {**payload, "name": "Protect main"})
    manual_before = fake_github.get_ruleset(name, manual)
    outdated = fake_github.add_ruleset(name, {**payload, "enforcement": "disabled"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert [f.message for f in report.findings] == [f"ruleset {RULESET_NAME} is outdated"]
    assert fake_github.calls == [f"update ruleset {outdated}"]
    assert fake_github.repos[name].rulesets[outdated]["enforcement"] == "active"
    assert fake_github.get_ruleset(name, manual) == manual_before

    again = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert again.outcome is Outcome.COMPLIANT


def test_ruleset_with_server_defaults_is_compliant(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    fake_github.add_ruleset(name, RULESET_RULE.payload(name))

    report = process_repo(fake_github, ruleset_config(), repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.COMPLIANT
    assert fake_github.calls == []


def required_contexts(ruleset: dict) -> list[str]:
    return [
        item["context"]
        for rule in ruleset["rules"]
        if rule["type"] == "required_status_checks"
        for item in rule["parameters"]["required_status_checks"]
    ]


def test_fix_requires_verify_when_the_workflow_runs_on_pull_requests(fake_github) -> None:
    config = ruleset_config(VERIFY_RULE)
    name = fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert [f.message for f in report.findings] == [f"ruleset {RULESET_NAME} is missing"]
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify"]

    again = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert again.outcome is Outcome.COMPLIANT


def test_fix_leaves_verify_out_when_the_workflow_does_not_run_on_pull_requests(
    fake_github,
) -> None:
    config = ruleset_config(VERIFY_RULE)
    name = fake_github.add_repo(
        "app", {VERIFY_PATH: VERIFY_WORKFLOW.replace("pull_request", "push")}
    )

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert [(f.message, f.kind is not FindingKind.MANUAL) for f in report.findings] == [
        (f"ruleset {RULESET_NAME} is missing", True),
        (
            f"required check verify is not added: {VERIFY_PATH}: no pull_request trigger",
            False,
        ),
    ]
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == []
    assert [call for call in fake_github.calls if "ruleset" in call] == [
        f"create ruleset {RULESET_NAME}"
    ]


def test_verify_check_with_an_unlistable_tree_is_manual(fake_github) -> None:
    fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW}, tree_listable=False)

    report = process_repo(
        fake_github, ruleset_config(VERIFY_RULE), repo_named(fake_github, "app"), fix=False
    )
    assert [(f.message, f.kind is not FindingKind.MANUAL) for f in report.findings][1:] == [
        (
            "required check verify is not added: .github/workflows/: the workflow files "
            "cannot be listed",
            False,
        )
    ]


def test_verify_written_by_an_earlier_rule_is_not_required_yet(fake_github, tmp_path) -> None:
    (tmp_path / "verify.yml").write_text(VERIFY_WORKFLOW, encoding="utf-8")
    sync = FileSync.from_options(
        {"id": "fs", "path": VERIFY_PATH, "source": "verify.yml"}, tmp_path
    )
    config = ruleset_config(sync, VERIFY_RULE)
    name = fake_github.add_repo("app", {})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert [(f.message, f.kind is not FindingKind.MANUAL) for f in report.findings] == [
        (f"{VERIFY_PATH}: missing", True),
        (f"ruleset {RULESET_NAME} is missing", True),
        (
            "required check verify is not added: .github/workflows/: no workflow file "
            "(.yml or .yaml)",
            False,
        ),
    ]
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == []


def test_ruleset_is_outdated_once_the_verify_workflow_appears(fake_github) -> None:
    config = ruleset_config(VERIFY_RULE)
    name = fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW})
    fake_github.add_ruleset(name, VERIFY_RULE.payload(name, []))

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert [f.message for f in report.findings] == [f"ruleset {RULESET_NAME} is outdated"]
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify"]


def test_ruleset_unavailable_and_duplicate_are_manual_not_errors(fake_github) -> None:
    free = fake_github.add_repo("free", {}, rulesets_available=False)
    twice = fake_github.add_repo("twice", {})
    payload = RULESET_RULE.payload(twice)
    fake_github.add_ruleset(twice, payload)
    fake_github.add_ruleset(twice, payload)

    for name in ("free", "twice"):
        report = process_repo(
            fake_github, ruleset_config(), repo_named(fake_github, name), fix=True
        )
        assert report.outcome is Outcome.NEEDS_FIX
        assert [f.kind is not FindingKind.MANUAL for f in report.findings] == [False]
    assert fake_github.calls == []
    assert fake_github.repos[free].rulesets == {}


def test_ruleset_write_is_verified_by_reading_back(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    fake_github.add_ruleset(name, {**RULESET_RULE.payload(name), "enforcement": "disabled"})
    fake_github.repos[name].drop_ruleset_writes = True

    report = process_repo(fake_github, ruleset_config(), repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.ERROR
    assert "differs from the request after saving" in report.detail


def test_ruleset_api_errors_are_reported(fake_github) -> None:
    fake_github.add_repo("app", {})

    def forbidden(repo):
        raise GitHubError("GET rulesets: HTTP 403: Resource not accessible", 403)

    fake_github.list_rulesets = forbidden
    report = process_repo(fake_github, ruleset_config(), repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.ERROR


def test_ruleset_change_goes_to_settings_section_not_commit(fake_github) -> None:
    config = ruleset_config(RULE, RULESET_RULE)
    name = fake_github.add_repo("app", {})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED
    assert f"create ruleset {RULESET_NAME}" in fake_github.calls
    assert "commit ['.gitignore']" in fake_github.calls
    _, body, _ = fake_github.pulls[name][1]
    assert "### Fixed\n- gi: .gitignore: managed block is missing\n\n" in body
    assert (
        f"### Repository settings (applied directly)\n- dr: ruleset {RULESET_NAME} is missing"
        in body
    )
    assert "ruleset" not in body.split("### Repository settings")[0]


def test_ruleset_and_settings_together_do_not_open_a_pull_request(fake_github) -> None:
    config = ruleset_config(SETTINGS_RULE, RULESET_RULE)
    name = fake_github.add_repo("app", {}, settings={"delete_branch_on_merge": False})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert fake_github.pulls[name] == {}
    assert fake_github.calls == [
        "settings ['delete_branch_on_merge']",
        f"create ruleset {RULESET_NAME}",
    ]


def test_several_ruleset_rules_share_one_listing(fake_github) -> None:
    second = RepoRuleset.from_options({"id": "other"}, Path())
    name = fake_github.add_repo("app", {})
    listed: list[str] = []
    original = fake_github.list_rulesets
    fake_github.list_rulesets = lambda repo: listed.append(repo) or original(repo)

    config = ruleset_config(second, RULESET_RULE)
    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert listed == [name]
    assert fake_github.calls == [
        "create ruleset github-manager: dr",
        "create ruleset github-manager: other",
    ]


def test_visibility_mismatch_is_reported_and_never_fixed(fake_github) -> None:
    config = Config(owners=["owner"], rules=[VISIBILITY_RULE])
    name = fake_github.add_repo("pub", {}, settings={"visibility": "public"})
    fake_github.add_repo("priv", {}, settings={"visibility": "private"})

    for fix in (False, True):
        report = process_repo(fake_github, config, repo_named(fake_github, "pub"), fix=fix)
        assert report.outcome is Outcome.NEEDS_FIX
        assert [finding.message for finding in report.manual_findings] == [
            'visibility is "public", expected "private" for owner owner '
            "(change it or transfer the repository)"
        ]
    ok = process_repo(fake_github, config, repo_named(fake_github, "priv"), fix=True)
    assert ok.outcome is Outcome.COMPLIANT
    assert fake_github.repos[name].settings == {"visibility": "public"}
    assert not [call for call in fake_github.calls if call.startswith("settings")]
    assert fake_github.pulls[name] == {}


def test_visibility_finding_goes_to_manual_section_of_pull_request(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RULE, VISIBILITY_RULE])
    name = fake_github.add_repo("app", {}, settings={"visibility": "public"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED
    _, body, _ = fake_github.pulls[name][1]
    assert '### Needs manual action\n- rv: visibility is "public", expected "private"' in body
    assert fake_github.repos[name].settings == {"visibility": "public"}


REQUIRED_FILES_RULE = RequiredFiles.from_options(
    {"id": "rf", "paths": [".github/workflows/sonarqube.yml"]}, Path()
)
WRITE_CALLS = (
    "reset",
    "delete",
    "commit",
    "create",
    "update",
    "enable",
    "merge",
    "close",
    "settings",
)


def test_required_files_missing_is_manual_and_never_written(fake_github) -> None:
    config = Config(owners=["owner"], rules=[REQUIRED_FILES_RULE])
    name = fake_github.add_repo("app", {"README.md": "x"})

    for fix in (False, True):
        report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=fix)
        assert report.outcome is Outcome.NEEDS_FIX
        assert [finding.message for finding in report.manual_findings] == [
            ".github/workflows/sonarqube.yml: missing"
        ]
        assert report.diffs == []
    assert not [call for call in fake_github.calls if call.startswith(WRITE_CALLS)]
    assert fake_github.pulls[name] == {}
    assert fake_github.files_at(name, "main") == {"README.md": "x"}


def test_required_files_present_is_compliant(fake_github) -> None:
    config = Config(owners=["owner"], rules=[REQUIRED_FILES_RULE])
    fake_github.add_repo("app", {".github/workflows/sonarqube.yml": "on: push\n"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.COMPLIANT
    assert not [call for call in fake_github.calls if call.startswith(WRITE_CALLS)]


def required_files_report(fake_github, *paths: str) -> RepoReport:
    rule = RequiredFiles.from_options({"id": "rf", "paths": list(paths)}, Path())
    config = Config(owners=["owner"], rules=[rule])
    return process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)


def content_and_lookup_calls(fake_github) -> list[str]:
    return [call for call in fake_github.calls if call.startswith(("read", "file exists"))]


def test_required_files_listed_file_is_present_without_any_request(fake_github) -> None:
    fake_github.add_repo("app", {"broken": ""})  # reading `broken` raises

    report = required_files_report(fake_github, "broken")
    assert report.outcome is Outcome.COMPLIANT
    assert report.findings == []
    assert content_and_lookup_calls(fake_github) == []


def test_required_files_listed_tree_decides_what_is_missing(fake_github) -> None:
    fake_github.add_repo("app", {"docs/a.md": "x"})

    report = required_files_report(fake_github, "missing.txt", "docs")
    assert [finding.message for finding in report.manual_findings] == [
        "missing.txt: missing",
        "docs: missing",
    ]
    assert content_and_lookup_calls(fake_github) == []


def test_required_files_unlistable_tree_uses_a_lookup_without_content(fake_github) -> None:
    fake_github.add_repo("app", {"present.bin": "", "docs/a.md": "x"}, tree_listable=False)

    report = required_files_report(fake_github, "present.bin", "missing.txt", "docs")
    assert report.outcome is Outcome.NEEDS_FIX
    assert [finding.message for finding in report.manual_findings] == [
        "missing.txt: missing",
        "docs: missing",
    ]
    assert content_and_lookup_calls(fake_github) == [
        "file exists present.bin@base",
        "file exists missing.txt@base",
        "file exists docs@base",
    ]


def test_required_files_failed_lookup_is_an_error(fake_github) -> None:
    fake_github.add_repo("app", {"broken": ""}, tree_listable=False)

    report = required_files_report(fake_github, "broken")
    assert report.outcome is Outcome.ERROR
    assert report.detail == "boom"
    assert report.findings == []
    assert content_and_lookup_calls(fake_github) == ["file exists broken@base"]


@pytest.mark.parametrize("tree_listable", [True, False])
def test_remote_workspace_written_file_exists_without_a_request(fake_github, tree_listable) -> None:
    name = fake_github.add_repo("app", {}, tree_listable=tree_listable)
    workspace = RemoteWorkspace(fake_github, name, "base", "main")
    workspace.write("new.txt", "x")

    assert workspace.file_exists("new.txt")
    assert content_and_lookup_calls(fake_github) == []


def test_remote_workspace_looks_a_path_up_only_once(fake_github) -> None:
    name = fake_github.add_repo("app", {"a": "x"}, tree_listable=False)
    workspace = RemoteWorkspace(fake_github, name, "base", "main")

    for _ in range(2):
        assert workspace.file_exists("a")
        assert not workspace.file_exists("b")
    assert content_and_lookup_calls(fake_github) == [
        "file exists a@base",
        "file exists b@base",
    ]


AGENT_FILES_RULE = AgentFiles.from_options({"id": "af", "max_bytes": 20}, Path())


def test_agent_files_missing_claude_md_goes_into_pull_request(fake_github) -> None:
    config = Config(owners=["owner"], rules=[AGENT_FILES_RULE])
    name = fake_github.add_repo("app", {"AGENTS.md": "rules\n"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED
    assert fake_github.files_at(name, config.branch) == {
        "AGENTS.md": "rules\n",
        "CLAUDE.md": "@AGENTS.md\n",
    }
    assert fake_github.files_at(name, "main") == {"AGENTS.md": "rules\n"}


def test_agent_files_oversized_agents_md_is_manual_and_never_written(fake_github) -> None:
    config = Config(owners=["owner"], rules=[AGENT_FILES_RULE])
    files = {"AGENTS.md": "x" * 21, "CLAUDE.md": "@AGENTS.md\n"}
    name = fake_github.add_repo("app", files)

    for fix in (False, True):
        report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=fix)
        assert report.outcome is Outcome.NEEDS_FIX
        assert [finding.message for finding in report.manual_findings] == [
            "AGENTS.md: 21 bytes, over the 20 byte limit"
        ]
        assert report.diffs == []
    assert not [call for call in fake_github.calls if call.startswith(WRITE_CALLS)]
    assert fake_github.pulls[name] == {}
    assert fake_github.files_at(name, "main") == files


PUSH_ONLY_RULE = DefaultBranchPushOnly.from_options(
    {"id": "po", "path": ".github/workflows/sonarqube.yml"}, Path()
)


def test_default_branch_push_only_violation_is_manual_and_never_written(fake_github) -> None:
    config = Config(owners=["owner"], rules=[PUSH_ONLY_RULE])
    files = {".github/workflows/sonarqube.yml": "on:\n  push:\n  workflow_dispatch:\n"}
    name = fake_github.add_repo("app", files)

    for fix in (False, True):
        report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=fix)
        assert report.outcome is Outcome.NEEDS_FIX
        assert [finding.message for finding in report.manual_findings] == [
            ".github/workflows/sonarqube.yml: other triggers: workflow_dispatch "
            "(only push to main is allowed)"
        ]
        assert report.diffs == []
    assert not [call for call in fake_github.calls if call.startswith(WRITE_CALLS)]
    assert fake_github.pulls[name] == {}
    assert fake_github.files_at(name, "main") == files


def test_default_branch_push_only_valid_or_missing_file_is_compliant(fake_github) -> None:
    config = Config(owners=["owner"], rules=[PUSH_ONLY_RULE])
    workflow = "on:\n  push:\n    branches: [trunk]\n"
    fake_github.add_repo(
        "app", {".github/workflows/sonarqube.yml": workflow}, default_branch="trunk"
    )
    fake_github.add_repo("other", {"README.md": "x"})

    for repo in ("app", "other"):
        report = process_repo(fake_github, config, repo_named(fake_github, repo), fix=True)
        assert report.outcome is Outcome.COMPLIANT
    assert not [call for call in fake_github.calls if call.startswith(WRITE_CALLS)]


def test_self_hosted_runners_fix_opens_pull_request_with_rewritten_workflow(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RUNNERS_RULE])
    path = ".github/workflows/ci.yml"
    name = fake_github.add_repo("app", {path: UBUNTU_WORKFLOW}, settings={"visibility": "private"})

    check = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    assert check.outcome is Outcome.NEEDS_FIX
    assert fake_github.pulls[name] == {}

    first = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert first.outcome is Outcome.PR_CREATED
    assert fake_github.files_at(name, config.branch) == {
        path: UBUNTU_WORKFLOW.replace("ubuntu-latest", "self-hosted")
    }
    assert fake_github.files_at(name, "main") == {path: UBUNTU_WORKFLOW}
    _, body, _ = fake_github.pulls[name][1]
    assert "Needs manual action" not in body

    second = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert second.outcome is Outcome.PR_UP_TO_DATE


def test_self_hosted_runners_workflow_runs_on_rewrites_deploy_and_ci_in_one_pull_request(
    fake_github,
) -> None:
    rule = SelfHostedRunners.from_options(
        {
            "id": "sh",
            "allowed_runs_on": [["self-hosted"]],
            "runs_on": ["self-hosted"],
            "workflow_runs_on": {".github/workflows/deploy.yml": ["self-hosted", "zhukov"]},
        },
        Path(),
    )
    config = Config(owners=["owner"], rules=[rule])
    files = {
        ".github/workflows/ci.yml": "jobs:\n  verify:\n    runs-on: [self-hosted, zhukov]\n",
        ".github/workflows/deploy.yml": (
            "jobs:\n  verify:\n    uses: ./.github/workflows/ci.yml\n"
            "  deploy:\n    runs-on: self-hosted\n"
        ),
    }
    name = fake_github.add_repo("app", files, settings={"visibility": "private"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED
    assert fake_github.files_at(name, config.branch) == {
        ".github/workflows/ci.yml": "jobs:\n  verify:\n    runs-on: self-hosted\n",
        ".github/workflows/deploy.yml": (
            "jobs:\n  verify:\n    uses: ./.github/workflows/ci.yml\n"
            "  deploy:\n    runs-on: [self-hosted, zhukov]\n"
        ),
    }
    assert fake_github.files_at(name, "main") == files


def test_self_hosted_runners_fixed_and_manual_jobs_share_one_pull_request(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RUNNERS_RULE])
    path = ".github/workflows/ci.yml"
    workflow = UBUNTU_WORKFLOW + "  win:\n    runs-on: windows-latest\n"
    name = fake_github.add_repo("app", {path: workflow}, settings={"visibility": "private"})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)
    assert report.outcome is Outcome.PR_CREATED
    assert fake_github.files_at(name, config.branch) == {
        path: workflow.replace("ubuntu-latest", "self-hosted")
    }
    _, body, _ = fake_github.pulls[name][1]
    assert (
        f'### Needs manual action\n- sh: {path}: job win: runs-on ["windows-latest"] is not an '
        'allowed self-hosted runner (allowed: ["self-hosted"])'
    ) in body
    assert "job test: runs-on" in body.split("### Needs manual action")[0]


def test_self_hosted_runners_manual_jobs_open_no_pull_request(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RUNNERS_RULE])
    workflow = "jobs:\n  test:\n    runs-on: windows-latest\n"
    name = fake_github.add_repo(
        "app", {".github/workflows/ci.yml": workflow}, settings={"visibility": "private"}
    )

    for fix in (False, True):
        report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=fix)
        assert report.outcome is Outcome.NEEDS_FIX
        assert [finding.message for finding in report.manual_findings] == [
            '.github/workflows/ci.yml: job test: runs-on ["windows-latest"] is not an allowed '
            'self-hosted runner (allowed: ["self-hosted"])'
        ]
    assert not [call for call in fake_github.calls if call.startswith(("commit", "create"))]
    assert not [call for call in fake_github.calls if call.startswith("settings")]
    assert fake_github.pulls[name] == {}
    assert fake_github.files_at(name, "main") == {".github/workflows/ci.yml": workflow}


def test_self_hosted_runners_skip_public_repository(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RUNNERS_RULE])
    fake_github.add_repo(
        "app", {".github/workflows/ci.yml": UBUNTU_WORKFLOW}, settings={"visibility": "public"}
    )
    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    assert report.outcome is Outcome.COMPLIANT


def test_self_hosted_runners_unlistable_tree_is_manual(fake_github) -> None:
    config = Config(owners=["owner"], rules=[RUNNERS_RULE])
    fake_github.add_repo(
        "app",
        {".github/workflows/ci.yml": UBUNTU_WORKFLOW},
        settings={"visibility": "private"},
        tree_listable=False,
    )
    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    assert report.outcome is Outcome.NEEDS_FIX
    assert [finding.message for finding in report.manual_findings] == [
        ".github/workflows/: the workflow files cannot be listed"
    ]


def test_remote_workspace_paths_include_files_written_by_rules(fake_github) -> None:
    name = fake_github.add_repo(
        "app", {".github/workflows/b.yml": "x", "README.md": "y"}, settings={}
    )
    workspace = RemoteWorkspace(fake_github, name, "base", "main")
    workspace.write(".github/workflows/a.yml", "z")
    workspace.write("other.txt", "z")
    assert workspace.paths(".github/workflows/") == [
        ".github/workflows/a.yml",
        ".github/workflows/b.yml",
    ]


def test_remote_workspace_paths_are_none_when_tree_is_not_listable(fake_github) -> None:
    name = fake_github.add_repo("app", {"a": "x"}, tree_listable=False)
    workspace = RemoteWorkspace(fake_github, name, "base", "main")
    workspace.write("b", "z")
    assert workspace.paths("") is None


AUTO_MERGE_CONFIG = Config(
    owners=["owner"], rules=[RULE, SETTINGS_RULE, VERIFY_RULE], auto_merge=True
)
AUTO_MERGE_ERROR = "GraphQL: Pull request is not in the expected state"


def add_auto_merge_repo(fake_github, files=None, **kwargs) -> str:
    """A repository that needs a pull request, a setting and a ruleset with `verify`."""
    return fake_github.add_repo(
        "app",
        {VERIFY_PATH: VERIFY_WORKFLOW} if files is None else files,
        settings={"delete_branch_on_merge": False},
        **kwargs,
    )


def run_fix(fake_github, config=AUTO_MERGE_CONFIG):
    return process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)


def auto_merge_calls(fake_github) -> list[str]:
    return [call for call in fake_github.calls if "auto-merge" in call or call.startswith("merge")]


def test_auto_merge_is_enabled_after_settings_and_ruleset(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == "enabled (squash)"
    assert (name, 1) in fake_github.auto_merge_on
    calls = fake_github.calls
    enabled = calls.index("enable auto-merge 1")
    assert calls.index("settings ['delete_branch_on_merge']") < enabled
    assert calls.index(f"create ruleset {RULESET_NAME}") < enabled
    assert calls.index("create pr") < enabled


def test_auto_merge_is_off_without_the_config_flag(fake_github) -> None:
    add_auto_merge_repo(fake_github)

    report = run_fix(fake_github, replace(AUTO_MERGE_CONFIG, auto_merge=False))

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == ""
    assert auto_merge_calls(fake_github) == []


def test_check_never_enables_auto_merge(fake_github) -> None:
    add_auto_merge_repo(fake_github)

    report = process_repo(fake_github, AUTO_MERGE_CONFIG, repo_named(fake_github, "app"), fix=False)

    assert report.auto_merge == ""
    assert not [call for call in fake_github.calls if not call.startswith("read")]


def test_other_required_checks_do_not_enable_auto_merge(fake_github) -> None:
    other = RepoRuleset.from_options(
        {"id": "dr", "required_status_checks": {"owner/app": ["test"]}}, Path()
    )
    add_auto_merge_repo(fake_github, {})

    report = run_fix(fake_github, replace(AUTO_MERGE_CONFIG, rules=[RULE, other]))

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == VERIFY_NOT_REQUIRED
    assert auto_merge_calls(fake_github) == []


def test_other_required_workflow_check_does_not_enable_auto_merge(fake_github) -> None:
    other = RepoRuleset.from_options({"id": "dr", "required_workflow_check": "test"}, Path())
    name = add_auto_merge_repo(
        fake_github, {".github/workflows/test.yml": VERIFY_WORKFLOW.replace("verify:", "test:")}
    )

    report = run_fix(fake_github, replace(AUTO_MERGE_CONFIG, rules=[RULE, SETTINGS_RULE, other]))

    assert report.outcome is Outcome.PR_CREATED
    assert len(fake_github.repos[name].rulesets) == 1
    assert report.auto_merge == VERIFY_NOT_REQUIRED
    assert auto_merge_calls(fake_github) == []


def test_verify_workflow_that_does_not_run_on_pull_requests_is_not_enough(fake_github) -> None:
    add_auto_merge_repo(fake_github, {VERIFY_PATH: VERIFY_WORKFLOW.replace("pull_request", "push")})

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == VERIFY_NOT_REQUIRED
    assert auto_merge_calls(fake_github) == []


def test_repository_without_rulesets_gets_no_auto_merge(fake_github) -> None:
    add_auto_merge_repo(fake_github, rulesets_available=False)

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == VERIFY_NOT_REQUIRED
    assert auto_merge_calls(fake_github) == []


def test_ruleset_rule_with_a_manual_finding_gets_no_auto_merge(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)
    payload = VERIFY_RULE.payload(name, ["verify"])
    fake_github.add_ruleset(name, payload)
    fake_github.add_ruleset(name, payload)

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == VERIFY_NOT_REQUIRED
    assert auto_merge_calls(fake_github) == []


def test_no_pull_request_means_no_auto_merge(fake_github) -> None:
    files = {
        ".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n",
        VERIFY_PATH: VERIFY_WORKFLOW,
    }
    add_auto_merge_repo(fake_github, files)

    report = run_fix(fake_github)

    assert report.outcome is Outcome.SETTINGS_UPDATED
    assert report.auto_merge == ""
    assert auto_merge_calls(fake_github) == []


def test_auto_merge_is_enabled_again_only_when_the_branch_was_rewritten(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)

    fake_github.calls.clear()
    unchanged = run_fix(fake_github)
    assert unchanged.outcome is Outcome.PR_UP_TO_DATE
    assert unchanged.auto_merge == "already enabled"
    assert auto_merge_calls(fake_github) == []

    # The default branch moves on: the branch is rebuilt although the stored state says "on".
    repo = fake_github.repos[name]
    repo.commits["base2"] = ("base", {**repo.commits["base"][1], "README.md": "x"})
    repo.branches["main"] = "base2"
    rewritten = run_fix(fake_github)
    assert rewritten.outcome is Outcome.PR_UPDATED
    assert rewritten.auto_merge == "enabled (squash)"
    assert auto_merge_calls(fake_github) == ["enable auto-merge 1"]


def test_up_to_date_pull_request_without_auto_merge_gets_it(fake_github) -> None:
    add_auto_merge_repo(fake_github)
    fake_github.auto_merge_error = "boom"
    run_fix(fake_github)

    fake_github.auto_merge_error = None
    again = run_fix(fake_github)

    assert again.outcome is Outcome.PR_UP_TO_DATE
    assert again.auto_merge == "enabled (squash)"


def test_successful_auto_merge_does_not_query_the_merge_state(fake_github) -> None:
    add_auto_merge_repo(fake_github)

    report = run_fix(fake_github)

    assert report.auto_merge == "enabled (squash)"
    assert "merge state 1" not in fake_github.calls


def test_clean_merge_state_merges_the_pull_request_directly(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)
    fake_github.auto_merge_error = AUTO_MERGE_ERROR
    fake_github.merge_states[(name, 1)] = "CLEAN"

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == "merged (squash)"
    assert auto_merge_calls(fake_github) == ["enable auto-merge 1", "merge state 1", "merge pr 1"]
    assert fake_github.find_open_pr(name, AUTO_MERGE_CONFIG.branch) is None


@pytest.mark.parametrize("state", ["BLOCKED", "UNKNOWN"])
def test_not_clean_merge_state_keeps_the_original_error(fake_github, state) -> None:
    name = add_auto_merge_repo(fake_github)
    fake_github.auto_merge_error = "GraphQL: Pull request is in clean status"
    fake_github.merge_states[(name, 1)] = state

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == "failed: GraphQL: Pull request is in clean status"
    assert auto_merge_calls(fake_github) == ["enable auto-merge 1", "merge state 1"]


def test_merge_state_errors_do_not_fail_the_repository(fake_github) -> None:
    add_auto_merge_repo(fake_github)
    fake_github.auto_merge_error = AUTO_MERGE_ERROR
    fake_github.merge_state_error = "GraphQL: Something went wrong"

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == "failed: GraphQL: Something went wrong"
    assert "merge pr 1" not in fake_github.calls


def test_auto_merge_errors_do_not_fail_the_repository(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)
    fake_github.auto_merge_error = "GraphQL: Auto merge is not allowed for this repository"

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == "failed: GraphQL: Auto merge is not allowed for this repository"
    assert fake_github.repos[name].settings["delete_branch_on_merge"] is True
    assert len(fake_github.repos[name].rulesets) == 1
    assert "merge pr 1" not in fake_github.calls


def test_merge_errors_do_not_fail_the_repository(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)
    fake_github.auto_merge_error = AUTO_MERGE_ERROR
    fake_github.merge_states[(name, 1)] = "CLEAN"
    fake_github.merge_error = "PUT /repos/owner/app/pulls/1/merge: HTTP 405: not mergeable"

    report = run_fix(fake_github)

    assert report.outcome is Outcome.PR_CREATED
    assert report.auto_merge == (
        "failed: PUT /repos/owner/app/pulls/1/merge: HTTP 405: not mergeable"
    )
    assert fake_github.repos[name].settings["delete_branch_on_merge"] is True
    assert len(fake_github.repos[name].rulesets) == 1


PLAIN_RULE = RepoRuleset.from_options({"id": "dr"}, Path())
PLAIN_CONFIG = replace(AUTO_MERGE_CONFIG, rules=[RULE, SETTINGS_RULE, PLAIN_RULE])
DISABLE_CALL = "disable auto-merge 1"
# A `verify / ...` name that no trusted caller of a reusable workflow produces.
STATIC_RULE = RepoRuleset.from_options(
    {"id": "dr", "required_status_checks": {"*": ["verify / legacy"]}}, Path()
)
STATIC_CONFIG = replace(AUTO_MERGE_CONFIG, rules=[RULE, SETTINGS_RULE, STATIC_RULE])


def move_default_branch(fake_github, name, files) -> None:
    repo = fake_github.repos[name]
    repo.commits["base2"] = ("base", {**repo.commits["base"][1], **files})
    repo.branches["main"] = "base2"


def pending_auto_merge(fake_github, config, **kwargs) -> str:
    """A compliance pull request of an earlier run that has auto-merge on."""
    name = add_auto_merge_repo(fake_github, **kwargs)
    run_fix(fake_github, replace(config, auto_merge=False))
    fake_github.auto_merge_on.add((name, 1))
    fake_github.calls.clear()
    return name


@pytest.mark.parametrize("auto_merge", [True, False])
@pytest.mark.parametrize("rebuilt", [False, True])
def test_auto_merge_is_cancelled_before_verify_is_removed(fake_github, auto_merge, rebuilt) -> None:
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)
    fake_github.repos[name].settings["delete_branch_on_merge"] = False
    if rebuilt:
        move_default_branch(fake_github, name, {"README.md": "x"})
    fake_github.calls.clear()

    report = run_fix(fake_github, replace(PLAIN_CONFIG, auto_merge=auto_merge))

    assert report.outcome is (Outcome.PR_UPDATED if rebuilt else Outcome.PR_UP_TO_DATE)
    assert report.auto_merge == AUTO_MERGE_CANCELLED
    assert (name, 1) not in fake_github.auto_merge_on
    assert auto_merge_calls(fake_github) == [DISABLE_CALL]
    calls = fake_github.calls
    cancelled = calls.index(DISABLE_CALL)
    assert cancelled < calls.index("settings ['delete_branch_on_merge']")
    assert cancelled < next(i for i, c in enumerate(calls) if c.startswith("update ruleset"))
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == []


@pytest.mark.parametrize("auto_merge", [True, False])
def test_static_prefixed_check_does_not_replace_verify(fake_github, auto_merge) -> None:
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)
    fake_github.calls.clear()

    report = run_fix(fake_github, replace(STATIC_CONFIG, auto_merge=auto_merge))

    assert report.auto_merge == AUTO_MERGE_CANCELLED
    assert (name, 1) not in fake_github.auto_merge_on
    calls = fake_github.calls
    assert calls.index(DISABLE_CALL) < next(
        i for i, c in enumerate(calls) if c.startswith("update ruleset")
    )
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify / legacy"]


@pytest.mark.parametrize(
    ("config", "kwargs"),
    [
        (PLAIN_CONFIG, {}),
        (AUTO_MERGE_CONFIG, {"rulesets_available": False}),
        (replace(AUTO_MERGE_CONFIG, rules=[RULE]), {}),
        (STATIC_CONFIG, {}),
    ],
    ids=["lost earlier", "rulesets unavailable", "no ruleset rule", "static prefixed check"],
)
def test_auto_merge_is_cancelled_where_verify_is_already_missing(
    fake_github, config, kwargs
) -> None:
    name = pending_auto_merge(fake_github, config, **kwargs)

    report = run_fix(fake_github, config)

    assert report.auto_merge == AUTO_MERGE_CANCELLED
    assert (name, 1) not in fake_github.auto_merge_on
    assert auto_merge_calls(fake_github) == [DISABLE_CALL]


@pytest.mark.parametrize(
    ("config", "kwargs"),
    [
        (AUTO_MERGE_CONFIG, {}),
        (PLAIN_CONFIG, {}),
        (AUTO_MERGE_CONFIG, {"rulesets_available": False}),
    ],
    ids=["stays required", "never required", "rulesets unavailable"],
)
def test_auto_merge_stays_without_the_flag_when_verify_is_not_removed(
    fake_github, config, kwargs
) -> None:
    name = pending_auto_merge(fake_github, config, **kwargs)

    report = run_fix(fake_github, replace(config, auto_merge=False))

    assert report.auto_merge == ""
    assert (name, 1) in fake_github.auto_merge_on
    assert auto_merge_calls(fake_github) == []


@pytest.mark.parametrize("auto_merge", [True, False])
def test_switch_to_a_trusted_caller_check_keeps_auto_merge(fake_github, auto_merge) -> None:
    reusable = "org/workflows/.github/workflows/verify.yml"
    rule = RepoRuleset.from_options(
        {
            "id": "dr",
            "required_workflow_check": "verify",
            "reusable_workflow_checks": {reusable: "gate"},
        },
        Path(),
    )
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)
    caller = f"on: pull_request\njobs:\n  verify:\n    uses: {reusable}@v1\n"
    move_default_branch(fake_github, name, {VERIFY_PATH: caller})
    fake_github.calls.clear()

    config = replace(AUTO_MERGE_CONFIG, rules=[RULE, SETTINGS_RULE, rule], auto_merge=auto_merge)
    run_fix(fake_github, config)

    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify / gate"]
    assert (name, 1) in fake_github.auto_merge_on
    assert DISABLE_CALL not in fake_github.calls


@pytest.mark.parametrize("auto_merge", [True, False])
def test_check_kept_for_unlistable_files_keeps_auto_merge(fake_github, auto_merge) -> None:
    strict = RepoRuleset.from_options(
        {"id": "dr", "required_workflow_check": "verify", "strict_required_status_checks": True},
        Path(),
    )
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)
    fake_github.repos[name].tree_listable = False
    fake_github.calls.clear()

    config = replace(AUTO_MERGE_CONFIG, rules=[RULE, SETTINGS_RULE, strict], auto_merge=auto_merge)
    run_fix(fake_github, config)

    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify"]
    assert [call for call in fake_github.calls if call.startswith("update ruleset")]
    assert (name, 1) in fake_github.auto_merge_on
    assert DISABLE_CALL not in fake_github.calls


def test_duplicate_managed_rulesets_keep_auto_merge(fake_github) -> None:
    name = pending_auto_merge(fake_github, PLAIN_CONFIG)
    fake_github.add_ruleset(name, PLAIN_RULE.payload(name))

    run_fix(fake_github, PLAIN_CONFIG)

    assert len(fake_github.repos[name].rulesets) == 2
    assert (name, 1) in fake_github.auto_merge_on
    assert auto_merge_calls(fake_github) == []


def test_verify_required_by_another_managed_ruleset_keeps_auto_merge(fake_github) -> None:
    second = RepoRuleset.from_options({"id": "other", "required_workflow_check": "verify"}, Path())
    config = replace(AUTO_MERGE_CONFIG, rules=[RULE, VERIFY_RULE, second])
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github, config)
    fake_github.calls.clear()

    run_fix(fake_github, replace(config, rules=[RULE, PLAIN_RULE, second]))

    assert (name, 1) in fake_github.auto_merge_on
    assert DISABLE_CALL not in fake_github.calls


@pytest.mark.parametrize("auto_merge", [True, False])
def test_moving_verify_to_another_ruleset_cancels_auto_merge(fake_github, auto_merge) -> None:
    plain_other = RepoRuleset.from_options({"id": "other"}, Path())
    verify_other = RepoRuleset.from_options(
        {"id": "other", "required_workflow_check": "verify"}, Path()
    )
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github, replace(AUTO_MERGE_CONFIG, rules=[RULE, VERIFY_RULE, plain_other]))
    fake_github.calls.clear()

    moved = replace(
        AUTO_MERGE_CONFIG, rules=[RULE, PLAIN_RULE, verify_other], auto_merge=auto_merge
    )
    report = run_fix(fake_github, moved)

    assert report.auto_merge == AUTO_MERGE_CANCELLED
    assert (name, 1) not in fake_github.auto_merge_on
    calls = fake_github.calls
    writes = [i for i, c in enumerate(calls) if c.startswith("update ruleset")]
    assert len(writes) == 2
    assert calls.index(DISABLE_CALL) < writes[0]


@pytest.mark.parametrize("auto_merge", [True, False])
def test_failed_cancellation_writes_no_setting_or_ruleset(fake_github, auto_merge) -> None:
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)
    fake_github.repos[name].settings["delete_branch_on_merge"] = False
    fake_github.disable_auto_merge_error = "GraphQL: auto-merge is still on"
    fake_github.calls.clear()

    report = run_fix(fake_github, replace(PLAIN_CONFIG, auto_merge=auto_merge))

    assert report.outcome is Outcome.ERROR
    assert report.detail == "GraphQL: auto-merge is still on"
    assert [finding.rule_id for finding in report.findings] == ["gi", "rs", "dr"]
    assert report.diffs
    assert report.auto_merge == ""
    assert not [c for c in fake_github.calls if c.startswith("settings") or "ruleset" in c]
    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify"]


def test_cancellation_is_reported_when_a_later_write_fails(fake_github) -> None:
    name = add_auto_merge_repo(fake_github)
    run_fix(fake_github)
    fake_github.repos[name].drop_ruleset_writes = True

    report = run_fix(fake_github, PLAIN_CONFIG)

    assert report.outcome is Outcome.ERROR
    assert "differs from the request" in report.detail
    assert report.auto_merge == AUTO_MERGE_CANCELLED


def test_check_never_cancels_auto_merge(fake_github) -> None:
    name = pending_auto_merge(fake_github, PLAIN_CONFIG)

    report = process_repo(fake_github, PLAIN_CONFIG, repo_named(fake_github, "app"), fix=False)

    assert report.auto_merge == ""
    assert (name, 1) in fake_github.auto_merge_on
    assert auto_merge_calls(fake_github) == []


def test_repo_report_is_immutable() -> None:
    report = RepoReport("o/r", Outcome.COMPLIANT)

    with pytest.raises(FrozenInstanceError):
        report.outcome = Outcome.ERROR  # ty: ignore[invalid-assignment]


def profile_rule(rule_id: str, *profiles: str) -> RequiredLines:
    return RequiredLines.from_options(
        {"id": rule_id, "path": ".gitignore", "lines": ".env", "profiles": list(profiles)},
        Path(),
    )


PROFILES = {"workspace": ["*-workspace"], "backlog": ["owner/*-backlog"]}
PROFILE_CONFIG = Config(
    owners=["owner"],
    rules=[
        profile_rule("only-common", "common"),
        profile_rule("only-workspace", "workspace"),
    ],
    profiles=PROFILES,
)


def finding_ids(report: RepoReport) -> list[str]:
    return [finding.rule_id for finding in report.findings]


@pytest.mark.parametrize(
    ("name", "profile"),
    [("x-workspace", "workspace"), ("x-backlog", "backlog"), ("plain", "common")],
)
def test_repository_profile_follows_name_and_full_name(fake_github, name, profile) -> None:
    fake_github.add_repo(name, {})

    report = process_repo(fake_github, PROFILE_CONFIG, repo_named(fake_github, name), fix=False)

    assert report.profile == profile


def test_rules_run_only_on_repositories_of_their_profile(fake_github) -> None:
    fake_github.add_repo("x-workspace", {})
    fake_github.add_repo("plain", {})

    workspace = process_repo(
        fake_github, PROFILE_CONFIG, repo_named(fake_github, "x-workspace"), fix=False
    )
    common = process_repo(fake_github, PROFILE_CONFIG, repo_named(fake_github, "plain"), fix=False)

    assert finding_ids(workspace) == ["only-workspace"]
    assert finding_ids(common) == ["only-common"]


def test_rule_with_only_reports_only_on_listed_repositories(fake_github) -> None:
    rule = RequiredLines.from_options(
        {"id": "pilot", "path": ".gitignore", "lines": ".env", "only": ["pilot-*"]}, Path()
    )
    config = Config(owners=["owner"], rules=[rule])
    fake_github.add_repo("pilot-app", {})
    fake_github.add_repo("plain", {})

    listed = process_repo(fake_github, config, repo_named(fake_github, "pilot-app"), fix=False)
    other = process_repo(fake_github, config, repo_named(fake_github, "plain"), fix=False)

    assert finding_ids(listed) == ["pilot"]
    assert finding_ids(other) == []


def test_conflicting_profiles_are_an_error_and_other_repositories_continue(fake_github) -> None:
    fake_github.add_repo("x-backlog-workspace", {})
    fake_github.add_repo("-backlog", {})
    config = replace(PROFILE_CONFIG, profiles={**PROFILES, "backlog": ["*-backlog*"]})

    conflict = process_repo(
        fake_github, config, repo_named(fake_github, "x-backlog-workspace"), fix=True
    )
    other = process_repo(fake_github, config, repo_named(fake_github, "-backlog"), fix=False)

    assert conflict.outcome is Outcome.ERROR
    assert "backlog, workspace" in conflict.detail
    assert conflict.profile == "backlog, workspace"
    assert other.outcome is Outcome.COMPLIANT
    assert other.profile == "backlog"


def test_auto_merge_counts_only_rulesets_of_the_repository_profile(fake_github) -> None:
    ruleset = replace(VERIFY_RULE, profiles=["workspace"])
    config = Config(
        owners=["owner"],
        rules=[profile_rule("gi", "common", "workspace"), SETTINGS_RULE, ruleset],
        profiles={"workspace": ["*-workspace"]},
        auto_merge=True,
    )
    for name in ("app-workspace", "app"):
        fake_github.add_repo(
            name,
            {VERIFY_PATH: VERIFY_WORKFLOW},
            settings={"delete_branch_on_merge": False},
        )

    workspace = process_repo(
        fake_github, config, repo_named(fake_github, "app-workspace"), fix=True
    )
    common = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert workspace.auto_merge == "enabled (squash)"
    assert common.auto_merge == VERIFY_NOT_REQUIRED


def test_remote_file_sync_source_is_read_once_per_run(fake_github) -> None:
    fake_github.add_repo("hub", {"s.json": "{}\n"}, owner="org")
    for name in ("a", "b", "c"):
        fake_github.add_repo(name, {})
    rule = FileSync.from_options(
        {"id": "schema", "path": "s.json", "source": "s.json", "source_repo": "org/hub"}, Path()
    )
    config = Config(owners=["owner"], rules=[rule])
    cache = RepoFileCache()

    for name in ("a", "b", "c"):
        report = process_repo(
            fake_github, config, repo_named(fake_github, name), fix=False, repo_files=cache
        )
        assert report.findings == [Finding("schema", "s.json: missing")]

    assert fake_github.calls.count("read org/hub:s.json") == 1


def test_missing_remote_source_is_cached_and_reported_as_manual(fake_github) -> None:
    for name in ("a", "b"):
        fake_github.add_repo(name, {})
    rule = FileSync.from_options(
        {"id": "schema", "path": "s.json", "source": "s.json", "source_repo": "org/gone"}, Path()
    )
    config = Config(owners=["owner"], rules=[rule])
    cache = RepoFileCache()

    for name in ("a", "b"):
        report = process_repo(
            fake_github, config, repo_named(fake_github, name), fix=True, repo_files=cache
        )
        assert [f.kind for f in report.findings] == [FindingKind.MANUAL]

    assert fake_github.calls.count("read org/gone:s.json") == 1
    assert not any(call.startswith("commit") for call in fake_github.calls)


def test_denied_remote_source_is_read_once_and_reported_as_manual_everywhere(fake_github) -> None:
    fake_github.add_repo("hub", {"s.json": "{}\n"}, owner="org")
    fake_github.unreadable_repos.add("org/hub")
    for name in ("a", "b", "c"):
        fake_github.add_repo(name, {})
    rule = FileSync.from_options(
        {"id": "schema", "path": "s.json", "source": "s.json", "source_repo": "org/hub"}, Path()
    )
    config = Config(owners=["owner"], rules=[rule])
    cache = RepoFileCache()

    for name in ("a", "b", "c"):
        report = process_repo(
            fake_github, config, repo_named(fake_github, name), fix=True, repo_files=cache
        )
        assert [f.kind for f in report.findings] == [FindingKind.MANUAL]
        assert "org/hub" in report.findings[0].message

    assert fake_github.calls.count("read org/hub:s.json") == 1
    assert not any(call.startswith("commit") for call in fake_github.calls)


def test_missing_workspace_member_is_manual_and_writes_nothing(fake_github) -> None:
    manifest = (
        "repositories:\n"
        "  - name: a\n    origin: git@github.com:org/a.git\n"
        "  - name: gone\n    origin: https://github.com/org/gone\n"
    )
    fake_github.add_repo("ws", {"workspace.yaml": manifest})
    fake_github.add_repo("a", {}, owner="org")
    rule = WorkspaceMembers.from_options({"id": "members"}, Path())
    config = Config(owners=["owner"], rules=[rule])

    report = process_repo(fake_github, config, repo_named(fake_github, "ws"), fix=True)

    assert [f.kind for f in report.findings] == [FindingKind.MANUAL]
    assert "gone" in report.findings[0].message
    assert not any(call.startswith(("commit", "reset", "create_pr")) for call in fake_github.calls)


def test_workspace_member_existence_is_asked_once_per_run(fake_github) -> None:
    manifest = "repositories:\n  - name: a\n    origin: git@github.com:org/a.git\n"
    for name in ("ws1", "ws2"):
        fake_github.add_repo(name, {"workspace.yaml": manifest})
    rule = WorkspaceMembers.from_options({"id": "members"}, Path())
    config = Config(owners=["owner"], rules=[rule])
    cache = RepoFileCache()

    for name in ("ws1", "ws2"):
        report = process_repo(
            fake_github, config, repo_named(fake_github, name), fix=False, repo_files=cache
        )
        assert [f.kind for f in report.findings] == [FindingKind.MANUAL]

    assert fake_github.calls.count("exists org/a") == 1


def test_workspace_member_existence_ignores_owner_and_name_case(fake_github) -> None:
    manifest = (
        "repositories:\n"
        "  - name: a\n    origin: git@github.com:org/a.git\n"
        "  - name: b\n    origin: git@github.com:Org/A.git\n"
    )
    fake_github.add_repo("ws", {"workspace.yaml": manifest})
    rule = WorkspaceMembers.from_options({"id": "members"}, Path())
    config = Config(owners=["owner"], rules=[rule])

    process_repo(fake_github, config, repo_named(fake_github, "ws"), fix=False)

    assert sum(call.startswith("exists ") for call in fake_github.calls) == 1


CALLEE = "tyutyutyu/workflows/.github/workflows/verify.yml"
CALLER_WORKFLOW = f"on: pull_request\njobs:\n  verify:\n    uses: {CALLEE}@v1\n"
CALLER_RULE = RepoRuleset.from_options(
    {
        "id": "dr",
        "required_workflow_check": "verify",
        "reusable_workflow_checks": {CALLEE: "verify"},
    },
    Path(),
)


def caller_sync(tmp_path) -> FileSync:
    (tmp_path / "verify.yml").write_text(CALLER_WORKFLOW, encoding="utf-8")
    return FileSync.from_options(
        {"id": "fs", "path": VERIFY_PATH, "source": "verify.yml"}, tmp_path
    )


@pytest.mark.parametrize("ruleset_first", [True, False])
def test_pending_caller_is_required_whatever_the_rule_order(
    fake_github, tmp_path, ruleset_first
) -> None:
    sync = caller_sync(tmp_path)
    rules = [CALLER_RULE, sync] if ruleset_first else [sync, CALLER_RULE]
    config = Config(owners=["owner"], rules=rules, auto_merge=True)
    name = fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW})

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    [ruleset] = fake_github.repos[name].rulesets.values()
    assert required_contexts(ruleset) == ["verify / verify"]
    assert report.auto_merge == "enabled (squash)"
    head, _, is_open = fake_github.pulls[name][1]
    assert is_open
    assert fake_github.files_at(name, head)[VERIFY_PATH] == CALLER_WORKFLOW
    assert [f.message for f in report.findings] == (
        [f"ruleset {RULESET_NAME} is missing", f"{VERIFY_PATH}: differs from the template"]
        if ruleset_first
        else [f"{VERIFY_PATH}: differs from the template", f"ruleset {RULESET_NAME} is missing"]
    )


@pytest.mark.parametrize(
    ("rule", "workflow", "check"),
    [
        (VERIFY_RULE, VERIFY_WORKFLOW, "verify"),
        (CALLER_RULE, CALLER_WORKFLOW, "verify / verify"),
    ],
)
def test_a_failed_listing_does_not_weaken_the_ruleset(fake_github, rule, workflow, check) -> None:
    config = Config(owners=["owner"], rules=[RULE, rule], auto_merge=True)
    name = fake_github.add_repo("app", {VERIFY_PATH: workflow})
    ruleset_id = fake_github.add_ruleset(name, rule.payload(name, [check]))
    state = fake_github.repos[name]

    state.tree_listable = False
    unlisted = run_fix(fake_github, config)

    assert unlisted.outcome is Outcome.PR_CREATED
    assert (
        f"required check {check} is kept: .github/workflows/: the workflow files cannot be listed"
        in [f.message for f in unlisted.findings if f.kind is FindingKind.MANUAL]
    )
    assert unlisted.auto_merge == VERIFY_NOT_REQUIRED
    assert required_contexts(state.rulesets[ruleset_id]) == [check]
    assert not any("ruleset" in call for call in fake_github.calls)

    state.tree_listable = True
    listed = run_fix(fake_github, config)

    assert listed.auto_merge == "enabled (squash)"
    assert not any(f.kind is FindingKind.MANUAL for f in listed.findings)
    assert required_contexts(state.rulesets[ruleset_id]) == [check]


def test_a_removed_workflow_drops_the_check_once_the_listing_recovers(fake_github) -> None:
    config = ruleset_config(VERIFY_RULE)
    name = fake_github.add_repo("app", {}, tree_listable=False)
    ruleset_id = fake_github.add_ruleset(name, VERIFY_RULE.payload(name, ["verify"]))
    state = fake_github.repos[name]

    run_fix(fake_github, config)
    assert required_contexts(state.rulesets[ruleset_id]) == ["verify"]

    state.tree_listable = True
    run_fix(fake_github, config)
    assert required_contexts(state.rulesets[ruleset_id]) == []


def sync_rule(rule_id: str, path: str, content: str, **keys: Any) -> FileSync:
    return FileSync(id=rule_id, path=path, source="template", content=content, **keys)


# A rule and a ruleset rule that would both write directly to a repository without a conflict.
DIRECT_RULES = (SETTINGS_RULE, RULESET_RULE)
MANAGED_BLOCK = "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"


def assert_conflict(fake_github, rules, *, fix: bool, detail: str) -> RepoReport:
    """The repository `app` is an error with `detail` and only reads reached GitHub."""
    name = "owner/app"
    fake_github.repos[name].settings["delete_branch_on_merge"] = False
    config = Config(owners=["owner"], rules=[*rules, *DIRECT_RULES])

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=fix)

    assert report.outcome is Outcome.ERROR
    assert report.detail == detail
    assert all(call.startswith("read ") for call in fake_github.calls)
    assert fake_github.pulls[name] == {}
    assert list(fake_github.repos[name].branches) == ["main"]
    assert report.check_changes == ()
    return report


@pytest.mark.parametrize("fix", [False, True], ids=["check", "fix"])
@pytest.mark.parametrize("unrelated_change", [False, True])
@pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
def test_file_sync_rules_with_different_templates_conflict(
    fake_github, order, unrelated_change, fix
) -> None:
    rules = [sync_rule(f"sync-{content}", "x", f"{content}\n") for content in order]
    if unrelated_change:
        rules.append(sync_rule("other", "y", "new\n"))
    # The last write equals the repository, so the pending changes alone would not show it.
    fake_github.add_repo("app", {"x": f"{order[-1]}\n", "y": "old\n"})

    report = assert_conflict(
        fake_github, rules, fix=fix, detail="conflicting rules for x: sync-a, sync-b"
    )

    assert {"sync-a", "sync-b"} <= set(finding_ids(report))


@pytest.mark.parametrize("fix", [False, True], ids=["check", "fix"])
@pytest.mark.parametrize("unrelated_change", [False, True])
@pytest.mark.parametrize("sync_first", [False, True])
def test_file_sync_template_without_the_managed_block_conflicts(
    fake_github, sync_first, unrelated_change, fix
) -> None:
    sync = sync_rule("sync", ".gitignore", "dist/\n")
    rules = [sync, RULE] if sync_first else [RULE, sync]
    if unrelated_change:
        rules.append(sync_rule("other", "y", "new\n"))
    fake_github.add_repo("app", {".gitignore": f"dist/\n\n{MANAGED_BLOCK}", "y": "old\n"})

    assert_conflict(
        fake_github, rules, fix=fix, detail="conflicting rules for .gitignore: gi, sync"
    )


@pytest.mark.parametrize("sync_first", [False, True])
def test_file_sync_template_with_the_managed_block_does_not_conflict(
    fake_github, sync_first
) -> None:
    template = f"dist/\n\n{MANAGED_BLOCK}"
    sync = sync_rule("sync", ".gitignore", template)
    rules = [sync, RULE] if sync_first else [RULE, sync]
    name = fake_github.add_repo("app", {".gitignore": "build/\n"})
    config = Config(owners=["owner"], rules=rules)

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED
    assert fake_github.files_at(name, config.branch)[".gitignore"] == template


def test_every_conflicting_path_is_named(fake_github) -> None:
    rules = [
        sync_rule("y2", "y", "2\n"),
        sync_rule("y1", "y", "1\n"),
        sync_rule("x2", "x", "2\n"),
        sync_rule("x1", "x", "1\n"),
    ]
    fake_github.add_repo("app", {})

    assert_conflict(
        fake_github,
        rules,
        fix=True,
        detail="conflicting rules for x: x1, x2; conflicting rules for y: y1, y2",
    )


def test_separate_managed_blocks_in_one_file_do_not_conflict(fake_github) -> None:
    second = RequiredLines.from_options(
        {"id": "second", "path": ".gitignore", "lines": "dist/"}, Path()
    )
    fake_github.add_repo("app", {})
    config = Config(owners=["owner"], rules=[RULE, second])

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED


@pytest.mark.parametrize("name", ["app", "app-backlog"])
def test_file_sync_rules_of_disjoint_profiles_do_not_conflict(fake_github, name) -> None:
    rules = [
        sync_rule("common-sync", "x", "a\n"),
        sync_rule("backlog-sync", "x", "b\n", profiles=["backlog"]),
    ]
    fake_github.add_repo(name, {})
    config = Config(owners=["owner"], rules=rules, profiles={"backlog": ["*-backlog"]})

    report = process_repo(fake_github, config, repo_named(fake_github, name), fix=True)

    assert report.outcome is Outcome.PR_CREATED


@pytest.mark.parametrize(
    ("rule", "files"),
    [
        (RULE, {".gitignore": "dist/"}),
        (RULE, {".gitignore": "a\r\n# >>> github-manager: gi\r\n# <<< github-manager: gi"}),
        (RULE, {".gitignore": "a\x0cb\n"}),
        (RULE, {".gitignore": "a\u2028b\n"}),
        (replace(RULE, remove_lines=[" "]), {".gitignore": "a\n"}),
        (RenovatePreset(id="rn", preset="local>o/c", remove_extends=[]), {}),
        (
            RenovatePreset(id="rn", preset="local>o/c", remove_extends=["config:base"]),
            {"renovate.json": '{"extends": ["config:base"]}'},
        ),
        (sync_rule("sync", "x", "a\n"), {"x": "b\n"}),
        (RUNNERS_RULE, {".github/workflows/ci.yml": UBUNTU_WORKFLOW}),
        (AgentFiles(id="agents", max_bytes=100), {"AGENTS.md": "# Agents\n"}),
        (PYTHON_RULE, PYTHON_FILES),
    ],
)
def test_a_single_file_rule_never_conflicts_with_itself(fake_github, rule, files) -> None:
    fake_github.add_repo("app", files, settings={"visibility": "private"})
    config = Config(owners=["owner"], rules=[rule])
    repo = repo_named(fake_github, "app")

    assert process_repo(fake_github, config, repo, fix=False).outcome is Outcome.NEEDS_FIX
    assert process_repo(fake_github, config, repo, fix=True).outcome is Outcome.PR_CREATED


AGENTS_BEFORE_SYNC = (
    AgentFiles(id="agents", max_bytes=100),
    sync_rule("sync", "AGENTS.md", "# Agents\n"),
)


def test_agent_files_sees_an_agents_file_that_a_later_rule_creates(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    config = Config(owners=["owner"], rules=list(AGENTS_BEFORE_SYNC))

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED
    assert finding_ids(report) == ["agents", "sync"]
    files = fake_github.files_at(name, config.branch)
    assert (files["AGENTS.md"], files["CLAUDE.md"]) == ("# Agents\n", "@AGENTS.md\n")


def test_conflict_check_of_agent_files_adds_no_request(fake_github, monkeypatch) -> None:
    added: list[str] = []
    original = RemoteWorkspace.try_apply

    def try_apply(workspace: RemoteWorkspace, rule: Any) -> Any:
        before = len(fake_github.calls)
        again = original(workspace, rule)
        added.extend(fake_github.calls[before:])
        return again

    monkeypatch.setattr(RemoteWorkspace, "try_apply", try_apply)
    fake_github.add_repo("app", {"CLAUDE.md": "@AGENTS.md\n"})
    config = Config(owners=["owner"], rules=list(AGENTS_BEFORE_SYNC))

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)

    assert report.outcome is Outcome.NEEDS_FIX
    assert finding_ids(report) == ["sync"]
    assert added == []
    assert fake_github.calls == ["read CLAUDE.md@base"]


def test_conflict_check_adds_no_request_and_keeps_findings_and_diffs(
    fake_github, monkeypatch
) -> None:
    def manifest(member: str) -> str:
        return f"repositories:\n  - name: {member}\n    origin: git@github.com:owner/{member}.git\n"

    branch_requests: list[str] = []
    original = fake_github.branch_sha

    def branch_sha(repo: str, branch: str) -> str | None:
        branch_requests.append(branch)
        return original(repo, branch)

    monkeypatch.setattr(fake_github, "branch_sha", branch_sha)
    rules = [
        BranchStrategy(id="branches"),
        WorkspaceMembers(id="members", path="workspace.yaml"),
        sync_rule("manifest", "workspace.yaml", manifest("new")),
    ]
    fake_github.add_repo("app", {"workspace.yaml": manifest("old")})
    config = Config(owners=["owner"], rules=rules)

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)

    assert report.outcome is Outcome.NEEDS_FIX
    assert finding_ids(report) == ["members", "manifest"]
    assert len(report.diffs) == 1
    assert "-  - name: old\n" in report.diffs[0]
    assert "+  - name: new\n" in report.diffs[0]
    assert branch_requests == ["main", "develop"]
    assert fake_github.calls == ["read workspace.yaml@base", "exists owner/old"]


def count_ruleset_reads(fake_github) -> list[int]:
    reads: list[int] = []
    original = fake_github.get_ruleset
    fake_github.get_ruleset = lambda repo, ruleset_id: (
        reads.append(ruleset_id) or original(repo, ruleset_id)
    )
    return reads


def writes(fake_github) -> list[str]:
    return [call for call in fake_github.calls if not call.startswith("read ")]


def check_changes(fake_github, config) -> tuple[RequiredCheckChanges, ...]:
    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=False)
    return report.check_changes


def test_preview_of_the_switch_to_a_trusted_caller_equals_what_fix_writes(
    fake_github, tmp_path
) -> None:
    config = ruleset_config(caller_sync(tmp_path), CALLER_RULE)
    name = fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW})
    ruleset_id = fake_github.add_ruleset(name, CALLER_RULE.payload(name, ["verify"]))
    before = set(required_contexts(fake_github.get_ruleset(name, ruleset_id)))
    reads = count_ruleset_reads(fake_github)

    [preview] = check_changes(fake_github, config)

    assert preview == RequiredCheckChanges(
        RULESET_NAME, removed=("verify",), added=("verify / verify",)
    )
    assert reads == [ruleset_id]
    assert writes(fake_github) == []
    run_fix(fake_github, config)
    after = set(required_contexts(fake_github.repos[name].rulesets[ruleset_id]))
    assert preview.removed == tuple(sorted(before - after))
    assert preview.added == tuple(sorted(after - before))


def test_preview_of_a_missing_ruleset_adds_every_check_without_a_read(fake_github) -> None:
    rule = RepoRuleset.from_options(
        {
            "id": "dr",
            "required_status_checks": {"*": ["sonar", "lint"]},
            "required_workflow_check": "verify",
        },
        Path(),
    )
    fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW})
    reads = count_ruleset_reads(fake_github)

    assert check_changes(fake_github, ruleset_config(rule)) == (
        RequiredCheckChanges(RULESET_NAME, added=("lint", "sonar", "verify")),
    )
    assert reads == []
    assert writes(fake_github) == []


def test_preview_without_a_change_of_the_required_checks(fake_github) -> None:
    name = fake_github.add_repo("app", {})
    fake_github.add_ruleset(name, {**RULESET_RULE.payload(name), "enforcement": "disabled"})

    assert check_changes(fake_github, ruleset_config()) == (RequiredCheckChanges(RULESET_NAME),)


@pytest.mark.parametrize(
    ("rule", "check"), [(VERIFY_RULE, "verify"), (CALLER_RULE, "verify / verify")]
)
def test_preview_labels_a_check_kept_for_unlistable_files(fake_github, rule, check) -> None:
    name = fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW}, tree_listable=False)
    outdated = {**rule.payload(name, [check]), "enforcement": "disabled"}
    fake_github.add_ruleset(name, outdated)
    reads = count_ruleset_reads(fake_github)

    [preview] = check_changes(fake_github, ruleset_config(rule))

    assert preview == RequiredCheckChanges(
        RULESET_NAME, held_back=((check, "kept: the workflow files cannot be listed"),)
    )
    # One read to keep the check, one to compare the ruleset: the preview adds none.
    assert len(reads) == 2
    assert fake_github.calls == []


@pytest.mark.parametrize("listable", [True, False])
def test_preview_labels_a_check_that_is_not_added(fake_github, listable) -> None:
    push_only = VERIFY_WORKFLOW.replace("pull_request", "push")
    fake_github.add_repo("app", {VERIFY_PATH: push_only}, tree_listable=listable)

    assert check_changes(fake_github, ruleset_config(VERIFY_RULE)) == (
        RequiredCheckChanges(
            RULESET_NAME, held_back=(("verify", "not added: no workflow certainly runs it"),)
        ),
    )


def test_preview_does_not_label_a_statically_required_check_as_kept(fake_github) -> None:
    rule = RepoRuleset.from_options(
        {
            "id": "dr",
            "required_status_checks": {"*": ["verify"]},
            "required_workflow_check": "verify",
        },
        Path(),
    )
    name = fake_github.add_repo("app", {VERIFY_PATH: VERIFY_WORKFLOW}, tree_listable=False)
    fake_github.add_ruleset(name, {**rule.payload(name, ["verify"]), "enforcement": "disabled"})

    assert check_changes(fake_github, ruleset_config(rule)) == (RequiredCheckChanges(RULESET_NAME),)


def test_preview_shows_a_check_that_fix_removes_as_removed_only(fake_github) -> None:
    push_only = VERIFY_WORKFLOW.replace("pull_request", "push")
    name = fake_github.add_repo("app", {VERIFY_PATH: push_only})
    fake_github.add_ruleset(name, VERIFY_RULE.payload(name, ["verify"]))

    assert check_changes(fake_github, ruleset_config(VERIFY_RULE)) == (
        RequiredCheckChanges(RULESET_NAME, removed=("verify",)),
    )


def test_preview_does_not_label_a_statically_required_check_as_not_added(fake_github) -> None:
    rule = RepoRuleset.from_options(
        {
            "id": "dr",
            "required_status_checks": {"*": ["verify"]},
            "required_workflow_check": "verify",
        },
        Path(),
    )
    fake_github.add_repo("app", {})

    assert check_changes(fake_github, ruleset_config(rule)) == (
        RequiredCheckChanges(RULESET_NAME, added=("verify",)),
    )


def test_no_preview_without_a_ruleset_write(fake_github) -> None:
    compliant = fake_github.add_repo("app", {})
    fake_github.add_ruleset(compliant, RULESET_RULE.payload(compliant))
    fake_github.add_repo("free", {}, rulesets_available=False)
    twice = fake_github.add_repo("twice", {})
    for _ in range(2):
        fake_github.add_ruleset(twice, RULESET_RULE.payload(twice))

    for name in ("app", "free", "twice"):
        repo = repo_named(fake_github, name)
        report = process_repo(fake_github, ruleset_config(), repo, fix=False)
        assert report.check_changes == ()


def test_python_version_fixes_both_files_in_one_pull_request(fake_github) -> None:
    name = fake_github.add_repo("app", PYTHON_FILES)
    config = Config(owners=["owner"], rules=[PYTHON_RULE])

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED
    assert [call for call in fake_github.calls if call.startswith("commit")] == [
        "commit ['pyproject.toml', 'uv.lock']"
    ]
    files = fake_github.files_at(name, config.branch)
    assert files["pyproject.toml"] == '[project]\nrequires-python = ">=3.15,<3.16"\n'
    assert files["uv.lock"] == 'version = 1\nrequires-python = "==3.15.*"\n'


def test_python_version_only_reports_a_dockerfile(fake_github) -> None:
    fake_github.add_repo("app", {".python-version": "3.15\n", "Dockerfile": "FROM python:3\n"})
    config = Config(owners=["owner"], rules=[PYTHON_RULE])

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert [finding.kind for finding in report.findings] == [FindingKind.MANUAL]
    assert not any(call.startswith(("commit", "create pr")) for call in fake_github.calls)


@pytest.mark.parametrize("unusable", ["pyproject.toml", "uv.lock", ".python-version"])
def test_python_version_reports_an_unusable_file_and_keeps_other_rules(
    fake_github, unusable
) -> None:
    name = fake_github.add_repo("app", PYTHON_FILES)
    fake_github.unusable_files.add(unusable)
    config = Config(owners=["owner"], rules=[sync_rule("sync", "x", "a\n"), PYTHON_RULE])

    report = process_repo(fake_github, config, repo_named(fake_github, "app"), fix=True)

    assert report.outcome is Outcome.PR_CREATED
    assert [finding.kind for finding in report.findings] == [
        FindingKind.PULL_REQUEST,
        FindingKind.MANUAL,
    ]
    assert f"{name}:{unusable}" in report.findings[1].message
    assert [call for call in fake_github.calls if call.startswith("commit")] == ["commit ['x']"]
