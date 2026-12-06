---
updated_date: '2026-12-06T00:13:53Z'
id: decision-5
title: >-
  A repó-beállítások és a kezelt ruleset közvetlenül, visszaolvasással
  ellenőrizve kerülnek a repóra
date: '2026-11-13T20:22:00Z'
status: accepted
---
## Context
<!-- SECTION:CONTEXT:BEGIN -->
A repó-beállítások és a rulesetek nem fájlok, ezért pull requesttel nem módosíthatók. A ruleset írásánál a GitHub csendben eltérhet a kérttől, és a repóban lehetnek más, kézzel kezelt rulesetek.

Sources:
- `src/github_manager/engine.py` — `_fix`, `_apply_ruleset`.
- `src/github_manager/rules/ruleset.py` — `RepoRuleset`, `RULESET_PREFIX`, `ruleset_matches`.
- Feladat: TASK-2.
<!-- SECTION:CONTEXT:END -->
## Decision
<!-- SECTION:DECISION:BEGIN -->
`fix` alatt a beállítás-változások (`update_repo_settings`) és a ruleset-változások (`_apply_ruleset`) közvetlenül a repóra kerülnek, nem PR-ral. A ruleset írása után a program visszaolvassa és összeveti a kérttel (`ruleset_matches`); eltérésnél hibát ad, újrapróbálás nélkül. Csak a `github-manager: <rule id>` nevű (`RULESET_PREFIX`) ruleset a kezelt; a többi rulesethez a program nem nyúl.
<!-- SECTION:DECISION:END -->
## Consequences
<!-- SECTION:CONSEQUENCES:BEGIN -->
- A beállítások azonnal érvényesek, review nélkül.
- A kézzel kezelt rulesetek érintetlenek maradnak.
- Sikertelen ruleset-írás a repó hibájaként jelenik meg.
<!-- SECTION:CONSEQUENCES:END -->
