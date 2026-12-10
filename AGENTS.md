
<!-- BACKLOG.MD GUIDELINES START -->
<!-- backlog.md-instructions-version: 1.53.0 -->
<CRITICAL_INSTRUCTION>

## Backlog.md Workflow

This project uses Backlog.md for task and project management.

**At the beginning of each conversation in this project, run `backlog instructions overview` before answering or taking action. Re-read it only if you have not read it yet in the current conversation.**

Use the overview to decide whether to search, read, create, or update Backlog tasks.

Before task lifecycle actions, read the matching detailed guide:
- `backlog instructions task-creation` before creating or splitting tasks
- `backlog instructions task-execution` before planning, changing status or assignee, adding a plan or implementation notes, or implementing task work
- `backlog instructions task-finalization` before checking acceptance criteria, writing final summaries, or moving tasks to terminal statuses

Use `backlog <command> --help` before running unfamiliar commands. Help shows options, fields, and examples.

Do not edit Backlog task, draft, document, decision, or milestone markdown files directly. Use the `backlog` CLI so metadata, relationships, and history stay consistent.

</CRITICAL_INSTRUCTION>
<!-- BACKLOG.MD GUIDELINES END -->

## Verification gate

Run `task dev:format && task verify`; it must exit 0.

## Conventions

- No test asserts the content of the real `github-manager.toml`; at most a load test.
- The fakes in `tests/conftest.py` follow GitHub's observed behaviour. When live behaviour differs, fix the fake and add a regression test (example: resetting the head branch to the default branch tip closes the open pull request).
- During development never write to the managed repositories; only read-only `gh` queries are allowed.
- Language: code, comments, README, agent files and Backlog records (tasks, decisions, documents) in English.
- A new rule type is complete when it is exported in `src/github_manager/rules/__init__.py` and added to `RULE_TYPES`, tested with `MemoryWorkspace` in the matching `tests/test_rules_*.py` and with `FakeGitHub` in `tests/test_engine.py`, and documented in a README subsection under "Rule types".
- Add a rule to `github-manager.toml` only when the owner asks for it.

## Pointers

- Before a design change under `src/github_manager/`: `backlog decision list --plain`.
