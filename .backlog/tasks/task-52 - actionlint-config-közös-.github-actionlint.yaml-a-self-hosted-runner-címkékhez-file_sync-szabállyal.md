---
id: TASK-52
title: >-
  actionlint-config: közös .github/actionlint.yaml a self-hosted runner
  címkékhez file_sync szabállyal
status: Done
assignee: []
created_date: '2026-12-05T23:36:46Z'
updated_date: '2026-12-06T01:19:32Z'
labels: []
dependencies: []
references:
  - tests/test_config.py
documentation:
  - README.md
modified_files:
  - templates/actionlint.yaml
  - github-manager.toml
type: chore
ordinal: 50000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
A `private-self-hosted-runners` szabály (`self_hosted_runners`, `github-manager.toml`) a `workflow_runs_on` beállítással előírja, hogy a `.github/workflows/deploy.yml` jobjai `[self-hosted, zhukov]`-on fussanak, és a fix erre írja át őket. Az actionlint csak a GitHub-hosted címkéket és a `self-hosted`-et ismeri, ezért `.github/actionlint.yaml` nélkül hibát ad: `label "zhukov" is unknown`. Ha egy repó verify-ja actionlintet futtat, és nincs benne config, akkor a compliance PR verify-ja piros lesz, és elmarad az auto-merge.

Helyzet 2026-12-05-én (csak olvasó `gh` lekérdezéssel, tyutyutyu-org):
- zhukov-os `deploy.yml` 8 repóban van. Ebből 6-ban van `.github/actionlint.yaml` (proxy-manager, ph_toolbox, task-center, tyutyutyu-dashboard, relevant-tools-web, github-runner-stats), mind ugyanazzal a tartalommal: `self-hosted-runner.labels: [zhukov]`. A task-center és a github-runner-stats fájljában ezen felül komment is van. 2 repóból hiányzik (github-copilot-price-monitor, relevant-tools-core).
- `.github/actionlint.yml` változat egyik repóban sincs.
- Az actionlint a `.tasks/development.yml`-ből 5 repóban fut (agent-skills, photo-backup, task-center, relevant-tools-web, github-runner-stats), a `verify-workflow` skill pedig bármelyik repóban futtatja.

A configot eddig kézzel másolták. Ezentúl a github-manager szállítja a meglévő `file_sync` szabálytípussal (README „`file_sync`” szakasz: a `path` fájlnak meg kell egyeznie a `source` sablonnal, a fix felülírja). Új kód és új szabálytípus nem kell.

## Objective
Minden `common` profilú repó `.github/actionlint.yaml`-je megegyezik a github-manager `templates/actionlint.yaml` sablonjával, így az actionlint elfogadja a `zhukov` runner címkét.

## Scope
### In scope
- Új sablon: `templates/actionlint.yaml`, pontosan ezzel a tartalommal:
  ```yaml
  # Managed by github-manager (rule actionlint-config); changes here are overwritten.
  # Custom labels of the org-level self-hosted runners, so actionlint accepts them.
  # Keep in sync with workflow_runs_on of the self_hosted_runners rule.
  self-hosted-runner:
    labels:
      - zhukov
  ```
- `github-manager.toml`: új `[[rules]]` blokk közvetlenül a `private-self-hosted-runners` után: `id = "actionlint-config"`, `type = "file_sync"`, `path = ".github/actionlint.yaml"`, `source = "templates/actionlint.yaml"`, `profiles = ["common"]`, `exclude = []`. A blokk kommentje elmondja, mire való a fájl, és hogy a címkéknek egyezniük kell a `private-self-hosted-runners` `workflow_runs_on` értékeiben szereplő, `self-hosted`-tól eltérő címkékkel.
- `github-manager.toml`: a `private-self-hosted-runners` `workflow_runs_on` kommentjébe egy mondat arról, hogy egy új egyedi címkét a `templates/actionlint.yaml`-be is fel kell venni.

### Out of scope
- A címkék automatikus levezetése a `workflow_runs_on`-ból, illetve a sablon és a `workflow_runs_on` összhangját ellenőrző teszt. A projekt szabálya szerint egyetlen teszt sem ellenőrizheti a valódi `github-manager.toml` tartalmát, ezért az összhangot csak a kereszthivatkozó komment őrzi.
- A workspace- és backlog-profil: nincs deploy-juk, és nem futtatnak actionlintet.
- A skillek frissítése (`zhukov-deployment`, `verify-workflow`, `python-uv-project-setup`) és az actionlint futtatásának előírása a repókban.
- Kódváltozás a `src/`-ben, illetve README-változás: a `file_sync` már dokumentált, és a README nem sorolja fel a `github-manager.toml` szabályait.
- Írás a kezelt repókba. Fejlesztés közben csak olvasó lekérdezés megengedett, a `task repos:fix` nem.
- A duplikált TASK-49 azonosító javítása.

