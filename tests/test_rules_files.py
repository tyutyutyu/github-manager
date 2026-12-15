import re
from pathlib import Path

import pytest

from github_manager.rules import (
    RULE_TYPES,
    AgentFiles,
    FileSync,
    Finding,
    FindingKind,
    RequiredFiles,
    RequiredLines,
)


def required_lines(**overrides) -> RequiredLines:
    options = {"id": "gi", "path": ".gitignore", "lines": ".env\n.idea/\n", **overrides}
    return RequiredLines.from_options(options, Path())


# --- required_lines ----------------------------------------------------------


BEGIN = "# >>> github-manager: gi"
END = "# <<< github-manager: gi"
BLOCK = f"{BEGIN}\n.env\n.idea/\n{END}\n"


def test_required_lines_compliant_file_is_untouched(make_workspace) -> None:
    text = "dist/\n\n" + BLOCK
    workspace = make_workspace({".gitignore": text})
    assert required_lines().apply(workspace) == []
    assert workspace.files == {".gitignore": text}


def test_required_lines_appends_missing_block(make_workspace) -> None:
    workspace = make_workspace({".gitignore": "dist/"})
    findings = required_lines().apply(workspace)
    assert findings == [Finding("gi", ".gitignore: managed block is missing")]
    assert workspace.files[".gitignore"] == "dist/\n\n" + BLOCK


def test_required_lines_creates_missing_file(make_workspace) -> None:
    workspace = make_workspace()
    required_lines().apply(workspace)
    assert workspace.files[".gitignore"] == BLOCK


def test_required_lines_replaces_outdated_block_in_place(make_workspace) -> None:
    workspace = make_workspace({".gitignore": f"a\n{BEGIN}\nold\n{END}\nb\n"})
    findings = required_lines().apply(workspace)
    assert findings == [Finding("gi", ".gitignore: managed block is outdated")]
    assert workspace.files[".gitignore"] == f"a\n{BLOCK}b\n"


def test_required_lines_removes_unwanted_lines(make_workspace) -> None:
    workspace = make_workspace({".gitignore": "x/\n  .claude/\n" + BLOCK + ".claude/\n"})
    findings = required_lines(remove_lines=[".claude/"]).apply(workspace)
    assert findings == [Finding("gi", ".gitignore: unwanted lines: .claude/, .claude/")]
    assert workspace.files[".gitignore"] == "x/\n" + BLOCK


def test_required_lines_custom_comment_and_final_newline(make_workspace) -> None:
    block = "// >>> github-manager: gi\n.env\n.idea/\n// <<< github-manager: gi"
    workspace = make_workspace({"f": block})
    findings = required_lines(path="f", comment="//").apply(workspace)
    assert findings == [Finding("gi", "f: missing final newline")]
    assert workspace.files["f"] == block + "\n"


@pytest.mark.parametrize(
    ("overrides", "before"),
    [
        ({"remove_lines": [" "]}, "a\n"),
        ({}, "a\x0cb\n"),
        ({}, "a\u2028b\n"),
    ],
)
def test_required_lines_second_apply_finds_nothing(make_workspace, overrides, before) -> None:
    workspace = make_workspace({".gitignore": before})
    rule = required_lines(**overrides)
    rule.apply(workspace)
    fixed = workspace.files[".gitignore"]

    assert rule.apply(workspace) == []
    assert workspace.files[".gitignore"] == fixed
    assert fixed.startswith(before)


@pytest.mark.parametrize("comment", [" #", "# ", "#\n"])
def test_required_lines_rejects_whitespace_around_comment(comment) -> None:
    with pytest.raises(ValueError, match="'comment' must not have surrounding whitespace"):
        required_lines(comment=comment)


ENDINGS = pytest.mark.parametrize("ending", ["\n", "\r\n"])


def block_lines(ending: str) -> str:
    return BLOCK.replace("\n", ending)


@ENDINGS
def test_required_lines_appends_block_with_file_line_ending(make_workspace, ending) -> None:
    before = f"a{ending}b{ending}"
    workspace = make_workspace({".gitignore": before})
    findings = required_lines().apply(workspace)
    assert findings == [Finding("gi", ".gitignore: managed block is missing")]
    assert workspace.files[".gitignore"] == before + ending + block_lines(ending)


