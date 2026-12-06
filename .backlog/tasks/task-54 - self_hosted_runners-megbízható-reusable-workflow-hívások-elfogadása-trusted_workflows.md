---
id: TASK-54
title: >-
  self_hosted_runners: megbízható reusable workflow-hívások elfogadása
  (trusted_workflows)
status: Done
assignee: []
created_date: '2026-12-06T01:45:10Z'
updated_date: '2026-12-06T10:11:21Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/workflows.py
  - tests/test_rules_workflows.py
documentation:
  - README.md
priority: medium
type: enhancement
ordinal: 52000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Háttér (megerősített terv, 2026-12-06): a `verify` workflow ma repónként másolt fájl (32 példány a személyes repókban), amelyek eltérnek egymástól, és nem módosíthatók központilag. A terv szerint egy közös, nyilvános `tyutyutyu/workflows` repó tartalmazza a `verify` reusable workflow-t, amely a verziófájlokból ismeri fel az eszközláncot, és a repó `task dev:verify` célját futtatja. Minden repó szó szerint azonos hívó fájlt kap (`.github/workflows/verify.yml`), amelyet a github-manager szállít `file_sync` szabállyal; minden repóspecifikus lépés a repó `dev:verify` céljába kerül. A bevezetés fokozatos: előbb két próbarepó, majd hullámokban a többi. Három repó a mátrixos workflow-ja miatt kivétel marad, és megtartja a saját workflow-ját.

A hívó fájl egyetlen jobja egy másik repó reusable workflow-ját hívja, `runs-on` nélkül:

```yaml
jobs:
  verify:
    uses: tyutyutyu/workflows/.github/workflows/verify.yml@v1
```

A `self_hosted_runners` szabály (`SelfHostedRunners`, `src/github_manager/rules/workflows.py`) ma minden ilyen jobot kézi (`manual`) találatként jelez a privát és internal repókban. A `_job_problem` függvény `runs-on` nélküli jobnál csak a helyi hívást (`uses: ./...`) fogadja el; minden más hívásra ezt adja: `calls "<uses>" without 'runs-on' (check the runner manually)`. A README „`self_hosted_runners`” szakasza ezt a „Reported as manual” felsorolásban „external reusable workflows” néven említi.

A közös workflow a runnert maga választja a repó láthatósága szerint (privát repóban `self-hosted`). A github-manager a hívott workflow tartalmát nem olvassa, ezért a hívó jobot csak beállítás alapján tudja elfogadni. Enélkül a hívó minden privát repóban állandó kézi találatot adna.

## Objective
A `self_hosted_runners` szabály nem ad találatot arra a `runs-on` nélküli jobra, amely a `trusted_workflows` beállításban felsorolt reusable workflow-t hívja.

## Scope
### In scope
- Új opcionális beállítás: `trusted_workflows`, szövegek listája, alapértéke `[]`. Egy elem egy reusable workflow hivatkozása ref nélkül, például `tyutyutyu/workflows/.github/workflows/verify.yml`.
- Illesztés: a job `uses` értékének az utolsó `@` előtti része pontosan egyezik egy elemmel (kis- és nagybetű számít), és az `@` után nem üres ref áll. A ref értéke nem számít.
- Hatás: az ilyen job nem ad találatot, bármelyik workflow-fájlban áll, a `workflow_runs_on`-ban felsorolt fájlokat is beleértve (például egy `deploy.yml`, amely a közös `verify`-t hívja).
- Érvényesítés (konfigurációs hiba): üres elem; `@`-ot tartalmazó elem; `./`-rel kezdődő elem; ismétlődő elem.
- A fel nem sorolt külső hívások kezelése változatlan: ugyanaz a kézi találat, ugyanazzal a szöveggel.
- README „`self_hosted_runners`” szakasz: a „Checks” bekezdés, az „Options” táblázat és a „Reported as manual” bekezdés frissítése; a `SelfHostedRunners` docstringje.

### Out of scope
- A hívott workflow `runs-on` értékének ellenőrzése (a github-manager nem olvassa a hívott workflow-t).
- A `github-manager.toml` módosítása: a beállítást a közös verify hívó feladata kapcsolja be.
- A `repo_ruleset` kötelező checkje a hívó jobra (külön feladat).