## Implementation plan
1. Hozd létre a `templates/actionlint.yaml`-t a fenti tartalommal, a meglévő `templates/backlog/` és `templates/workspace/` mellé, a `templates/` gyökerébe.
2. A `github-manager.toml`-ban a `private-self-hosted-runners` blokk (`type = "self_hosted_runners"`) után vedd fel az `actionlint-config` `file_sync` szabályt a fenti kulcsokkal. A kommentstílus kövesse a többi szabályét: angol, rövid, a „miért”-et mondja el.
3. Egészítsd ki a `private-self-hosted-runners` `workflow_runs_on` sora fölötti kommentet a `templates/actionlint.yaml`-re mutató hivatkozással.
4. Futtasd a verifikációt. A `tests/test_config.py::test_repository_config_file_is_valid` betölti a valódi configot; ezen kívül más teszt nem kell.
5. Futtass csak olvasó ellenőrzést: `task repos:check -- --diff`. A kimenetben az `actionlint-config` szabály a 6 meglévő confignál csak a kommentsorok hozzáadását mutatja, a többi `common` repóban pedig új fájlként a teljes sablont. A `fix`-et ne futtasd.

## Dependencies and risks
- A `file_sync` felülírja egy repó saját actionlint-beállításait (pl. `paths:` ignore). Ma ilyen repó nincs; ha lesz, a szabály `exclude` listájára kerül.
- Egy második egyedi runner címkét két helyen kell felvenni (a `workflow_runs_on`-ban és a sablonban). Ezt a kereszthivatkozó komment jelzi.
- A `task repos:check` a GitHub App hitelesítését használja (README „Tokens”). Ha lokálisan nem érhető el, a 5. lépést jelöld kihagyottnak, az okkal együtt; ne kerüld meg.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A templates/actionlint.yaml létezik, és tartalma pontosan a leírásban megadott hat sor (három kommentsor, majd self-hosted-runner.labels: [zhukov])
- [x] #2 A github-manager.toml actionlint-config szabálya type = "file_sync", path = ".github/actionlint.yaml", source = "templates/actionlint.yaml", profiles = ["common"], exclude = [], és a private-self-hosted-runners után áll
- [x] #3 A két szabály kommentje kölcsönösen hivatkozik egymásra: az actionlint-config a workflow_runs_on címkéire, a private-self-hosted-runners a templates/actionlint.yaml-re
- [x] #4 A valódi github-manager.toml betöltődik: a tests/test_config.py::test_repository_config_file_is_valid zöld
- [x] #5 A csak olvasó task repos:check -- --diff az actionlint-config szabályra a meglévő configoknál csak komment-diffet, a hiányzó common repókban új fájlt mutat, a workspace- és backlog-repókban pedig nem jelez
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 uv run ruff format -q . && task verify sikeres
- [x] #2 A diff csak a templates/actionlint.yaml-t és a github-manager.toml-t érinti; nincs src/, teszt- vagy README-változás
- [x] #3 Egyik kezelt repóba sem történt írás (nem futott task repos:fix)
- [x] #4 A végső összefoglaló rögzíti a verify és a repos:check --diff eredményét, vagy a check kihagyásának okát
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-52-actionlint-config-kozos-github-actionlint-yaml-a.

Validáció a lezáráskor (2026-12-06): uv run ruff format -q . && task verify zöld (779 passed, 1 skipped, 99.36% lefedettség); tests/test_config.py::test_repository_config_file_is_valid külön is zöld. Csak olvasó task repos:check -- --diff lefutott (47 repó: 3 megfelelő, 44 javítandó; a nem nulla kilépési kód a javítandó repók jelzése). actionlint-config: a 6 meglévő configban (github-runner-stats, ph_toolbox, proxy-manager, relevant-tools-web, task-center, tyutyutyu-dashboard) csak kommentsorok változnak, a címkesorok változatlanok; 38 common repóban új fájl; workspace- és backlog-repóra nem jelez. task repos:fix nem futott.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Új sablon: templates/actionlint.yaml (self-hosted-runner.labels: [zhukov], kezelt-fájl kommentekkel). A github-manager.toml-ba a private-self-hosted-runners után új actionlint-config file_sync szabály került (path .github/actionlint.yaml, profiles [common], exclude []), a két szabály kommentje kölcsönösen hivatkozik egymásra. Cél: az actionlint elfogadja a zhukov címkét, így a compliance PR verify-ja nem lesz piros. Verifikáció: task verify zöld; a csak olvasó repos:check --diff a 6 meglévő confignál csak komment-diffet, 38 common repóban új fájlt mutat, workspace/backlog repóra nem jelez. Kockázat: a file_sync felülírja a repók saját actionlint-beállításait (ma nincs ilyen); új egyedi címkét két helyen kell felvenni. A fix futtatása (task repos:fix) a merge után a tulajdonosra vár.
<!-- SECTION:FINAL_SUMMARY:END -->