@ENDINGS
def test_required_lines_compliant_file_keeps_line_endings(make_workspace, ending) -> None:
    text = f"dist/{ending}{ending}" + block_lines(ending)
    workspace = make_workspace({".gitignore": text})
    assert required_lines().apply(workspace) == []
    assert workspace.files == {".gitignore": text}


def test_required_lines_compliant_mixed_file_is_untouched(make_workspace) -> None:
    text = f"a\r\nb\n{BEGIN}\r\n.env\n.idea/\r\n{END}\n"
    workspace = make_workspace({".gitignore": text})
    assert required_lines().apply(workspace) == []
    assert workspace.files == {".gitignore": text}


@ENDINGS
def test_required_lines_outdated_block_changes_only_block(make_workspace, ending) -> None:
    text = f"a{ending}{BEGIN}{ending}old{ending}{END}{ending}b{ending}"
    workspace = make_workspace({".gitignore": text})
    findings = required_lines().apply(workspace)
    assert findings == [Finding("gi", ".gitignore: managed block is outdated")]
    assert workspace.files[".gitignore"] == f"a{ending}{block_lines(ending)}b{ending}"


@ENDINGS
def test_required_lines_removes_only_unwanted_line(make_workspace, ending) -> None:
    text = f"x/{ending}.claude/{ending}" + block_lines(ending)
    workspace = make_workspace({".gitignore": text})
    findings = required_lines(remove_lines=[".claude/"]).apply(workspace)
    assert findings == [Finding("gi", ".gitignore: unwanted lines: .claude/")]
    assert workspace.files[".gitignore"] == f"x/{ending}" + block_lines(ending)


@pytest.mark.parametrize(
    ("before", "ending"),
    [
        ("a\r\nb\r\nc\n", "\r\n"),
        ("a\r\nb\nc\n", "\n"),
        ("a\r\nb\n", "\n"),
    ],
)
def test_required_lines_mixed_file_uses_dominant_ending(make_workspace, before, ending) -> None:
    workspace = make_workspace({".gitignore": before})
    required_lines().apply(workspace)
    assert workspace.files[".gitignore"] == before + ending + block_lines(ending)


def test_required_lines_empty_file_uses_lf(make_workspace) -> None:
    workspace = make_workspace({".gitignore": ""})
    required_lines().apply(workspace)
    assert workspace.files[".gitignore"] == BLOCK


@ENDINGS
def test_required_lines_adds_missing_final_newline_with_file_ending(make_workspace, ending) -> None:
    text = block_lines(ending).removesuffix(ending)
    workspace = make_workspace({".gitignore": text})
    findings = required_lines().apply(workspace)
    assert findings == [Finding("gi", ".gitignore: missing final newline")]
    assert workspace.files[".gitignore"] == text + ending


@pytest.mark.parametrize(
    "text",
    [f"{BEGIN}\n.env\n", f"{END}\n{BEGIN}\n", f"{BEGIN}\n{END}\n{BEGIN}\n{END}\n"],
)
def test_required_lines_reports_malformed_markers(make_workspace, text) -> None:
    workspace = make_workspace({".gitignore": text})
    findings = required_lines().apply(workspace)
    assert findings == [
        Finding("gi", ".gitignore: malformed managed block markers", kind=FindingKind.MANUAL)
    ]
    assert workspace.files[".gitignore"] == text


def test_required_lines_parses_multi_line_string(make_workspace) -> None:
    lines = "\n\n# macOS\n.DS_Store  \n\n\\#notes\n!.claude/skills/\t\n\n"
    rule = required_lines(lines=lines)
    assert rule.lines == ["# macOS", ".DS_Store", "", "\\#notes", "!.claude/skills/"]
    workspace = make_workspace()
    rule.apply(workspace)
    expected = f"{BEGIN}\n# macOS\n.DS_Store\n\n\\#notes\n!.claude/skills/\n{END}\n"
    assert workspace.files[".gitignore"] == expected
    assert rule.apply(workspace) == []


