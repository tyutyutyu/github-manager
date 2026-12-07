---
id: TASK-60
title: >-
  Az agent_files szabály bekapcsolása a github-manager.toml fájlban minden
  profilra
status: To Do
assignee: []
created_date: '2026-12-07T00:26:54Z'
labels: []
dependencies:
  - TASK-59
references:
  - github-manager.toml
  - README.md
type: chore
ordinal: 58000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context

A TASK-59 elkészíti az `agent_files` szabálytípust, de a repó `AGENTS.md` fájlja szerint a `github-manager.toml` csak a tulajdonos kérésére bővül. A tulajdonos 2026-12-07-én kérte, hogy a szabály az elkészülte után rögtön kapcsoljon be mindkét tulajdonosra (`tyutyutyu`, `tyutyutyu-org`), tudva, hogy a `CLAUDE.md` nélküli repókban ez a megfelelőségi pull requestbe új fájlt tesz.

A `github-manager.toml` szerkezete: globális `owners = ["tyutyutyu", "tyutyutyu-org"]`, a `profiles` három profilt ad (`common` implicit, `workspace`, `backlog`), és egy szabály alapértelmezésben csak a `common` profilra érvényes. Minden `[[rules]]` blokk `id`, `type`, magyarázó megjegyzés, opciók, `exclude` és szükség szerint `profiles` kulcsot tartalmaz (minta: az `actionlint-config` és a `sonarqube-workflow` szabály).

Az egységes szerződés szerint a gyökér `AGENTS.md` kemény határa 16 384 bájt; ennek forrása a tyutyutyu-org/agent-skills repó `tyu-agents-md` skillje.

## Objective

A központi szabálykészlet minden kezelt repón jelzi a 16 384 bájtnál nagyobb `AGENTS.md` fájlt és a nem `@AGENTS.md` tartalmú `CLAUDE.md`-t, a hiányzó `CLAUDE.md` pedig bekerül a megfelelőségi pull requestbe.

## Scope

### In scope

- Egy új `[[rules]]` blokk a `github-manager.toml` fájlban.

### Out of scope

- A `task repos:fix` futtatása ebből a taskból: a pull requesteket az ütemezett futás nyitja vagy frissíti.
- A kezelt repók `AGENTS.md` fájljainak zsugorítása (repónkénti munka a saját Backlogjukban).
- A szabálytípus kódjának módosítása.

## Implementation plan

1. Ellenőrizd, hogy a TASK-59 kész, és az `agent_files` szerepel a `src/github_manager/rules/__init__.py` `RULE_TYPES` regiszterében.
2. Vegyél fel a `github-manager.toml` fájlba egy blokkot a meglévők mintájára: `id = "agent-files"`, `type = "agent_files"`, `max_bytes = 16384`, `profiles = ["common", "workspace", "backlog"]`, `exclude = []`. A blokk megjegyzése angolul mondja el: mit jelez, mit javít, és hogy a határ forrása a tyutyutyu-org/agent-skills repó `tyu-agents-md` skillje.
3. Futtasd a `task repos:check -- --diff` parancsot (csak olvas), és a kimenetből jegyezd fel a lezáró összefoglalóba: hány repó kapott `agent-files` megállapítást, ebből hány `fix` (hiányzó `CLAUDE.md`) és hány `manual` (túlméret vagy eltérő `CLAUDE.md`).
4. Ha a kimenet egy repóra olyan megállapítást ad, amely nyilvánvalóan hibás (például `AGENTS.md` nélküli repó), állj meg, és jelezd a tulajdonosnak a szabály bekapcsolása helyett.

## Verification

- `uv run ruff format -q . && task verify` — a konfiguráció betölthető és a repó kapuja zöld; elvárt: 0 kilépési kód.
- `task repos:check -- --diff` — a kezelt repók állapota írás nélkül; elvárt: az `agent-files` azonosító megjelenik a megállapítások között, a parancs 0 vagy 1 kilépési kóddal fut (a 2 konfigurációs vagy API-hibát jelent).
- `task repos:check -- -r tyutyutyu-org/easy-github` — elvárt: `manual` megállapítás az `AGENTS.md` méretére mindaddig, amíg a repó saját zsugorítása el nem készül.

## Dependencies and risks

- Előfeltétel: TASK-59.
- A `profiles` lista mindhárom profilt tartalmazza, hogy minden kezelt repó látható legyen; `AGENTS.md` nélküli repóban a szabály nem ad megállapítást. Ha a tulajdonos szűkíteni akarja, a lista módosítható.
- A hiányzó `CLAUDE.md` pótlása a repónkénti egyetlen megfelelőségi pull requestbe kerül; ahol az automatikus összevonás be van kapcsolva, emberi lépés nélkül összevonódik.
- A `manual` megállapítások miatt a `check` kilépési kódja 1 marad, amíg a túlméretes repók nincsenek zsugorítva; ez elvárt állapot.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A `github-manager.toml` tartalmaz egy `agent-files` azonosítójú, `agent_files` típusú szabályt `max_bytes = 16384` értékkel, mindhárom profilra (`common`, `workspace`, `backlog`), angol magyarázó megjegyzéssel.
- [ ] #2 A `task repos:check -- --diff` konfigurációs hiba nélkül fut (a kilépési kód nem 2), és a kimenetében megjelenik az `agent-files` azonosító.
- [ ] #3 A `task repos:check -- -r tyutyutyu-org/easy-github` `manual` megállapítást ad az `AGENTS.md` méretére, amíg az a fájl 16 384 bájtnál nagyobb.
- [ ] #4 A lezáró összefoglaló rögzíti, hány repó kapott `agent-files` megállapítást, `fix` és `manual` bontásban.
- [ ] #5 A task során egyetlen kezelt repóba sem történt írás: a `task repos:fix` nem futott.
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Minden elfogadási feltétel teljesül.
- [ ] #2 A szükséges tesztek elkészültek vagy frissültek, és az `uv run ruff format -q . && task verify` 0 kilépési kóddal fut.
- [ ] #3 A végső diff nem tartalmaz ide nem tartozó módosítást, ideiglenes fájlt vagy titkot.
- [ ] #4 A lezáró összefoglaló rögzíti a megváltozott viselkedést és az ellenőrző parancsok eredményét.
<!-- DOD:END -->
