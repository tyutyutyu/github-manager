"""Rule foundations: the workspace protocol, findings, options and the rule base class."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, ClassVar, Protocol, Self


@dataclass(frozen=True)
class RequiredCheckChanges:
    """How a ruleset write changes the required status checks; names are sorted."""

    ruleset: str
    removed: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    # (check, reason) of the checks the rule holds back: neither added nor removed.
    held_back: tuple[tuple[str, str], ...] = ()


class UnreadableContentError(Exception):
    """A path exists, but its content cannot be used as text; the message names the file."""


class Workspace(Protocol):
    @property
    def default_branch(self) -> str: ...

    @property
    def full_name(self) -> str: ...

    def branch_exists(self, branch: str) -> bool: ...

    def read(self, path: str) -> str | None:
        """The content of a file, pending writes included; None when there is none.

        Raises `UnreadableContentError` for a path that is not a regular file, or is too
        large or not UTF-8. Other failures raise other errors.
        """
        ...

    def write(self, path: str, content: str) -> None: ...

    def paths(self, prefix: str) -> list[str] | None: ...

    def file_exists(self, path: str) -> bool:
        """Whether `path` is a file, without reading its content; pending writes count.

        A file is a blob of the commit, a symbolic link included; a directory or a
        submodule is not one. Raises when this cannot be found out.
        """
        ...

    def read_repo_file(self, repo: str, path: str) -> str | None:
        """A file on the default branch of another repository (OWNER/NAME), None when the
        file or the repository does not exist or is not readable."""
        ...

    def repo_exists(self, repo: str) -> bool:
        """Whether another repository (OWNER/NAME) exists and is readable."""
        ...

    def original(self, path: str) -> str | None:
        """The file on the default branch commit, without pending writes."""
        ...

    def original_paths(self, prefix: str) -> list[str] | None:
        """The paths on the default branch commit, without pending writes."""
        ...

    def setting(self, name: str) -> Any: ...

    def change_setting(self, name: str, value: Any) -> None: ...

    def rulesets(self) -> list[dict[str, Any]] | None: ...

    def ruleset(self, ruleset_id: int) -> dict[str, Any]: ...

    def change_ruleset(
        self,
        name: str,
        ruleset_id: int | None,
        payload: dict[str, Any],
        check_changes: RequiredCheckChanges,
    ) -> None: ...


class FindingKind(StrEnum):
    # Fixed by the compliance pull request (file changes).
    PULL_REQUEST = "pull request"
    # A setting or ruleset applied directly to the repository.
    DIRECT = "direct"
    # Only reported; a human decides.
    MANUAL = "manual"


@dataclass(frozen=True)
class Finding:
    rule_id: str
    message: str
    kind: FindingKind = FindingKind.PULL_REQUEST


REQUIRED = object()
# The implicit profile of every repository that no defined profile matches.
COMMON_PROFILE = "common"


class Options:
    """Typed access to a rule's TOML table; rejects unknown keys."""

    def __init__(self, raw: dict[str, Any]) -> None:
        self._raw = dict(raw)

    def _take(self, key: str, kind: type, default: Any) -> Any:
        if key not in self._raw:
            if default is REQUIRED:
                raise ValueError(f"missing required key {key!r}")
            return default
        value = self._raw.pop(key)
        if not isinstance(value, kind):
            raise ValueError(f"{key!r} must be of type {kind.__name__}")
        return value

    def text(self, key: str, default: Any = None) -> Any:
        value = self._take(key, str, default)
        if value is not None and not value:
            raise ValueError(f"{key!r} must not be empty")
        return value

    def text_list(self, key: str, default: Any) -> list[str]:
        value = self._take(key, list, default)
        if not all(isinstance(item, str) and item for item in value):
            raise ValueError(f"{key!r} must be a list of non-empty strings")
        return list(value)

    def text_block(self, key: str, default: Any) -> list[str]:
        """A multi-line string as lines: outer blank lines and trailing spaces dropped."""
        value = self._take(key, str, default)
        lines = [line.rstrip() for line in value.splitlines()]
        for number, line in enumerate(lines, 1):
            if line != line.lstrip():
                raise ValueError(f"{key!r} line {number} must not be indented: {line!r}")
        while lines and not lines[0]:
            lines.pop(0)
        while lines and not lines[-1]:
            lines.pop()
        if not lines:
            raise ValueError(f"{key!r} must not be empty")
        return lines

    def text_lists(self, key: str, default: Any) -> list[list[str]]:
        value = self._take(key, list, default)
        if not all(
            isinstance(item, list)
            and item
            and all(isinstance(label, str) and label for label in item)
            for item in value
        ):
            raise ValueError(f"{key!r} must be a list of non-empty lists of non-empty strings")
        return [list(item) for item in value]

    def flag(self, key: str, default: bool) -> bool:
        return self._take(key, bool, default)

    def integer(self, key: str, default: Any) -> int:
        value = self._take(key, int, default)
        # `bool` is a subclass of `int`, but `true` is not a number in TOML.
        if isinstance(value, bool):
            raise ValueError(f"{key!r} must be of type int")
        return value

    def table(self, key: str, default: Any) -> dict[str, Any]:
        return dict(self._take(key, dict, default))

    def has(self, key: str) -> bool:
        return key in self._raw

    def finish(self) -> None:
        if self._raw:
            raise ValueError(f"unknown keys: {', '.join(sorted(self._raw))}")


def _profile_names(options: Options) -> list[str]:
    names = options.text_list("profiles", [COMMON_PROFILE])
    if not names:
        raise ValueError("'profiles' must not be empty")
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"duplicate profiles: {', '.join(duplicates)}")
    return names


def line_ending(text: str) -> str:
    """Return the dominant line ending of `text`: CRLF when it ends more lines than bare LF."""
    crlf = text.count("\r\n")
    return "\r\n" if crlf > text.count("\n") - crlf else "\n"


@dataclass(frozen=True, kw_only=True)
class Rule(ABC):
    type_name: ClassVar[str]
    # False: `apply` never writes a file, so the engine's conflict check leaves the rule out.
    writes_files: ClassVar[bool] = True

    id: str
    exclude: list[str] = field(default_factory=list)
    profiles: list[str] = field(default_factory=lambda: [COMMON_PROFILE])
    # None: no restriction; an empty list: the rule applies to no repository.
    only: list[str] | None = None

    def applies_to(self, repo_name: str, full_name: str | None = None) -> bool:
        names = [repo_name] if full_name is None else [repo_name, full_name]

        def matches(patterns: list[str]) -> bool:
            return any(fnmatchcase(name, pattern) for pattern in patterns for name in names)

        if self.only is not None and not matches(self.only):
            return False
        return not matches(self.exclude)

    @abstractmethod
    def apply(self, workspace: Workspace) -> list[Finding]:
        """Report violations and write the fixed content into the workspace."""

    @classmethod
    def from_options(cls, raw: dict[str, Any], base_dir: Path) -> Self:
        options = Options(raw)
        rule = cls._build(
            options,
            base_dir,
            id=options.text("id", REQUIRED),
            exclude=options.text_list("exclude", []),
            profiles=_profile_names(options),
            only=options.text_list("only", []) if options.has("only") else None,
        )
        options.finish()
        return rule

    @classmethod
    @abstractmethod
    def _build(cls, options: Options, base_dir: Path, **common: Any) -> Self: ...


NOT_READABLE = "is not readable (the token needs Administration access)"