def test_required_lines_skips_excluded_repositories() -> None:
    rule = required_lines(exclude=["legacy-*"])
    assert not rule.applies_to("legacy-app")
    assert rule.applies_to("app")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"lines": ""}, "'lines' must not be empty"),
        ({"lines": "\n  \n\t\n"}, "'lines' must not be empty"),
        ({"lines": [".env"]}, "must be of type str"),
        ({"lines": ".env\n  .idea/"}, "'lines' line 2 must not be indented: '  .idea/'"),
        ({"lines": "\t.env"}, "'lines' line 1 must not be indented"),
        ({"remove_lines": [""]}, "list of non-empty strings"),
        ({"path": ""}, "must not be empty"),
        ({"colour": "red"}, "unknown keys: colour"),
    ],
)
def test_required_lines_rejects_invalid_options(overrides, message) -> None:
    with pytest.raises(ValueError, match=message):
        required_lines(**overrides)


def test_rule_requires_id() -> None:
    with pytest.raises(ValueError, match="missing required key 'id'"):
        RequiredLines.from_options({"path": "x", "lines": "y"}, Path())


# --- file_sync ---------------------------------------------------------------


def test_file_sync_writes_template(tmp_path: Path, make_workspace) -> None:
    (tmp_path / "templates").mkdir()
    (tmp_path / "templates" / "ec").write_text("root = true\n")
    rule = FileSync.from_options(
        {"id": "ec", "path": ".editorconfig", "source": "templates/ec"}, tmp_path
    )

    workspace = make_workspace()
    assert rule.apply(workspace) == [Finding("ec", ".editorconfig: missing")]
    assert rule.apply(workspace) == []

    workspace.files[".editorconfig"] = "old"
    assert rule.apply(workspace) == [Finding("ec", ".editorconfig: differs from the template")]
    assert workspace.files[".editorconfig"] == "root = true\n"


def test_file_sync_requires_existing_source(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        FileSync.from_options({"id": "ec", "path": "x", "source": "missing"}, tmp_path)


def remote_file_sync(**overrides) -> FileSync:
    options = {
        "id": "schema",
        "path": "schema.json",
        "source": "schemas/s.json",
        "source_repo": "org/hub",
        **overrides,
    }
    return FileSync.from_options(options, Path("/nonexistent"))


def test_file_sync_remote_source_writes_the_template(make_workspace) -> None:
    rule = remote_file_sync()
    workspace = make_workspace(other_repos={"org/hub": {"schemas/s.json": "{}\n"}})

    assert rule.apply(workspace) == [Finding("schema", "schema.json: missing")]
    assert workspace.files["schema.json"] == "{}\n"
    assert rule.apply(workspace) == []

    workspace.files["schema.json"] = "old"
    assert rule.apply(workspace) == [Finding("schema", "schema.json: differs from the template")]


def test_file_sync_unreadable_remote_source_is_manual_and_writes_nothing(make_workspace) -> None:
    for others in ({}, {"org/hub": {}}):
        workspace = make_workspace({"schema.json": "keep"}, other_repos=others)
        assert remote_file_sync().apply(workspace) == [
            Finding(
                "schema",
                "schema.json: source org/hub:schemas/s.json is not readable",
                kind=FindingKind.MANUAL,
            )
        ]
        assert workspace.files == {"schema.json": "keep"}


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"source_repo": "hub"}, "must be OWNER/NAME"),
        ({"source_repo": "a/b/c"}, "must be OWNER/NAME"),
        ({"source_repo": "/hub"}, "must be OWNER/NAME"),
        ({"source_repo": "org/"}, "must be OWNER/NAME"),
        ({"source": "/etc/x"}, "must be relative"),
        ({"source": "a/../b"}, "must be relative"),
        ({"extra": 1}, "unknown keys: extra"),
    ],
)
def test_file_sync_rejects_invalid_remote_options(overrides, message) -> None:
    with pytest.raises(ValueError, match=message):
        remote_file_sync(**overrides)


# --- required_files ----------------------------------------------------------

SONAR = ".github/workflows/sonarqube.yml"


