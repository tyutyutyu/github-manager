from pathlib import Path

import pytest

from github_manager import cli
from github_manager.cli import EXIT_ERROR, EXIT_FINDINGS, EXIT_OK, main
from github_manager.config import load_config
from github_manager.github import GitHubError
from github_manager.rules import RepoRuleset

CONFIG = """
owners = ["owner"]
[[rules]]
id = "gi"
type = "required_lines"
path = ".gitignore"
lines = ".env"
[[rules]]
id = "rn"
type = "renovate_preset"
preset = "local>o/c"
exclude = ["*"]
"""


@pytest.fixture(autouse=True)
def plain_output(monkeypatch) -> None:
    """Colour detection must not depend on the environment the tests run in (CI)."""
    for name in ("GITHUB_ACTIONS", "FORCE_COLOR", "NO_COLOR", "TTY_COMPATIBLE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def config_path(tmp_path: Path) -> Path:
    path = tmp_path / "github-manager.toml"
    path.write_text(CONFIG)
    return path


def run(fake_github, config_path: Path, *args: str) -> int:
    return main(["--config", str(config_path), *args], api_factory=lambda: fake_github)


def test_repos_lists_selected_repositories(fake_github, config_path, capsys) -> None:
    fake_github.add_repo("app", {}, default_branch="develop")
    assert run(fake_github, config_path, "repos") == EXIT_OK
    assert capsys.readouterr().out == "owner/app (develop)\n"


def test_check_exit_codes_and_output(fake_github, config_path, capsys) -> None:
    fake_github.add_repo(
        "ok", {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    )
    assert run(fake_github, config_path, "check") == EXIT_OK

    fake_github.add_repo("bad", {})
    assert run(fake_github, config_path, "check", "--diff") == EXIT_FINDINGS
    out = capsys.readouterr().out
    assert "\x1b[" not in out
    assert "owner/ok" not in out
    assert (
        "✖ owner/bad  needs fix  [common]\n    fix     gi  .gitignore: managed block is missing\n"
        in out
    )
    assert "\n      +.env\n" in out
    assert out.endswith("\n2 repositories  ✔ 1 compliant  ✖ 1 needs fix\n")
    assert fake_github.pulls["owner/bad"] == {}


def test_verbose_lists_compliant_repositories(fake_github, config_path, capsys) -> None:
    fake_github.add_repo(
        "ok", {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    )
    assert run(fake_github, config_path, "check", "-v") == EXIT_OK
    assert (
        capsys.readouterr().out
        == "✔ owner/ok  compliant  [common]\n\n1 repositories  ✔ 1 compliant\n"
    )


@pytest.mark.parametrize("variable", ["FORCE_COLOR", "GITHUB_ACTIONS"])
def test_output_is_coloured_on_a_terminal_and_in_actions(
    fake_github, config_path, monkeypatch, capsys, variable
) -> None:
    monkeypatch.setenv(variable, "true" if variable == "GITHUB_ACTIONS" else "1")
    stale = "# >>> github-manager: gi\nstale\n# <<< github-manager: gi\n"
    fake_github.add_repo("bad", {".gitignore": stale})
    assert run(fake_github, config_path, "check", "--diff") == EXIT_FINDINGS
    out = capsys.readouterr().out
    assert "\x1b[33m✖\x1b[0m \x1b[1mowner/bad\x1b[0m  \x1b[33mneeds fix\x1b[0m" in out
    assert "\x1b[32m      +.env\x1b[0m" in out
    assert "\x1b[1m      --- a/.gitignore\x1b[0m" in out
    assert "\x1b[36m      @@ " in out
    assert "\x1b[31m      -stale\x1b[0m" in out
    assert "\n       # >>> github-manager: gi\n" in out


def test_no_color_disables_colours(fake_github, config_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("NO_COLOR", "1")
    fake_github.add_repo("bad", {})
    run(fake_github, config_path, "check")
    assert "\x1b[3" not in capsys.readouterr().out


def test_findings_are_aligned_and_printed_verbatim(fake_github, tmp_path, capsys) -> None:
    path = tmp_path / "c.toml"
    path.write_text(
        CONFIG
        + '[[rules]]\nid = "runners"\ntype = "self_hosted_runners"\n'
        + 'allowed_runs_on = [["self-hosted"]]\nruns_on = ["self-hosted"]\n'
    )
    workflow = "jobs:\n  b:\n    runs-on: windows-latest\n"
    fake_github.add_repo(
        "app", {".github/workflows/ci.yml": workflow}, settings={"visibility": "private"}
    )
    assert run(fake_github, path, "check") == EXIT_FINDINGS
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "    fix     gi       .gitignore: managed block is missing"
    assert lines[2] == (
        '    manual  runners  .github/workflows/ci.yml: job b: runs-on ["windows-latest"] '
        'is not an allowed self-hosted runner (allowed: ["self-hosted"])'
    )


def test_errors_are_red_on_a_terminal(fake_github, tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert run(fake_github, tmp_path / "missing.toml", "check") == EXIT_ERROR
    captured = capsys.readouterr()
    assert captured.err.startswith("\x1b[1;31merror: config file not found")
    assert captured.out == ""


def test_printed_repositories_are_separated_by_a_blank_line(
    fake_github, config_path, capsys
) -> None:
    fake_github.add_repo("a", {})
    fake_github.add_repo("b", {})

    assert run(fake_github, config_path, "fix") == EXIT_OK
    out = capsys.readouterr().out
    assert out.startswith("✚ owner/a  pull request created")
    assert "missing\n\n✚ owner/b  pull request created" in out
    assert "\n\n\n" not in out


def test_fix_opens_pull_requests_and_writes_step_summary(
    fake_github, config_path, tmp_path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    fake_github.add_repo("bad", {})

    assert run(fake_github, config_path, "fix", "--repo", "bad") == EXIT_OK
    assert "✚ owner/bad  pull request created  [common]  https://example/owner/bad/pull/1\n" in (
        capsys.readouterr().out
    )
    assert "| owner/bad | common | pull request created https://example/owner/bad/pull/1 |" in (
        summary.read_text()
    )


def test_fix_fails_on_findings_that_need_manual_action(fake_github, tmp_path) -> None:
    path = tmp_path / "c.toml"
    path.write_text(CONFIG.replace('exclude = ["*"]', ""))
    fake_github.add_repo(
        "app",
        {
            ".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n",
            "renovate.json": "{broken",
        },
    )
    assert run(fake_github, path, "fix") == EXIT_FINDINGS


def test_fix_reports_visibility_mismatch_as_manual(fake_github, tmp_path, capsys) -> None:
    path = tmp_path / "c.toml"
    path.write_text(
        'owners = ["owner"]\n[[rules]]\nid = "rv"\ntype = "repo_visibility"\n'
        'visibility = { owner = "private" }\n'
    )
    fake_github.add_repo("app", {}, settings={"visibility": "public"})
    assert run(fake_github, path, "fix") == EXIT_FINDINGS
    assert "\n    manual  rv  visibility is " in capsys.readouterr().out
    assert not [call for call in fake_github.calls if call.startswith("settings")]


def test_errors_exit_with_error_code(fake_github, config_path, tmp_path, capsys) -> None:
    assert run(fake_github, tmp_path / "missing.toml", "check") == EXIT_ERROR
    assert "error: config file not found" in capsys.readouterr().err

    assert run(fake_github, config_path, "check", "-r", "nope") == EXIT_ERROR


def test_repository_errors_do_not_stop_the_run(fake_github, config_path, monkeypatch) -> None:
    fake_github.add_repo("a", {})
    fake_github.add_repo(
        "b", {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    )
    original = fake_github.tree_paths

    def flaky(repo: str, sha: str):
        if repo == "owner/a":
            raise GitHubError("rate limited", 403)
        return original(repo, sha)

    monkeypatch.setattr(fake_github, "tree_paths", flaky)
    assert run(fake_github, config_path, "check") == EXIT_ERROR


def test_unexpected_error_does_not_stop_the_run(
    fake_github, config_path, tmp_path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    fake_github.add_repo("a", {})
    fake_github.add_repo("b", {})
    original = fake_github.tree_paths

    def broken(repo: str, sha: str):
        if repo == "owner/a":
            raise KeyError("sha")
        return original(repo, sha)

    monkeypatch.setattr(fake_github, "tree_paths", broken)
    assert run(fake_github, config_path, "check") == EXIT_ERROR
    captured = capsys.readouterr()
    assert "✖ owner/a  error  [common]  unexpected KeyError: 'sha'\n" in captured.out
    assert "✖ owner/b  needs fix  [common]\n" in captured.out
    assert captured.out.endswith("\n2 repositories  ✖ 1 needs fix  ✖ 1 error\n")
    assert "Traceback (most recent call last)" in captured.err
    table = summary.read_text()
    assert "| owner/a | common | error unexpected KeyError: 'sha' |" in table
    assert "| owner/b | common | needs fix |" in table


def test_error_in_fix_steps_prints_the_findings(
    fake_github, config_path, monkeypatch, capsys
) -> None:
    fake_github.add_repo("app", {})

    def fail(*args, **kwargs):
        raise GitHubError("commit broke", 500)

    monkeypatch.setattr(fake_github, "commit_files", fail)
    assert run(fake_github, config_path, "fix") == EXIT_ERROR
    out = capsys.readouterr().out
    assert "✖ owner/app  error  [common]  commit broke\n" in out
    assert "    fix     gi  .gitignore: managed block is missing\n" in out


VISIBILITY_CONFIG = (
    'owners = ["owner"]\n[[rules]]\nid = "rv"\ntype = "repo_visibility"\n'
    'visibility = { owner = "private" }\n'
)
WARNING_PREFIX = "::warning title=github-manager::"


def test_exit_zero_check_with_findings_exits_ok(fake_github, config_path) -> None:
    fake_github.add_repo("bad", {})
    assert run(fake_github, config_path, "check", "--exit-zero") == EXIT_OK


def test_exit_zero_fix_with_manual_findings_exits_ok(fake_github, tmp_path) -> None:
    path = tmp_path / "c.toml"
    path.write_text(VISIBILITY_CONFIG)
    fake_github.add_repo("app", {}, settings={"visibility": "public"})
    assert run(fake_github, path, "fix", "--exit-zero") == EXIT_OK


def test_exit_zero_still_exits_with_error_on_repository_error(
    fake_github, config_path, monkeypatch
) -> None:
    fake_github.add_repo("a", {})
    fake_github.add_repo("b", {})
    original = fake_github.tree_paths

    def flaky(repo: str, sha: str):
        if repo == "owner/a":
            raise GitHubError("rate limited", 403)
        return original(repo, sha)

    monkeypatch.setattr(fake_github, "tree_paths", flaky)
    assert run(fake_github, config_path, "check", "--exit-zero") == EXIT_ERROR


@pytest.mark.parametrize("command", ["check", "fix"])
def test_exit_zero_still_exits_with_error_on_config_and_api_errors(
    fake_github, config_path, tmp_path, command
) -> None:
    missing = tmp_path / "missing.toml"
    assert run(fake_github, missing, command, "--exit-zero") == EXIT_ERROR
    assert run(fake_github, config_path, command, "--exit-zero", "-r", "nope") == EXIT_ERROR


def _warning_lines(out: str) -> list[str]:
    return [line for line in out.splitlines() if line.startswith(WARNING_PREFIX)]


@pytest.mark.parametrize("extra", [[], ["--exit-zero"]])
def test_actions_warning_counts_repositories_with_findings(
    fake_github, config_path, monkeypatch, capsys, extra
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    fake_github.add_repo("a", {})
    fake_github.add_repo("b", {})
    fake_github.add_repo(
        "ok", {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    )
    run(fake_github, config_path, "check", *extra)
    out = capsys.readouterr().out
    assert _warning_lines(out) == [f"{WARNING_PREFIX}2 repositories with unresolved findings"]
    assert f"\n{WARNING_PREFIX}2 repositories with unresolved findings\n" in out


def test_actions_warning_in_fix_counts_only_manual_findings(
    fake_github, tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    path = tmp_path / "c.toml"
    path.write_text(VISIBILITY_CONFIG)
    fake_github.add_repo("public", {}, settings={"visibility": "public"})
    fake_github.add_repo("private", {}, settings={"visibility": "private"})
    assert run(fake_github, path, "fix", "--exit-zero") == EXIT_OK
    out = capsys.readouterr().out
    assert _warning_lines(out) == [f"{WARNING_PREFIX}1 repositories with unresolved findings"]


def test_actions_warning_absent_without_findings(
    fake_github, config_path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    fake_github.add_repo(
        "ok", {".gitignore": "# >>> github-manager: gi\n.env\n# <<< github-manager: gi\n"}
    )
    assert run(fake_github, config_path, "check", "--exit-zero") == EXIT_OK
    assert "::warning" not in capsys.readouterr().out


def test_actions_warning_absent_outside_actions(fake_github, config_path, capsys) -> None:
    fake_github.add_repo("bad", {})
    assert run(fake_github, config_path, "check", "--exit-zero") == EXIT_OK
    assert "::warning" not in capsys.readouterr().out


def test_default_api_uses_resolved_token(monkeypatch) -> None:
    monkeypatch.setattr(cli, "resolve_token", lambda: "t")
    assert cli._default_api() is not None


def test_default_api_passes_owner_tokens_from_the_environment(monkeypatch) -> None:
    captured = {}

    def fake_github(token, **kwargs):
        captured.update(token=token, **kwargs)

    monkeypatch.setattr(cli, "resolve_token", lambda: "main")
    monkeypatch.setattr(cli, "GitHub", fake_github)
    monkeypatch.setenv("GH_READ_TOKEN_MY_ORG", "read")
    cli._default_api()
    assert captured["token"] == "main"  # noqa: S105
    assert captured["owner_tokens"]["my-org"] == "read"


def test_token_never_appears_in_output(fake_github, config_path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("GH_READ_TOKEN_OWNER", "s3cret-read-token")
    fake_github.add_repo("bad", {})
    run(fake_github, config_path, "check", "--diff", "-v")
    captured = capsys.readouterr()
    assert "s3cret-read-token" not in captured.out + captured.err


AUTO_MERGE_CONFIG = (
    'owners = ["owner"]\nauto_merge = true\n'
    '[[rules]]\nid = "gi"\ntype = "required_lines"\npath = ".gitignore"\nlines = ".env"\n'
    '[[rules]]\nid = "dr"\ntype = "repo_ruleset"\nrequired_workflow_check = "verify"\n'
)
VERIFY_WORKFLOW = "on: pull_request\njobs:\n  verify:\n    runs-on: ubuntu-latest\n"


def test_fix_prints_auto_merge_result_and_escapes_it_in_the_job_summary(
    fake_github, tmp_path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    path = tmp_path / "c.toml"
    path.write_text(AUTO_MERGE_CONFIG)
    fake_github.add_repo("app", {".github/workflows/verify.yml": VERIFY_WORKFLOW})
    fake_github.auto_merge_error = "GraphQL: not allowed | try\nlater"

    assert run(fake_github, path, "fix", "--repo", "app") == EXIT_OK
    output = capsys.readouterr().out
    assert "    auto-merge  failed: GraphQL: not allowed | try\nlater\n" in output
    assert "| owner/app | common | pull request created https://example/owner/app/pull/1 |" in (
        summary.read_text()
    )
    assert "| failed: GraphQL: not allowed \\| try<br>later |" in summary.read_text()


def test_fix_prints_why_auto_merge_was_skipped(fake_github, tmp_path, capsys) -> None:
    path = tmp_path / "c.toml"
    path.write_text(AUTO_MERGE_CONFIG)
    fake_github.add_repo("app", {})

    run(fake_github, path, "fix")

    assert "    auto-merge  not enabled: verify is not required\n" in capsys.readouterr().out


def test_report_and_step_summary_show_the_profile(
    fake_github, tmp_path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    path = tmp_path / "c.toml"
    path.write_text(
        CONFIG.replace(
            'owners = ["owner"]', 'owners = ["owner"]\nprofiles = { ws = ["*-ws"] }'
        ).replace('path = ".gitignore"', 'path = ".gitignore"\nprofiles = ["common", "ws"]')
    )
    fake_github.add_repo("a-ws", {})

    assert run(fake_github, path, "check") == EXIT_FINDINGS
    assert "✖ owner/a-ws  needs fix  [ws]\n" in capsys.readouterr().out
    assert "| owner/a-ws | ws | needs fix |" in summary.read_text()


def test_report_shows_the_conflicting_profiles_of_a_repository(
    fake_github, tmp_path, monkeypatch, capsys
) -> None:
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    path = tmp_path / "c.toml"
    path.write_text(
        CONFIG.replace(
            'owners = ["owner"]', 'owners = ["owner"]\nprofiles = { ws = ["*-ws"], bl = ["a-*"] }'
        )
    )
    fake_github.add_repo("a-ws", {})

    assert run(fake_github, path, "check") != 0
    assert "conflicting profiles: bl, ws" in capsys.readouterr().out
    assert "| owner/a-ws | bl, ws | error conflicting profiles: bl, ws |" in summary.read_text()


@pytest.mark.parametrize("command", ["check", "fix"])
def test_conflicting_rules_exit_with_error_and_other_repositories_continue(
    fake_github, tmp_path, capsys, command
) -> None:
    (tmp_path / "a").write_text("a\n")
    (tmp_path / "b").write_text("b\n")
    path = tmp_path / "c.toml"
    path.write_text(
        'owners = ["owner"]\n'
        '[[rules]]\nid = "sync-a"\ntype = "file_sync"\npath = "x"\nsource = "a"\n'
        '[[rules]]\nid = "sync-b"\ntype = "file_sync"\npath = "x"\nsource = "b"\n'
        'exclude = ["good"]\n'
    )
    fake_github.add_repo("bad", {"x": "b\n"})
    fake_github.add_repo("good", {})

    assert run(fake_github, path, command, "--exit-zero") == EXIT_ERROR

    out = capsys.readouterr().out
    assert "✖ owner/bad  error  [common]  conflicting rules for x: sync-a, sync-b\n" in out
    assert "owner/good" in out
    assert fake_github.pulls["owner/bad"] == {}
    assert len(fake_github.pulls["owner/good"]) == (command == "fix")


@pytest.fixture
def two_owners_path(tmp_path: Path) -> Path:
    path = tmp_path / "two-owners.toml"
    path.write_text(CONFIG.replace('owners = ["owner"]', 'owners = ["Zed", "acme-org"]'))
    return path


def select_owners(config_path: Path, *args: str) -> int:
    def no_api() -> cli.GitHubApi:
        raise AssertionError("the owner selection must not create an API client")

    return main(["--config", str(config_path), "owners", *args], api_factory=no_api)


@pytest.mark.parametrize("args", [[], ["--repo", ""]])
def test_owners_without_repository_lists_all_in_configuration_order(
    two_owners_path, capsys, args
) -> None:
    assert select_owners(two_owners_path, *args) == EXIT_OK
    assert capsys.readouterr().out == '["Zed", "acme-org"]\n'


@pytest.mark.parametrize(
    ("repo", "expected"),
    [("zed/app", "Zed"), ("ZED/App", "Zed"), ("Acme-Org/app", "acme-org")],
)
def test_owners_selects_the_configured_owner_of_the_repository(
    two_owners_path, monkeypatch, capsys, repo, expected
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")  # the line is parsed: never coloured
    assert select_owners(two_owners_path, "--repo", repo) == EXIT_OK
    assert capsys.readouterr().out == f'["{expected}"]\n'


@pytest.mark.parametrize("repo", ["app", "zed", "/app", "zed/", "/", "zed/app/x", "-zed"])
def test_owners_rejects_a_repository_that_is_not_owner_and_name(
    two_owners_path, capsys, repo
) -> None:
    assert select_owners(two_owners_path, f"--repo={repo}") == EXIT_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"error: invalid repository '{repo}': expected OWNER/NAME\n"


def test_owners_rejects_an_owner_that_is_not_configured(two_owners_path, capsys) -> None:
    assert select_owners(two_owners_path, "--repo", "zedd/app") == EXIT_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: owner not configured: 'zedd' (in 'zedd/app')\n"


RULESET_CONFIG = """
owners = ["owner"]
[[rules]]
id = "dr"
type = "repo_ruleset"
required_status_checks = { "*" = ["verify / verify", "[red]x[/]"] }
"""


@pytest.fixture
def outdated_ruleset(fake_github, tmp_path) -> Path:
    """A repository whose managed ruleset requires `verify` only."""
    path = tmp_path / "ruleset.toml"
    path.write_text(RULESET_CONFIG)
    name = fake_github.add_repo("app", {})
    rule = load_config(path).rules[0]
    assert isinstance(rule, RepoRuleset)
    fake_github.add_ruleset(name, rule.payload(name, ["verify"]))
    return path


RULESET_REPORT = (
    "✖ owner/app  needs fix  [common]\n    fix     dr  ruleset github-manager: dr is outdated\n"
)
RULESET_SUMMARY = "\n1 repositories  ✖ 1 needs fix\n"


def test_diff_prints_the_required_check_changes(fake_github, outdated_ruleset, capsys) -> None:
    assert run(fake_github, outdated_ruleset, "check", "--diff") == EXIT_FINDINGS
    assert capsys.readouterr().out == (
        RULESET_REPORT + "      required checks of ruleset github-manager: dr\n"
        "      - verify\n"
        "      + [red]x[/]\n"
        "      + verify / verify\n" + RULESET_SUMMARY
    )
    assert fake_github.calls == []


def test_output_without_diff_has_no_preview(fake_github, outdated_ruleset, capsys) -> None:
    assert run(fake_github, outdated_ruleset, "check") == EXIT_FINDINGS
    assert capsys.readouterr().out == RULESET_REPORT + RULESET_SUMMARY


def test_required_check_changes_are_coloured_like_a_diff(
    fake_github, outdated_ruleset, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("FORCE_COLOR", "1")
    run(fake_github, outdated_ruleset, "check", "--diff")
    out = capsys.readouterr().out
    assert "\x1b[31m      - verify\x1b[0m" in out
    assert "\x1b[32m      + verify / verify\x1b[0m" in out


def test_diff_says_when_the_required_checks_do_not_change(fake_github, tmp_path, capsys) -> None:
    path = tmp_path / "ruleset.toml"
    path.write_text(
        'owners = ["owner"]\n[[rules]]\nid = "dr"\ntype = "repo_ruleset"\n'
        'required_workflow_check = "verify"\n'
    )
    fake_github.add_repo("app", {})

    assert run(fake_github, path, "check", "--diff") == EXIT_FINDINGS
    assert (
        "      required checks of ruleset github-manager: dr\n"
        "        the required checks do not change (other ruleset changes are not shown)\n"
        "        verify (not added: no workflow certainly runs it)\n"
    ) in capsys.readouterr().out
