---
updated_date: '2026-12-06T00:13:50Z'
id: decision-1
title: Repository settings use the own REST client instead of PyGithub
date: '2026-11-13T19:04:00Z'
status: accepted
---
## Context
<!-- SECTION:CONTEXT:BEGIN -->
Decided on 2026-11-12.

Decided by: owner. Task: TASK-24.

The `GitHub` client reached everything through its standard-library transport except
`repo_settings` and `update_repo_settings`, which used PyGithub (added in 86ada10). PyGithub
brought most of the runtime dependency tree for two calls, had different error handling,
timeout and retry behaviour, and issued an extra `GET` before every settings write.
<!-- SECTION:CONTEXT:END -->
## Decision
<!-- SECTION:DECISION:BEGIN -->
Read settings with `GET /repos/{owner}/{repo}` and write them with one
`PATCH /repos/{owner}/{repo}` (the settings dict unchanged as body) on the own transport.
Remove the PyGithub dependency.
<!-- SECTION:DECISION:END -->
## Consequences
<!-- SECTION:CONSEQUENCES:BEGIN -->
- Runtime dependencies shrink to `pyyaml` and `rich`.
- Settings errors use the transport format and keep `GitHubError.status`.
- PyGithub built-in retries are gone; these calls behave like every other client call.
<!-- SECTION:CONSEQUENCES:END -->