def required_files(*paths: str) -> RequiredFiles:
    return RequiredFiles.from_options({"id": "rf", "paths": list(paths) or [SONAR]}, Path())


def test_required_files_existing_file_has_no_finding(make_workspace) -> None:
    workspace = make_workspace({SONAR: "on: push\n"})
    assert required_files().apply(workspace) == []
    assert workspace.files == {SONAR: "on: push\n"}


def test_required_files_empty_existing_file_counts_as_present(make_workspace) -> None:
    assert required_files().apply(make_workspace({SONAR: ""})) == []


def test_required_files_missing_file_is_manual_and_nothing_is_written(make_workspace) -> None:
    workspace = make_workspace({"README.md": "x"})
    assert required_files().apply(workspace) == [
        Finding("rf", f"{SONAR}: missing", kind=FindingKind.MANUAL)
    ]
    assert workspace.files == {"README.md": "x"}
    assert workspace.settings == {}
    assert workspace.ruleset_changes == []


def test_required_files_reports_every_missing_file_in_order(make_workspace) -> None:
    workspace = make_workspace({"b.txt": "b"})
    assert required_files("c.txt", "b.txt", "a/d.txt").apply(workspace) == [
        Finding("rf", "c.txt: missing", kind=FindingKind.MANUAL),
        Finding("rf", "a/d.txt: missing", kind=FindingKind.MANUAL),
    ]


def test_required_files_sees_pending_writes_of_earlier_rules(make_workspace) -> None:
    workspace = make_workspace()
    workspace.write(SONAR, "on: push\n")
    assert required_files().apply(workspace) == []


def test_required_files_never_reads_content(make_workspace, monkeypatch) -> None:
    def unreadable(path: str) -> str | None:
        raise AssertionError(f"content of {path} was read")

    workspace = make_workspace({"present.bin": "x"})
    workspace.write("pending.txt", "y")
    monkeypatch.setattr(workspace, "read", unreadable)
    monkeypatch.setattr(workspace, "original", unreadable)

    assert required_files("present.bin", "pending.txt", "missing.txt").apply(workspace) == [
        Finding("rf", "missing.txt: missing", kind=FindingKind.MANUAL)
    ]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({}, "missing required key 'paths'"),
        ({"paths": []}, "'paths' must not be empty"),
        ({"paths": "a.txt"}, "'paths' must be of type list"),
        ({"paths": [""]}, "'paths' must be a list of non-empty strings"),
        ({"paths": [1]}, "'paths' must be a list of non-empty strings"),
        ({"paths": ["/a.txt"]}, "'paths' item '/a.txt' must not start or end with '/'"),
        ({"paths": ["dir/"]}, "'paths' item 'dir/' must not start or end with '/'"),
        ({"paths": ["../a.txt"]}, "'paths' item '../a.txt' must not contain a '..' segment"),
        ({"paths": ["a/../b"]}, "'paths' item 'a/../b' must not contain a '..' segment"),
        ({"paths": ["a.txt", "b", "a.txt"]}, "duplicate 'paths' items: a.txt"),
        ({"paths": ["a.txt"], "typo": 1}, "unknown keys: typo"),
    ],
)
def test_required_files_rejects_invalid_options(options, message) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        RequiredFiles.from_options({"id": "rf", **options}, Path())


def test_required_files_accepts_dotted_names() -> None:
    rule = RequiredFiles.from_options({"id": "rf", "paths": ["..hidden", "a/.b"]}, Path())
    assert rule.paths == ["..hidden", "a/.b"]


# --- agent_files -------------------------------------------------------------


def agent_files(max_bytes: int = 20) -> AgentFiles:
    return AgentFiles.from_options({"id": "af", "max_bytes": max_bytes}, Path())


def over_limit(size: int, limit: int) -> Finding:
    message = f"AGENTS.md: {size} bytes, over the {limit} byte limit"
    return Finding("af", message, kind=FindingKind.MANUAL)


CLAUDE_MISSING = Finding("af", "CLAUDE.md: missing")
CLAUDE_DIFFERS = Finding(
    "af", "CLAUDE.md: content is not exactly @AGENTS.md", kind=FindingKind.MANUAL
)


