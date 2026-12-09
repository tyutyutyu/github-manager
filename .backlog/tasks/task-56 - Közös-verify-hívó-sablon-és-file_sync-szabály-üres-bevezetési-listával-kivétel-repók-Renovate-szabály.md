---
id: TASK-56
title: >-
  Közös verify hívó: sablon és file_sync szabály üres bevezetési listával,
  kivétel-repók, Renovate-szabály
status: Done
assignee: []
created_date: '2026-12-06T01:45:14Z'
updated_date: '2026-12-09T02:30:42Z'
labels: []
dependencies:
  - TASK-53
  - TASK-54
  - TASK-55
references:
  - github-manager.toml
  - renovate/default.json
  - templates/backlog/backlog-verify.yml
  - tests/test_templates.py
documentation:
  - README.md
priority: medium
type: feature
ordinal: 54000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Háttér (megerősített terv, 2026-12-06): a `verify` workflow ma repónként másolt fájl (32 példány a személyes repókban), amelyek eltérnek egymástól, és nem módosíthatók központilag. A terv szerint egy közös, nyilvános `tyutyutyu/workflows` repó tartalmazza a `verify` reusable workflow-t, amely a verziófájlokból ismeri fel az eszközláncot, és a repó `task dev:verify` célját futtatja. Minden repó szó szerint azonos hívó fájlt kap (`.github/workflows/verify.yml`), amelyet a github-manager szállít `file_sync` szabállyal; minden repóspecifikus lépés a repó `dev:verify` céljába kerül. A bevezetés fokozatos: előbb két próbarepó, majd hullámokban a többi. Három repó a mátrixos workflow-ja miatt kivétel marad, és megtartja a saját workflow-ját.

Ez a feladat teszi le a github-managerben a hívó szállításának alapját, úgy, hogy még egyetlen repóra se hasson. A `tyutyutyu/workflows` repó közös workflow-ja a feladat írásakor még nem készült el (ott TASK-1, TASK-2 és TASK-3 készíti el); a szabály bevezetési listája ezért üres marad, és a próbarepók felvétele külön, későbbi lépés.

Meglévő minták:

- A backlog- és a workspace-profil közös verify workflow-ja `file_sync` szabállyal szinkronizált sablon (`templates/backlog/backlog-verify.yml`, `templates/workspace/workspace-verify.yml`; `github-manager.toml`: `backlog-verify-workflow`, `workspace-verify-workflow`; README „Backlog profile verify workflow” és „Workspace profile verify workflow and schema”).
- A sablonok tesztjei: `tests/test_templates.py` (`SYNCED_WORKFLOWS`, `test_template_passes_self_hosted_runners`, `test_template_satisfies_required_verify_check`, `test_template_pins_actions_and_needs_no_secrets`).
- A közös Renovate-előbeállítás (`renovate/default.json`) a szinkronizált fájlokat fájlnév szerint zárja ki (`matchFileNames`: a két meglévő sablon útvonala). A hívó útvonala `.github/workflows/verify.yml`; ezt a nevet a kivétel-repók saját workflow-ja is használja, ezért itt a fájlnév szerinti kizárás nem jó.

A feladat három előző feladat eredményére épül: az `only` közös kulcsra, a `self_hosted_runners` `trusted_workflows` beállítására és a `repo_ruleset` `reusable_workflow_checks` beállítására.

## Objective
A github-manager tartalmazza a közös verify hívó sablonját és a hozzá tartozó szabályt és beállításokat, üres bevezetési listával: egy repó felvétele az `only` listára elég ahhoz, hogy megkapja a hívót, a hozzá illő kötelező checkkel és runner-ellenőrzéssel.

## Scope
### In scope
- Új sablon: `templates/verify.yml`, pontosan ezzel a tartalommal:
  ```yaml
  ---
  # Managed by github-manager (file_sync): do not edit here, change
  # templates/verify.yml in the github-manager repository instead.
  # Everything specific to this repository belongs in its `task dev:verify`.
  name: verify

  on:
    pull_request:

  permissions:
    contents: read

  jobs:
    verify:
      uses: tyutyutyu/workflows/.github/workflows/verify.yml@v1
  ```
  A `---` kezdősor szándékos: így a fájl átmegy a szigorúbb YAML-ellenőrzéseken is. Ez a tartalom 2026-12-06-án ki lett próbálva az agent-skills repó beállításaival: `yamlfix --check` (`explicit_start = true`), `yamllint --strict` és `actionlint` hiba nélkül elfogadta.
