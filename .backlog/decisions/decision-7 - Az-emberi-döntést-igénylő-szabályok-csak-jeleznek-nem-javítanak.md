---
updated_date: '2026-12-06T00:13:54Z'
id: decision-7
title: Az emberi döntést igénylő szabályok csak jeleznek, nem javítanak
date: '2026-11-13T20:22:00Z'
status: accepted
---
## Context
<!-- SECTION:CONTEXT:BEGIN -->
Egyes eltérések helyes javítása nem vezethető le gépiesen (pl. egy repó láthatósága, egy tiltott ág törlése, egy hiányzó fájl tartalma, egy workflow triggere), és rossz automatikus javítás kárt okozna.

Sources:
- `src/github_manager/rules/settings.py` — `RepoVisibility`, `BranchStrategy`.
- `src/github_manager/rules/files.py` — `RequiredFiles`.
- `src/github_manager/rules/workflows.py` — `DefaultBranchPushOnly`.
- `src/github_manager/rules/base.py` — `Finding.fixable`.
- Feladatok: TASK-4, TASK-13, TASK-14.
<!-- SECTION:CONTEXT:END -->
## Decision
<!-- SECTION:DECISION:BEGIN -->
Ezek a szabályok `Finding(..., fixable=False)` találatot adnak, és nem írnak a workspace-be: `RepoVisibility` (láthatóság), `BranchStrategy` (ágstratégia), `RequiredFiles` (hiányzó fájlok), `DefaultBranchPushOnly` (workflow-trigger).
<!-- SECTION:DECISION:END -->
## Consequences
<!-- SECTION:CONSEQUENCES:BEGIN -->
- A riport kézi teendőként mutatja ezeket; a PR törzsében nem szerepelnek javításként.
- Kezelt rulesetnél a nem javítható találat az auto-merge-et is kizárja (`_verify_required`).
<!-- SECTION:CONSEQUENCES:END -->
