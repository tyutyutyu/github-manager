---
updated_date: '2026-12-06T00:13:55Z'
id: decision-8
title: >-
  A valódi github-manager.toml tartalmára nincs teszt, legfeljebb betöltési
  teszt
date: '2026-11-13T20:22:00Z'
status: accepted
---
## Context
<!-- SECTION:CONTEXT:BEGIN -->
A `github-manager.toml` éles konfiguráció, gyakran változik. A tartalmát rögzítő tesztek minden konfigurációváltozásnál eltörnének, és nem a kód helyességét mérnék.

Sources:
- `tests/test_config.py` — a valódi `github-manager.toml` betöltési tesztje (`load_config`), a többi teszt `tmp_path` alatti fájlokkal.
- `src/github_manager/config.py` — `load_config`.
- Feladat: TASK-12.
<!-- SECTION:CONTEXT:END -->
## Decision
<!-- SECTION:DECISION:BEGIN -->
A valódi `github-manager.toml` tartalmára nem készül teszt; legfeljebb az ellenőrizhető, hogy hibátlanul betöltődik. A szabályok és a konfiguráció viselkedését a tesztek saját, ideiglenes konfigurációval ellenőrzik.
<!-- SECTION:DECISION:END -->
## Consequences
<!-- SECTION:CONSEQUENCES:BEGIN -->
- A konfiguráció tesztmódosítás nélkül változtatható.
- A konfiguráció szándékolt tartalmát a review ellenőrzi, nem a tesztek.
<!-- SECTION:CONSEQUENCES:END -->