- `github-manager.toml`, új `[[rules]]` blokk az `actionlint-config` után:
  - `id = "verify-workflow"`, `type = "file_sync"`, `path = ".github/workflows/verify.yml"`, `source = "templates/verify.yml"`, `profiles = ["common"]`;
  - `only = []` (bevezetési lista: a szabály egyelőre egyetlen repóra sem hat);
  - `exclude = ["tyutyutyu/dodu", "tyutyutyu/maven-mcp", "tyutyutyu-org/video-converter-cluster", "tyutyutyu/workflows"]`: az első három a kivétel-repó (mátrixos workflow-juk miatt megtartják a sajátjukat); a `tyutyutyu/workflows` a közös workflow forrásrepója, amelynek `.github/workflows/verify.yml` fájlja maga a közös workflow, ezért a hívó felülírná;
  - angol komment: mire való a hívó; az `only` a fokozatos bevezetés listája, amelyet a bevezetés végén törölni kell, hogy a szabály minden `common` repóra hasson a kivételeken kívül; az `exclude` a kivétel-repók egyetlen listája, kiegészítve a közös workflow forrásrepójával; a hivatkozott workflow-nak szerepelnie kell a `default-branch-ruleset` `reusable_workflow_checks` és a `private-self-hosted-runners` `trusted_workflows` beállításában is.
- `github-manager.toml`, `default-branch-ruleset`: `reusable_workflow_checks = { "tyutyutyu/workflows/.github/workflows/verify.yml" = "verify" }`, és a szabály kommentjének frissítése (a megbízható hívó checkje `verify / verify`).
- `github-manager.toml`, `private-self-hosted-runners`: `trusted_workflows = ["tyutyutyu/workflows/.github/workflows/verify.yml"]`, rövid angol kommenttel.
- `renovate/default.json`: új `packageRules` elem közvetlenül a „Files kept in sync from a github-manager template” elem után:
  ```json
  {
    "description": "The shared workflows are referenced by their moving major tag on purpose (the caller files are kept in sync by github-manager): no digest pin, no update pull request",
    "matchPackageNames": ["tyutyutyu/workflows"],
    "enabled": false
  }
  ```
- `tests/test_templates.py`: külön tesztek a hívó sablonra (lásd a megvalósítási tervet). A hívó nem kerül a `SYNCED_WORKFLOWS` táblába, mert a `test_template_pins_actions_and_needs_no_secrets` 40 jegyű commit-azonosítót vár, a hívó pedig szándékosan a mozgó `@v1` címkére hivatkozik.
- README: új alfejezet „Common profile verify workflow” címmel a „Workspace profile verify workflow and schema” alfejezet után, az „Auto-merge” szakasz előtt.

### Out of scope
- Bármelyik repó felvétele az `only` listára (a próbarepók felvétele későbbi lépés, a közös repó elkészülte után), és a `task repos:fix` futtatása.
- A `tyutyutyu/workflows` repó és a közös workflow létrehozása.
- A SonarQube közös workflow-ja és hívója, a `sonarqube-workflow` és a `sonarqube-main-only` szabály.
- A `deploy.yml` fájlok átírása a kezelt repókban.
- A backlog- és a workspace-profil meglévő sablonjai és a rájuk vonatkozó `matchFileNames` Renovate-szabály.
- Kódváltozás a `src/` alatt.

