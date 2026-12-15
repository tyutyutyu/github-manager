"""Rules about file contents and presence."""

from collections import Counter
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path
from typing import Any, ClassVar, Self

from github_manager.rules.base import (
    REQUIRED,
    Finding,
    FindingKind,
    Options,
    Rule,
    Workspace,
    line_ending,
)


@dataclass(frozen=True, kw_only=True)
class RequiredLines(Rule):
    """The file must contain a managed block, delimited by marker comments, holding `lines`.

    `lines` is one multi-line string, written into the block line by line. The
    block is replaced as a whole on every fix, so changing `lines` in the
    central config updates every repository. Lines in `remove_lines` are deleted
    from the rest of the file.
    """

    type_name: ClassVar[str] = "required_lines"

    path: str
    lines: list[str]
    remove_lines: list[str] = field(default_factory=list)
    comment: str = "#"

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        comment = options.text("comment", "#")
        # The markers are compared with stripped lines, so the block would never be found.
        if comment != comment.strip():
            raise ValueError("'comment' must not have surrounding whitespace")
        return cls(
            path=options.text("path", REQUIRED),
            lines=options.text_block("lines", REQUIRED),
            remove_lines=options.text_list("remove_lines", []),
            comment=comment,
            **common,
        )

    @property
    def begin_marker(self) -> str:
        return f"{self.comment} >>> github-manager: {self.id}"

    @property
    def end_marker(self) -> str:
        return f"{self.comment} <<< github-manager: {self.id}"

    def apply(self, workspace: Workspace) -> list[Finding]:
        content = workspace.read(self.path) or ""
        newline = line_ending(content)
        # Only LF, CRLF and CR end a line: a form feed or U+2028 stays inside its line.
        current = StringIO(content, newline="").readlines()
        stripped = [line.strip() for line in current]
        begins = [i for i, line in enumerate(stripped) if line == self.begin_marker]
        ends = [i for i, line in enumerate(stripped) if line == self.end_marker]
        if len(begins) > 1 or len(ends) > 1 or len(begins) != len(ends) or begins > ends:
            message = f"{self.path}: malformed managed block markers"
            return [Finding(self.id, message, kind=FindingKind.MANUAL)]

        block = [self.begin_marker, *self.lines, self.end_marker]
        unwanted = {line.strip() for line in self.remove_lines}
        if begins:
            before, after = current[: begins[0]], current[ends[0] + 1 :]
            old_block = current[begins[0] : ends[0] + 1]
        else:
            before, after, old_block = current, [], []
        block_is_current = [line.rstrip("\r\n") for line in old_block] == block
        new_block = old_block if block_is_current else [line + newline for line in block]
        before = [line for line in before if line.strip() not in unwanted]
        after = [line for line in after if line.strip() not in unwanted]
        removed = [line for line in current if line.strip() in unwanted]
        # A separator that `remove_lines` would delete again is not added.
        if not begins and "" not in unwanted and before and before[-1].strip():
            before.append(newline)
        lines = [*before, *new_block, *after]
        result = "".join(line if line.endswith(("\n", "\r")) else line + newline for line in lines)
        if result == content:
            return []

        workspace.write(self.path, result)
        changes = []
        if not begins:
            changes.append("managed block is missing")
        elif not block_is_current:
            changes.append("managed block is outdated")
        if removed:
            changes.append(f"unwanted lines: {', '.join(line.strip() for line in removed)}")
        summary = "; ".join(changes) or "missing final newline"
        return [Finding(self.id, f"{self.path}: {summary}")]


