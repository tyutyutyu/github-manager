"""The Python version rule."""

import re
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar, Self

from github_manager.rules.base import (
    Finding,
    FindingKind,
    Options,
    Rule,
    UnreadableContentError,
    Workspace,
)

PYPROJECT = "pyproject.toml"
VERSION_FILE = ".python-version"
LOCK_FILE = "uv.lock"
REQUIRES_PYTHON = "requires-python"
VERSION_PATTERN = re.compile(r"(?P<major>[0-9]+)\.(?P<minor>[0-9]+)(?:\.[0-9]+)?")
REQUIRES_PYTHON_LINE = re.compile(
    r"""^[ \t]*requires-python[ \t]*=[ \t]*(?P<value>"[^"\n]*"|'[^'\n]*')""", re.MULTILINE
)
DOCKERFILE_PREFIXES = ("Dockerfile", "Containerfile")
DOCKERFILE_SUFFIXES = (".Dockerfile", ".Containerfile")
FROM_LINE = re.compile(
    r"^[ \t]*(?i:FROM)[ \t]+(?:--platform=\S+[ \t]+)?(?P<image>\S+)", re.MULTILINE
)
# Docker drops comment lines, also inside a continued instruction, then joins the lines.
COMMENT_LINE = re.compile(r"^[ \t]*#.*\n?", re.MULTILINE)
LINE_CONTINUATION = re.compile(r"\\[ \t]*\r?\n")
# The `python` image of Docker Hub.
PYTHON_IMAGE = re.compile(r"(?:docker\.io/)?(?:library/)?python(?:[:@]\S*)?")
UV_IMAGE = re.compile(r"ghcr\.io/astral-sh/uv:(?P<tag>[^@\s]*)(?:@\S*)?")
ARG_EXPRESSION = re.compile(r"\$\{[^}]*\}|\$\w+")


@dataclass(frozen=True, kw_only=True)
class PythonVersion(Rule):
    """`requires-python` is the minor range of `.python-version`; Dockerfiles bring no Python.

    Every `pyproject.toml` with a `[project]` table follows the `.python-version` of its
    directory or of the nearest parent. The fix rewrites `requires-python` there and in the
    `uv.lock` next to it; a Dockerfile with a Python image is only reported. Paths matching
    `exclude_paths` are skipped.
    """

    type_name: ClassVar[str] = "python_version"

    exclude_paths: list[str]

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        return cls(exclude_paths=options.text_list("exclude_paths", []), **common)

    def apply(self, workspace: Workspace) -> list[Finding]:
        paths = workspace.paths("")
        if paths is None:
            return [self._manual("the file tree cannot be listed")]
        if not any(PurePosixPath(path).name in (PYPROJECT, VERSION_FILE) for path in paths):
            return []
        findings = []
        for path in paths:
            if any(fnmatchcase(path, pattern) for pattern in self.exclude_paths):
                continue
            name = PurePosixPath(path).name
            try:
                if name == PYPROJECT:
                    findings.extend(self._check_project(workspace, path, set(paths)))
                elif name.startswith(DOCKERFILE_PREFIXES) or name.endswith(DOCKERFILE_SUFFIXES):
                    findings.extend(self._check_dockerfile(workspace, path))
            except UnreadableContentError as exc:
                findings.append(self._manual(str(exc)))
        return findings

    def _manual(self, message: str) -> Finding:
        return Finding(self.id, message, kind=FindingKind.MANUAL)

    def _check_project(self, workspace: Workspace, path: str, paths: set[str]) -> list[Finding]:
        text = _read(workspace, path)
        try:
            document = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            return [self._manual(f"{path}: invalid TOML ({exc})")]
        project = document.get("project")
        if not isinstance(project, dict):
            return []
        current = project.get(REQUIRES_PYTHON)
        if not isinstance(current, str):
            return [self._manual(f"{path}: [project] has no {REQUIRES_PYTHON} string")]
        version_path = _nearest_version_file(path, paths)
        if version_path is None:
            return [self._manual(f"{path}: no {VERSION_FILE} in its directory or a parent")]
        version = VERSION_PATTERN.fullmatch(_read(workspace, version_path).strip())
        if version is None:
            return [self._manual(f"{version_path}: not a single X.Y or X.Y.Z version")]
        major, minor = int(version["major"]), int(version["minor"])
        wanted = f">={major}.{minor},<{major}.{minor + 1}"
        if "".join(current.split()) == wanted:
            return []
        expected = {**document, "project": {**project, REQUIRES_PYTHON: wanted}}
        fixed = _replace_requires_python(text, wanted, expected)
        if fixed is None:
            return [self._manual(f"{path}: cannot rewrite {REQUIRES_PYTHON} safely")]

        lock_path = str(PurePosixPath(path).with_name(LOCK_FILE))
        if lock_path in paths:
            lock = _read(workspace, lock_path)
            fixed_lock = _fix_lock(lock, f"=={major}.{minor}.*")
            if fixed_lock is None:
                return [self._manual(f"{lock_path}: cannot rewrite {REQUIRES_PYTHON} safely")]
            if fixed_lock != lock:
                workspace.write(lock_path, fixed_lock)
        workspace.write(path, fixed)
        return [Finding(self.id, f"{path}: {REQUIRES_PYTHON} {current!r} -> {wanted!r}")]

    def _check_dockerfile(self, workspace: Workspace, path: str) -> list[Finding]:
        text = _read(workspace, path)
        instructions = LINE_CONTINUATION.sub("", COMMENT_LINE.sub("", text))
        images = dict.fromkeys(
            match["image"]
            for match in FROM_LINE.finditer(instructions)
            if _is_python_image(match["image"])
        )
        if not images:
            return []
        return [
            self._manual(
                f"{path}: FROM {', '.join(images)} brings its own Python version; "
                f"install it from {VERSION_FILE} with `uv python install`"
            )
        ]


def _read(workspace: Workspace, path: str) -> str:
    """The content of a listed file; raises `UnreadableContentError` when there is none."""
    content = workspace.read(path)
    if content is None:
        raise UnreadableContentError(f"{path}: cannot be read")
    return content


def _is_python_image(image: str) -> bool:
    """Whether `image` is a `python` image or a Python variant of the uv image."""
    if PYTHON_IMAGE.fullmatch(image):
        return True
    uv = UV_IMAGE.fullmatch(image)
    # Only the literal part of the tag counts: an `ARG` is not resolved.
    return uv is not None and "python" in ARG_EXPRESSION.sub(" ", uv["tag"])


def _nearest_version_file(path: str, paths: set[str]) -> str | None:
    """The `.python-version` of the directory of `path`, otherwise of its nearest parent."""
    for directory in PurePosixPath(path).parents:
        candidate = str(directory / VERSION_FILE)
        if candidate in paths:
            return candidate
    return None


def _fix_lock(text: str, value: str) -> str | None:
    """`text` with the top-level `requires-python` of a `uv.lock` set to `value`, or None."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
    if REQUIRES_PYTHON not in document:
        return None
    return _replace_requires_python(text, value, {**document, REQUIRES_PYTHON: value})


def _replace_requires_python(text: str, value: str, expected: dict[str, Any]) -> str | None:
    """Replace one quoted `requires-python` value so that the text parses to `expected`.

    Only the quoted value changes. None when no single-line value gives that document.
    """
    for match in REQUIRES_PYTHON_LINE.finditer(text):
        start, end = match.span("value")
        quote = text[start]
        candidate = f"{text[:start]}{quote}{value}{quote}{text[end:]}"
        try:
            if tomllib.loads(candidate) == expected:
                return candidate
        except tomllib.TOMLDecodeError:
            continue
    return None