## Implementation plan
1. Hozd létre a `templates/verify.yml` fájlt a fenti tartalommal, a `templates/` gyökerében (az `actionlint.yaml` mellett).
2. `github-manager.toml`: vedd fel a `verify-workflow` szabályt az `actionlint-config` blokk után; egészítsd ki a `default-branch-ruleset` és a `private-self-hosted-runners` szabályt a fenti két beállítással és kommentekkel. A kommentek stílusa kövesse a többi szabályét: angol, rövid, az okot mondja el.
3. `renovate/default.json`: vedd fel az új `packageRules` elemet a megadott helyre; a többi elem ne változzon.
4. `tests/test_templates.py`, új tesztek a hívó sablon szövegével (`TEMPLATES / "verify.yml"`), a tesztben megadott beállításokkal (a valódi `github-manager.toml` tartalmát teszt nem ellenőrizheti):
   - a `SelfHostedRunners` szabály `trusted_workflows = ["tyutyutyu/workflows/.github/workflows/verify.yml"]` beállítással privát repóban nem ad találatot, és nem ír;
   - a `RepoRuleset` szabály `required_workflow_check = "verify"` és `reusable_workflow_checks = {"tyutyutyu/workflows/.github/workflows/verify.yml": "verify"}` beállítással a `verify / verify` checket követeli meg;
   - a sablon egyetlen triggere a szűrő nélküli `pull_request`; egyetlen jobja a `verify`, amelynek `uses` értéke `tyutyutyu/workflows/.github/workflows/verify.yml@v1`; a szöveg tartalmazza a `contents: read` sort, és nem tartalmaz `secrets` hivatkozást.
5. README, új alfejezet. Tartalma: a hívó fájl és a sablon útvonala; a közös workflow helye (`tyutyutyu/workflows`) és a mozgó `@v1` címke; minden repóspecifikus lépés a repó `task dev:verify` céljába tartozik; a bevezetés az `only` listával történik, a kivétel-repók az `exclude` listán vannak; a kötelező check `verify / verify` (hivatkozás a „`repo_ruleset`” szakaszra); a hívó jobot a `self_hosted_runners` a `trusted_workflows` alapján fogadja el; a kezelt repókban a Renovate nem frissíti a hivatkozást (csomagnév szerinti szabály a közös előbeállításban).
6. Futtasd a verifikációt, majd a csak olvasó ellenőrzést.

## Verification
- `uv run ruff format -q . && task verify` — a teljes ellenőrzés sikeres; a `tests/test_config.py::test_repository_config_file_is_valid` betölti a valódi configot az új kulcsokkal.
- `uv run pytest tests/test_templates.py -q` — az új sablontesztek zöldek.
- `python3 -c "import json; json.load(open('renovate/default.json'))"` — az előbeállítás érvényes JSON.
- `task repos:check -- --diff` (csak olvasó) — a `verify-workflow` szabály egyetlen repóban sem ad találatot, és a `default-branch-ruleset`, illetve a `private-self-hosted-runners` találatai nem változnak a feladat előtti futáshoz képest. A parancs a GitHub App hitelesítését használja (README „Tokens”); ha helyben nem érhető el, a lépést jelöld kihagyottnak az okkal együtt, és ne kerüld meg.

