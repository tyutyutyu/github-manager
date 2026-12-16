from pathlib import Path

import pytest

from github_manager.rules import Finding, FindingKind, PythonVersion, UnreadableContentError


def python_version(**overrides) -> PythonVersion:
    return PythonVersion.from_options({"id": "py", **overrides}, Path())


def pyproject(requires: str = ">=3.15,<3.16") -> str:
    return f'[project]\nname = "app"\nrequires-python = "{requires}"\n'


def lock(requires: str = "==3.15.*") -> str:
    return (
        f'version = 1\nrequires-python = "{requires}"\n\n'
        '[[package]]\nname = "app"\nversion = "0.1.0"\n'
    )


def kinds(findings: list[Finding]) -> list[FindingKind]:
    return [finding.kind for finding in findings]


# --- requires-python ---------------------------------------------------------


@pytest.mark.parametrize("requires", [">=3.15,<3.16", " >= 3.15 , < 3.16 "])
@pytest.mark.parametrize("version", ["3.15\n", "3.15.3\n", "3.15.3\r\n"])
def test_the_minor_range_complies(make_workspace, requires, version) -> None:
    files = {".python-version": version, "pyproject.toml": pyproject(requires)}
    workspace = make_workspace(files)

    assert python_version().apply(workspace) == []
    assert workspace.files == files


@pytest.mark.parametrize(
    "requires", [">=3.15", "==3.15.3", ">=3.15.2,<3.16", ">=3.14,<3.15", "~=3.15"]
)
def test_another_value_is_rewritten_in_both_files(make_workspace, requires) -> None:
    workspace = make_workspace(
        {
            ".python-version": "3.15.3\n",
            "pyproject.toml": pyproject(requires),
            "uv.lock": lock(requires),
        }
    )

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.PULL_REQUEST]
    assert "pyproject.toml" in findings[0].message
    assert workspace.files["pyproject.toml"] == pyproject()
    assert workspace.files["uv.lock"] == lock()


def test_a_missing_lock_file_is_not_created(make_workspace) -> None:
    workspace = make_workspace({".python-version": "3.9", "pyproject.toml": pyproject()})

    python_version().apply(workspace)

    assert workspace.files["pyproject.toml"] == pyproject(">=3.9,<3.10")
    assert "uv.lock" not in workspace.files


def test_a_lock_file_that_is_already_right_is_not_written(make_workspace) -> None:
    text = lock()
    workspace = make_workspace(
        {".python-version": "3.15", "pyproject.toml": pyproject(">=3.15"), "uv.lock": text}
    )

    python_version().apply(workspace)

    assert workspace.files["uv.lock"] is text


def test_only_the_value_in_project_changes(make_workspace) -> None:
    text = (
        "# requires-python = '>=3.0'\r\n"
        "[tool.other]\r\n"
        'requires-python = ">=3.1"\r\n'
        "\r\n"
        "[project]\r\n"
        'name = "app"\r\n'
        "  requires-python   =   '>=3.15'   # keep = \"this\"\r\n"
        "[tool.more]\r\n"
        'requires-python = ">=3.15"\r\n'
    )
    workspace = make_workspace({".python-version": "3.15", "pyproject.toml": text})

    python_version().apply(workspace)

    assert workspace.files["pyproject.toml"] == text.replace("'>=3.15'", "'>=3.15,<3.16'")


def test_the_lock_keeps_its_line_endings_and_package_values(make_workspace) -> None:
    text = (
        lock(">=3.15").replace("\n", "\r\n") + '[package.metadata]\r\nrequires-python = ">=3"\r\n'
    )
    workspace = make_workspace(
        {".python-version": "3.15", "pyproject.toml": pyproject(">=3.15"), "uv.lock": text}
    )

    python_version().apply(workspace)

    assert workspace.files["uv.lock"] == text.replace('">=3.15"', '"==3.15.*"')


def test_a_second_run_gives_no_finding(make_workspace) -> None:
    workspace = make_workspace(
        {".python-version": "3.15", "pyproject.toml": pyproject(">=3.15"), "uv.lock": lock(">=3")}
    )
    python_version().apply(workspace)
    fixed = dict(workspace.files)

    assert python_version().apply(workspace) == []
    assert workspace.files == fixed


@pytest.mark.parametrize(
    "files",
    [
        {"pyproject.toml": pyproject(">=3.15")},
        {"pyproject.toml": pyproject(">=3.15"), "sub/.python-version": "3.15"},
        {"pyproject.toml": pyproject(">=3.15"), ".python-version": "3\n"},
        {"pyproject.toml": pyproject(">=3.15"), ".python-version": "3.15\n3.14\n"},
        {"pyproject.toml": pyproject(">=3.15"), ".python-version": "cpython-3.15\n"},
        {"pyproject.toml": pyproject(">=3.15"), ".python-version": "3.15.0rc1\n"},
        {"pyproject.toml": pyproject(">=3.15"), ".python-version": ""},
        {"pyproject.toml": '[project]\nname = "app"\n', ".python-version": "3.15"},
        {"pyproject.toml": "[project]\nrequires-python = 3\n", ".python-version": "3.15"},
        {"pyproject.toml": "[project\n", ".python-version": "3.15"},
    ],
)
def test_what_cannot_be_decided_is_manual(make_workspace, files) -> None:
    workspace = make_workspace(files)

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert workspace.files == files