## Implementation plan
1. `SelfHostedRunners._build`: olvasd be a `trusted_workflows` kulcsot `options.text_list("trusted_workflows", [])` hívással, végezd el a fenti érvényesítést, és tárold a szabály új mezőjében.
2. `_job_problem`: a `runs-on` nélküli ágban a helyi hívás (`./`) elfogadása után vizsgáld meg, hogy a `uses` szövegének utolsó `@` előtti része szerepel-e a megbízható listán, és a ref nem üres; ha igen, adj vissza `None`-t. A függvény ma az `allowed_runs_on` listát kapja; a megbízható listát add át neki új paraméterként, és a `_check_file` hívását igazítsd hozzá. A `_rewritable` és a `_replacement` viselkedése nem változik.
3. Tesztek a `tests/test_rules_workflows.py`-ban, a `test_self_hosted_runners_allow_local_reusable_workflow` mellé, a `runners_rule` és a `job_workspace` segédfüggvényekkel:
   - megbízható hívás privát repóban: nincs találat, nincs írás;
   - ugyanaz a hívás más reffel (`@main`, 40 jegyű commit-azonosító): nincs találat;
   - fel nem sorolt külső hívás: a mai kézi találat, változatlan szöveggel;
   - eltérő kis- és nagybetűs írás, illetve ref nélküli `uses`: a mai kézi találat;
   - megbízható hívás egy `workflow_runs_on`-ban felsorolt fájlban (minta: `zhukov_rule`, `zhukov_workspace`): nincs találat;
   - az érvénytelen beállítások a `test_self_hosted_runners_reject_invalid_options` paraméterlistájában.
4. README és docstring a Scope szerint.

## Verification
- `uv run ruff format -q . && task verify` — a teljes ellenőrzés sikeres.
- `uv run pytest tests/test_rules_workflows.py -q` — az új és a meglévő tesztek zöldek.

## Dependencies and risks
- Nincs előfeltétel. A közös verify hívó feladata erre épül.
- Kockázat: a megbízható workflow rossz runnert választ, és ezt a szabály nem veszi észre. Kezelés: a lista rövid, kézzel karbantartott, és csak a saját közös repó workflow-it tartalmazza; a README kimondja, hogy a hívott workflow runnerét a szabály nem ellenőrzi.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 trusted_workflows nélkül a szabály viselkedése változatlan: a meglévő tesztek módosítás nélkül zöldek
- [x] #2 Privát repóban a felsorolt reusable workflow-t bármilyen nem üres reffel hívó, runs-on nélküli job nem ad találatot, és a szabály nem ír a fájlba
- [x] #3 A fel nem sorolt külső reusable workflow-hívás ugyanazt a kézi találatot adja, mint ma, változatlan szöveggel
- [x] #4 A megbízható hívás a workflow_runs_on-ban felsorolt workflow-fájlban sem ad találatot
- [x] #5 Az érvénytelen trusted_workflows érték (üres elem, @-ot tartalmazó elem, ./-rel kezdődő elem, ismétlődő elem) konfigurációs hiba
- [x] #6 A README self_hosted_runners szakasza leírja a beállítást, és kimondja, hogy a hívott workflow runnerét a szabály nem ellenőrzi
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 A `uv run ruff format -q . && task verify` sikeres
- [x] #2 Egyik kezelt repóba sem történt írás (nem futott `task repos:fix`)
- [x] #3 A diff nem tartalmaz a feladathoz nem tartozó változást, ideiglenes fájlt vagy titkot
- [x] #4 A záró összefoglaló rögzíti a megváltozott viselkedést és a verifikáció eredményét
- [x] #5 A github-manager.toml nem változott
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-54-self-hosted-runners-megbizhato-reusable-workflow.

Validation (finalization): `uv run ruff format -q . && task verify` exit 0 — lint, ty, deptry, audit, build OK; 805 passed, 1 skipped (sandbox integration test, GITHUB_MANAGER_SANDBOX_REPO not set); coverage 99.37%. Existing tests unchanged, only new tests added. github-manager.toml unchanged; no repos:fix run.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
A `self_hosted_runners` szabály új, opcionális `trusted_workflows` beállítást kapott (alapérték `[]`). Ha egy `runs-on` nélküli job `uses` értékének utolsó `@` előtti része pontosan (kis-/nagybetű érzékenyen) egyezik egy felsorolt elemmel, és a ref nem üres, a job nem ad találatot — bármely workflow-fájlban, a `workflow_runs_on` fájlokat is beleértve. A fel nem sorolt külső hívások ugyanazt a kézi találatot adják változatlan szöveggel. Konfigurációs hiba: üres elem, `@`-ot tartalmazó, `./`-rel kezdődő vagy ismétlődő elem. A README `self_hosted_runners` szakasza (Checks, Options, Reported as manual) és a `SelfHostedRunners` docstring frissült; a README kimondja, hogy a hívott workflow runnerét a szabály nem ellenőrzi.

Miért: a közös `tyutyutyu/workflows` verify hívó minden privát repóban állandó kézi találatot adott volna.

Verifikáció: `uv run ruff format -q . && task verify` sikeres (805 passed, 1 skipped, lefedettség 99,37%). A github-manager.toml nem változott, kezelt repóba nem történt írás.

Kockázat: a megbízható workflow runner-választását a szabály nem ellenőrzi; a beállítás bekapcsolása a közös verify hívó feladatára vár.
<!-- SECTION:FINAL_SUMMARY:END -->