def test_agent_files_is_registered() -> None:
    assert RULE_TYPES["agent_files"] is AgentFiles


@pytest.mark.parametrize("files", [{}, {"CLAUDE.md": "other\n"}, {"docs/AGENTS.md": "x" * 99}])
def test_agent_files_without_root_agents_md_is_compliant(make_workspace, files) -> None:
    workspace = make_workspace(files)
    assert agent_files().apply(workspace) == []
    assert workspace.files == files


@pytest.mark.parametrize("content", ["x" * 20, "é" * 10])
def test_agent_files_at_the_limit_has_no_finding(make_workspace, content) -> None:
    workspace = make_workspace({"AGENTS.md": content, "CLAUDE.md": "@AGENTS.md\n"})
    assert agent_files(20).apply(workspace) == []


@pytest.mark.parametrize("content", ["x" * 21, "é" * 10 + "x"])
def test_agent_files_over_the_limit_is_manual_and_nothing_is_written(
    make_workspace, content
) -> None:
    files = {"AGENTS.md": content, "CLAUDE.md": "@AGENTS.md\n"}
    workspace = make_workspace(files)
    assert agent_files(20).apply(workspace) == [over_limit(21, 20)]
    assert workspace.files == files


def test_agent_files_writes_missing_claude_md(make_workspace) -> None:
    workspace = make_workspace({"AGENTS.md": "rules\n"})
    assert agent_files().apply(workspace) == [CLAUDE_MISSING]
    assert workspace.files == {"AGENTS.md": "rules\n", "CLAUDE.md": "@AGENTS.md\n"}
    assert agent_files().apply(workspace) == []


def test_agent_files_empty_agents_md_still_needs_claude_md(make_workspace) -> None:
    assert agent_files().apply(make_workspace({"AGENTS.md": ""})) == [CLAUDE_MISSING]


@pytest.mark.parametrize("claude", ["@AGENTS.md", "@AGENTS.md\n", "@AGENTS.md\r\n"])
def test_agent_files_accepts_claude_md_pointer(make_workspace, claude) -> None:
    files = {"AGENTS.md": "rules\n", "CLAUDE.md": claude}
    workspace = make_workspace(files)
    assert agent_files().apply(workspace) == []
    assert workspace.files == files


@pytest.mark.parametrize("claude", ["", "# Rules\n", "@AGENTS.md\nmore\n", "@agents.md\n"])
def test_agent_files_other_claude_md_is_manual_and_not_overwritten(make_workspace, claude) -> None:
    files = {"AGENTS.md": "rules\n", "CLAUDE.md": claude}
    workspace = make_workspace(files)
    assert agent_files().apply(workspace) == [CLAUDE_DIFFERS]
    assert workspace.files == files


def test_agent_files_reports_size_and_claude_md_independently(make_workspace) -> None:
    missing = make_workspace({"AGENTS.md": "x" * 21})
    assert agent_files(20).apply(missing) == [over_limit(21, 20), CLAUDE_MISSING]
    assert missing.files["CLAUDE.md"] == "@AGENTS.md\n"

    differs = make_workspace({"AGENTS.md": "x" * 21, "CLAUDE.md": "other\n"})
    assert agent_files(20).apply(differs) == [over_limit(21, 20), CLAUDE_DIFFERS]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({}, "missing required key 'max_bytes'"),
        ({"max_bytes": "16384"}, "'max_bytes' must be of type int"),
        ({"max_bytes": 1.5}, "'max_bytes' must be of type int"),
        ({"max_bytes": True}, "'max_bytes' must be of type int"),
        ({"max_bytes": False}, "'max_bytes' must be of type int"),
        ({"max_bytes": 0}, "'max_bytes' must be at least 1"),
        ({"max_bytes": -1}, "'max_bytes' must be at least 1"),
        ({"max_bytes": 1, "typo": 1}, "unknown keys: typo"),
    ],
)
def test_agent_files_rejects_invalid_options(options, message) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        AgentFiles.from_options({"id": "af", **options}, Path())


def test_agent_files_accepts_the_smallest_limit() -> None:
    assert agent_files(1).max_bytes == 1