@pytest.mark.parametrize(
    ("project", "lock_text"),
    [
        (pyproject(">=3.15"), "version = \n"),
        (pyproject(">=3.15"), "version = 1\n"),
        (pyproject(">=3.15"), 'version = 1\n"requires-python" = ">=3.15"\n'),
        ('project = { requires-python = ">=3.15" }\n', lock(">=3.15")),
        ('[project]\nrequires-python = """>=3.15"""\n', lock(">=3.15")),
    ],
)
def test_an_edit_that_cannot_be_verified_writes_neither_file(
    make_workspace, project, lock_text
) -> None:
    files = {".python-version": "3.15", "pyproject.toml": project, "uv.lock": lock_text}
    workspace = make_workspace(files)

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert workspace.files == files


@pytest.mark.parametrize("text", ["[tool.ruff]\nline-length = 100\n", 'project = "x"\n'])
def test_a_pyproject_without_a_project_table_complies(make_workspace, text) -> None:
    assert python_version().apply(make_workspace({"pyproject.toml": text})) == []


def test_nested_projects_use_the_nearest_python_version(make_workspace) -> None:
    workspace = make_workspace(
        {
            ".python-version": "3.15",
            "own/.python-version": "3.13.1",
            "own/pyproject.toml": pyproject(">=3"),
            "own/uv.lock": lock(">=3"),
            "own/deeper/pyproject.toml": pyproject(">=3"),
            "libs/a/pyproject.toml": pyproject(">=3"),
        }
    )

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.PULL_REQUEST] * 3
    assert workspace.files["own/pyproject.toml"] == pyproject(">=3.13,<3.14")
    assert workspace.files["own/uv.lock"] == lock("==3.13.*")
    assert workspace.files["own/deeper/pyproject.toml"] == pyproject(">=3.13,<3.14")
    assert workspace.files["libs/a/pyproject.toml"] == pyproject()


def test_an_unlistable_file_tree_is_manual(make_workspace) -> None:
    workspace = make_workspace({"pyproject.toml": pyproject(">=3")}, listable=False)

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert workspace.files == {"pyproject.toml": pyproject(">=3")}


# --- unreadable files --------------------------------------------------------


def unreadable_workspace(make_workspace, files: dict[str, str], path: str, *, raises: bool):
    class Unreadable(make_workspace):
        def read(self, name: str) -> str | None:
            if name != path:
                return super().read(name)
            if raises:
                raise UnreadableContentError(f"{path} is not valid UTF-8")
            return None

    return Unreadable(files)


@pytest.mark.parametrize("raises", [True, False])
@pytest.mark.parametrize("path", ["pyproject.toml", "uv.lock", ".python-version"])
def test_an_unreadable_project_file_is_manual(make_workspace, path, raises) -> None:
    files = {
        ".python-version": "3.15",
        "pyproject.toml": pyproject(">=3.15"),
        "uv.lock": lock(">=3.15"),
    }
    workspace = unreadable_workspace(make_workspace, files, path, raises=raises)

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert path in findings[0].message
    assert workspace.files == files


@pytest.mark.parametrize("raises", [True, False])
def test_an_unreadable_dockerfile_is_manual(make_workspace, raises) -> None:
    files = {".python-version": "3.15", "Dockerfile": "FROM debian\n"}
    workspace = unreadable_workspace(make_workspace, files, "Dockerfile", raises=raises)

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert "Dockerfile" in findings[0].message


# --- Dockerfiles -------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "FROM python:3.15-slim",
        "from python:3.15 AS builder",
        "FROM python",
        "FROM python@sha256:0123",
        "FROM --platform=$BUILDPLATFORM python:3.15",
        "FROM docker.io/python:3.15",
        "FROM library/python:3.15",
        "FROM docker.io/library/python:3.15",
        "FROM python:${PYTHON_VERSION}-slim",
        "FROM ghcr.io/astral-sh/uv:python3.15-trixie-slim",
        "FROM ghcr.io/astral-sh/uv:0.13.16-python3.15-alpine@sha256:0123 AS uv",
        "FROM ghcr.io/astral-sh/uv:python${V}-slim",
        "FROM \\\npython:3.15",
        "FROM \\ \r\n    python:3.15",
        "FROM --platform=linux/amd64 \\\r\n    python:3.15",
        "FROM \\\n# a comment\n    python:3.15",
        "# a comment \\\nFROM python:3.15",
    ],
)
def test_a_python_image_is_manual(make_workspace, line) -> None:
    files = {".python-version": "3.15", "Dockerfile": f"# syntax\n{line}\r\nRUN true\n"}
    workspace = make_workspace(files)

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert findings[0].message.startswith("Dockerfile: ")
    assert workspace.files == files