@dataclass(frozen=True, kw_only=True)
class FileSync(Rule):
    """The file must have exactly the content of a template kept in this repository."""

    type_name: ClassVar[str] = "file_sync"

    path: str
    source: str
    source_repo: str | None = None
    # The template text of a local source; a remote source is read on every `apply`.
    content: str | None = None

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        path = options.text("path", REQUIRED)
        source = options.text("source", REQUIRED)
        source_repo = options.text("source_repo", None)
        if source_repo is None:
            return cls(
                path=path,
                source=source,
                content=(base_dir / source).read_text(encoding="utf-8"),
                **common,
            )
        parts = source_repo.split("/")
        if len(parts) != 2 or not all(parts):
            raise ValueError(f"'source_repo' {source_repo!r} must be OWNER/NAME")
        if source.startswith("/") or ".." in source.split("/"):
            raise ValueError(
                f"'source' {source!r} must be relative and must not contain a '..' segment"
            )
        return cls(path=path, source=source, source_repo=source_repo, **common)

    def _template(self, workspace: Workspace) -> str | None:
        if self.source_repo is None:
            return self.content
        return workspace.read_repo_file(self.source_repo, self.source)

    def apply(self, workspace: Workspace) -> list[Finding]:
        template = self._template(workspace)
        if template is None:
            message = f"{self.path}: source {self.source_repo}:{self.source} is not readable"
            return [Finding(self.id, message, kind=FindingKind.MANUAL)]
        current = workspace.read(self.path)
        if current == template:
            return []
        workspace.write(self.path, template)
        state = "missing" if current is None else "differs from the template"
        return [Finding(self.id, f"{self.path}: {state}")]


@dataclass(frozen=True, kw_only=True)
class RequiredFiles(Rule):
    """Every file in `paths` must exist in the repository.

    Only the existence is checked, not the content. The content differs per project and
    cannot be generated, so every missing file needs manual action and nothing is written.
    """

    type_name: ClassVar[str] = "required_files"
    writes_files: ClassVar[bool] = False

    paths: list[str]

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        paths = options.text_list("paths", REQUIRED)
        if not paths:
            raise ValueError("'paths' must not be empty")
        for path in paths:
            if path.startswith("/") or path.endswith("/"):
                raise ValueError(f"'paths' item {path!r} must not start or end with '/'")
            if ".." in path.split("/"):
                raise ValueError(f"'paths' item {path!r} must not contain a '..' segment")
        duplicates = sorted(path for path, count in Counter(paths).items() if count > 1)
        if duplicates:
            raise ValueError(f"duplicate 'paths' items: {', '.join(duplicates)}")
        return cls(paths=paths, **common)

    def apply(self, workspace: Workspace) -> list[Finding]:
        return [
            Finding(self.id, f"{path}: missing", kind=FindingKind.MANUAL)
            for path in self.paths
            if not workspace.file_exists(path)
        ]


AGENTS_FILE = "AGENTS.md"
CLAUDE_FILE = "CLAUDE.md"
CLAUDE_POINTER = f"@{AGENTS_FILE}"


@dataclass(frozen=True, kw_only=True)
class AgentFiles(Rule):
    """The root `AGENTS.md` stays within `max_bytes` and has a `CLAUDE.md` pointing to it.

    A repository without `AGENTS.md` complies. Only a missing `CLAUDE.md` is written: a
    human has to shrink an oversized `AGENTS.md` or merge an existing `CLAUDE.md` into it.
    """

    type_name: ClassVar[str] = "agent_files"

    max_bytes: int

    @classmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self:
        max_bytes = options.integer("max_bytes", REQUIRED)
        if max_bytes < 1:
            raise ValueError("'max_bytes' must be at least 1")
        return cls(max_bytes=max_bytes, **common)

    def apply(self, workspace: Workspace) -> list[Finding]:
        agents = workspace.read(AGENTS_FILE)
        if agents is None:
            return []
        findings = []
        size = len(agents.encode("utf-8"))
        if size > self.max_bytes:
            message = f"{AGENTS_FILE}: {size} bytes, over the {self.max_bytes} byte limit"
            findings.append(Finding(self.id, message, kind=FindingKind.MANUAL))
        claude = workspace.read(CLAUDE_FILE)
        if claude is None:
            workspace.write(CLAUDE_FILE, f"{CLAUDE_POINTER}\n")
            findings.append(Finding(self.id, f"{CLAUDE_FILE}: missing"))
        elif claude.strip() != CLAUDE_POINTER:
            message = f"{CLAUDE_FILE}: content is not exactly {CLAUDE_POINTER}"
            findings.append(Finding(self.id, message, kind=FindingKind.MANUAL))
        return findings