## Dependencies and risks
- Előfeltétel a három megelőző feladat: az `only` kulcs, a `trusted_workflows` és a `reusable_workflow_checks` beállítás. Nélkülük a valódi config nem töltődik be.
- Feltevés: a Renovate a hívott workflow-t `tyutyutyu/workflows` csomagnévvel azonosítja. Ezt automatikus teszt nem igazolja; a próbarepókon kell megfigyelni (a Renovate nem nyit pull requestet a hivatkozásra). Ha a feltevés nem áll, a szabály illesztését kell módosítani.
- Feltevés: a közös workflow jobjának neve `verify`. Ha más lesz, a `reusable_workflow_checks` értékét kell átírni.
- Kockázat: a sablon egy repó saját YAML-formázóján megbukik. Kezelés: a tartalom a legszigorúbb ismert beállítással ki lett próbálva; eltérés a próbarepókon derül ki, és a sablonban javítandó, nem a repókban.
- A sablon és a `github-manager.toml` beállításainak összhangját csak a kereszthivatkozó kommentek őrzik, mert a valódi config tartalmára nem lehet tesztet írni.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A templates/verify.yml létezik, és a tartalma pontosan a leírásban megadott szöveg (--- kezdősor, három kommentsor, pull_request trigger, contents: read, egyetlen verify job a tyutyutyu/workflows verify workflow-jának @v1 hívásával)
- [x] #2 A github-manager.toml verify-workflow szabálya type = "file_sync", path = ".github/workflows/verify.yml", source = "templates/verify.yml", profiles = ["common"], only = [], és az exclude lista pontosan a három kivétel-repót és a tyutyutyu/workflows forrásrepót tartalmazza OWNER/NAME alakban
- [x] #3 A default-branch-ruleset szabály reusable_workflow_checks beállítása és a private-self-hosted-runners szabály trusted_workflows beállítása a tyutyutyu/workflows/.github/workflows/verify.yml hivatkozást tartalmazza, és a három szabály kommentje kölcsönösen hivatkozik egymásra
- [x] #4 A renovate/default.json érvényes JSON, és új packageRules eleme a tyutyutyu/workflows csomagnévre enabled: false értéket ad; a többi eleme változatlan
- [x] #5 A sablontesztek igazolják, hogy a hívóra a self_hosted_runners a trusted_workflows beállítással nem ad találatot, a repo_ruleset pedig a reusable_workflow_checks beállítással a verify / verify checket követeli meg
- [x] #6 A valódi github-manager.toml betöltődik: a tests/test_config.py::test_repository_config_file_is_valid zöld
- [x] #7 A csak olvasó task repos:check -- --diff a verify-workflow szabályra egyetlen repóban sem ad találatot, vagy a lépés kihagyásának oka rögzítve van
- [x] #8 A README új Common profile verify workflow alfejezete leírja a hívót, a bevezetési és a kivétellistát, a kötelező checket és a Renovate-szabályt
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 A `uv run ruff format -q . && task verify` sikeres
- [x] #2 Egyik kezelt repóba sem történt írás (nem futott `task repos:fix`)
- [x] #3 A diff nem tartalmaz a feladathoz nem tartozó változást, ideiglenes fájlt vagy titkot
- [x] #4 A záró összefoglaló rögzíti a megváltozott viselkedést és a verifikáció eredményét
- [x] #5 A diff csak a templates/verify.yml, a github-manager.toml, a renovate/default.json, a tests/test_templates.py és a README.md fájlt érinti; nincs src/ változás
- [x] #6 Az only lista üres maradt
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-56-kozos-verify-hivo-sablon-es-file-sync-szabaly-ur.

Ellenőrzés a lezáráskor (2026-12-09):
- task verify (workflow-futtatás): exit 0, 834 passed, 1 skipped (sandbox integrációs teszt), lefedettség 99,35%.
- uv run pytest tests/test_templates.py tests/test_config.py::test_repository_config_file_is_valid: 13 passed.
- renovate/default.json: json.load sikeres.
- task repos:check -- --diff (csak olvasó, GitHub App hitelesítéssel lefutott): a verify-workflow szabály egyetlen repóban sem ad találatot; a base commit (889503f) configjával futtatott check találatai soronként azonosak (49 repó, 35 megfelelő, 14 javítandó), tehát a default-branch-ruleset és a private-self-hosted-runners találatai nem változtak.
- task repos:fix nem futott.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
A github-manager megkapta a közös verify hívó alapját, még egyetlen repóra sem hatva:
- templates/verify.yml: a feladatban megadott hívó (--- kezdősor, pull_request trigger, contents: read, egyetlen verify job: tyutyutyu/workflows/.github/workflows/verify.yml@v1).
- github-manager.toml: új verify-workflow file_sync szabály (common profil, only = [], exclude: a három kivétel-repó és tyutyutyu/workflows); default-branch-ruleset reusable_workflow_checks és private-self-hosted-runners trusted_workflows a közös workflow-val, kölcsönösen hivatkozó kommentekkel.
- renovate/default.json: a tyutyutyu/workflows csomagot letiltó packageRules elem.
- tests/test_templates.py: három új teszt (trusted_workflows mellett nincs runner-találat; verify / verify a kötelező check; a sablon szerkezete).
- README: Common profile verify workflow alfejezet.
Verifikáció: task verify zöld (834 passed, 1 skipped, 99,35%); a csak olvasó repos:check a verify-workflow-ra nem ad találatot, és találatai azonosak a base configéval. Kockázat/követés: a Renovate csomagnév-illesztése és a verify jobnév a próbarepókon igazolandó; a próbarepók only listára vétele külön lépés.
<!-- SECTION:FINAL_SUMMARY:END -->