@pytest.mark.parametrize(
    "line",
    [
        "FROM ghcr.io/astral-sh/uv:0.13.16 AS uv",
        "FROM debian:trixie-slim",
        "FROM ${BASE_IMAGE}",
        "FROM python${SUFFIX}",
        "FROM ghcr.io/astral-sh/uv:${UV_TAG}",
        "FROM ghcr.io/astral-sh/uv:${python_tag}",
        "FROM ghcr.io/astral-sh/uv:$python_tag",
        "FROM mcr.microsoft.com/devcontainers/python:3.15",
        "FROM pythonista:1",
        "# FROM python:3.15",
        "COPY --from=python:3.15 /a /b",
    ],
)
def test_another_image_complies(make_workspace, line) -> None:
    workspace = make_workspace({".python-version": "3.15", "Dockerfile": f"{line}\n"})

    assert python_version().apply(workspace) == []


def test_a_continuation_after_the_image_is_not_part_of_its_name(make_workspace) -> None:
    files = {".python-version": "3.15", "Dockerfile": "FROM python:3.15\\\n AS builder\n"}

    findings = python_version().apply(make_workspace(files))

    assert findings[0].message.startswith("Dockerfile: FROM python:3.15 brings")


def test_the_readme_dockerfile_pattern_complies(make_workspace) -> None:
    readme = Path(__file__).parents[1].joinpath("README.md").read_text(encoding="utf-8")
    pattern = readme.split("### `python_version`")[1].split("```dockerfile\n")[1].split("```")[0]
    workspace = make_workspace({".python-version": "3.15", "Dockerfile": pattern})

    assert "uv python install" in pattern
    assert python_version().apply(workspace) == []


@pytest.mark.parametrize(
    "path",
    ["Dockerfile", "Dockerfile.dev", "a/b/Containerfile", "api.Dockerfile", "a/api.Containerfile"],
)
def test_dockerfile_names(make_workspace, path) -> None:
    workspace = make_workspace({".python-version": "3.15", path: "FROM python:3\nFROM python:2\n"})

    findings = python_version().apply(workspace)

    assert kinds(findings) == [FindingKind.MANUAL]
    assert findings[0].message.startswith(f"{path}: FROM python:3, python:2 ")


@pytest.mark.parametrize("path", ["docker-compose.yml", "docs/dockerfile.md", "Dockerfile/x.txt"])
def test_other_files_are_not_dockerfiles(make_workspace, path) -> None:
    workspace = make_workspace({".python-version": "3.15", path: "FROM python:3\n"})

    assert python_version().apply(workspace) == []


@pytest.mark.parametrize("marker", [".python-version", "a/pyproject.toml"])
def test_dockerfiles_of_a_python_repository_are_checked(make_workspace, marker) -> None:
    content = "3.15" if marker == ".python-version" else "[tool.x]\n"
    workspace = make_workspace({marker: content, "Dockerfile": "FROM python:3\n"})

    assert kinds(python_version().apply(workspace)) == [FindingKind.MANUAL]


def test_a_repository_without_python_project_files_complies(make_workspace) -> None:
    workspace = make_workspace({"Dockerfile": "FROM python:3\n", "main.py": ""})

    assert python_version().apply(workspace) == []


# --- options -----------------------------------------------------------------


def test_excluded_paths_are_skipped(make_workspace) -> None:
    files = {
        ".python-version": "3.15",
        "tests/fixtures/pyproject.toml": "[project\n",
        "tests/fixtures/deep/pyproject.toml": pyproject(">=3"),
        "legacy/Dockerfile": "FROM python:3.9\n",
    }
    workspace = make_workspace(files)

    rule = python_version(exclude_paths=["tests/fixtures/*", "legacy/Dockerfile"])

    assert rule.apply(workspace) == []
    assert workspace.files == files


def test_exclude_paths_is_case_sensitive_and_defaults_to_empty(make_workspace) -> None:
    workspace = make_workspace({".python-version": "3.15", "Dockerfile": "FROM python:3\n"})

    assert python_version().exclude_paths == []
    assert python_version(exclude_paths=["dockerfile"]).apply(workspace) != []


@pytest.mark.parametrize(
    "options",
    [{"exclude_paths": "tests/*"}, {"exclude_paths": [""]}, {"exclude_paths": [1]}, {"paths": []}],
)
def test_invalid_options_are_rejected(options) -> None:
    with pytest.raises(ValueError, match=r"exclude_paths|unknown keys"):
        python_version(**options)
