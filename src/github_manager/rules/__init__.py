"""Rule types. A rule inspects a repository workspace and writes the fixes it needs.

Rules never talk to GitHub directly: they read and write through a `Workspace`,
so the same code serves `check` (changes are discarded) and `fix` (file changes are
committed to a pull request, setting and ruleset changes are applied to the repository).
"""

from github_manager.rules.base import (
    NOT_READABLE,
    REQUIRED,
    Finding,
    FindingKind,
    Options,
    RequiredCheckChanges,
    Rule,
    UnreadableContentError,
    Workspace,
)
from github_manager.rules.files import AgentFiles, FileSync, RequiredFiles, RequiredLines
from github_manager.rules.python import PythonVersion
from github_manager.rules.renovate import RenovatePreset
from github_manager.rules.ruleset import RepoRuleset, required_contexts, ruleset_matches
from github_manager.rules.settings import BranchStrategy, RepoSettings, RepoVisibility
from github_manager.rules.workflows import DefaultBranchPushOnly, SelfHostedRunners
from github_manager.rules.workspace import WorkspaceMembers

__all__ = [
    "NOT_READABLE",
    "REQUIRED",
    "RULE_TYPES",
    "AgentFiles",
    "BranchStrategy",
    "DefaultBranchPushOnly",
    "FileSync",
    "Finding",
    "FindingKind",
    "Options",
    "PythonVersion",
    "RenovatePreset",
    "RepoRuleset",
    "RepoSettings",
    "RepoVisibility",
    "RequiredCheckChanges",
    "RequiredFiles",
    "RequiredLines",
    "Rule",
    "SelfHostedRunners",
    "UnreadableContentError",
    "Workspace",
    "WorkspaceMembers",
    "required_contexts",
    "ruleset_matches",
]

RULE_TYPES: dict[str, type[Rule]] = {
    rule.type_name: rule
    for rule in (
        RequiredLines,
        RenovatePreset,
        FileSync,
        BranchStrategy,
        RepoSettings,
        RepoRuleset,
        RepoVisibility,
        RequiredFiles,
        DefaultBranchPushOnly,
        SelfHostedRunners,
        WorkspaceMembers,
        AgentFiles,
        PythonVersion,
    )
}
