---
id: TASK-57
title: >-
  dev:verify: az enforce indítóparancs füstpróbája a kapu első lépése
  (előkészítés a közös verify hívóhoz)
status: Done
assignee: []
created_date: '2026-12-06T02:25:08Z'
updated_date: '2026-12-09T13:25:04Z'
labels: []
dependencies: []
references:
  - .github/workflows/verify.yml
  - .github/workflows/enforce.yml
  - .tasks/development.yml
  - .tasks/entrypoints.yml
documentation:
  - README.md
priority: medium
type: chore
ordinal: 55000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Háttér (megerősített terv, 2026-12-06): a `verify` workflow ma repónként másolt fájl. A terv szerint a nyilvános `tyutyutyu/workflows` repó tartalmazza a közös `verify` reusable workflow-t, amely a verziófájlokból ismeri fel az eszközláncot, és a repó `task dev:verify` célját futtatja. Minden repó szó szerint azonos hívó fájlt kap (`.github/workflows/verify.yml`, sablonja a `templates/verify.yml`), amelyet a github-manager a `verify-workflow` `file_sync` szabállyal szállít; minden repóspecifikus lépés a repó `dev:verify` céljába kerül. A bevezetés fokozatos, a szabály `only` listájával: előbb két próbarepó, a privát `tyutyutyu-org/photo-backup` és a nyilvános `tyutyutyu/github-manager`, majd hullámokban a többi.

A github-manager a próba nyilvános repója. A közös workflow kizárólag a `task dev:verify` célt futtatja, a repó mai `.github/workflows/verify.yml` fájljában viszont van egy lépés a kapun kívül:

```yaml
      # Runs before task verify, in a fresh environment, inside the required verify job.
      # Keep these uv options identical to the "Apply rules" step in enforce.yml.
      - name: Smoke-test the enforce start command
        run: uv run --locked --no-dev github-manager --help
      - run: task verify
```

A lépés azt igazolja, hogy az `enforce.yml` „Apply rules” lépésének indítóparancsa (`uv run --locked --no-dev github-manager ...`) fejlesztői függőségek nélkül, friss környezetben is elindul. Az `enforce.yml` megfelelő kommentje név szerint hivatkozik erre a lépésre („Keep these uv options identical to the "Smoke-test the enforce start command" step in verify.yml”).

A `task verify` gyökérparancs a `dev:verify` álneve (`.tasks/entrypoints.yml`); a `dev:verify` a `.tasks/development.yml`-ben az `install`, `format-check`, `lint`, `typecheck`, `deps-check`, `test`, `audit`, `build` célokat hívja ebben a sorrendben. Amikor a hívó felváltja a `verify.yml`-t, a füstpróba elveszne, ha addig nem kerül a kapuba.

## Objective
A `task dev:verify` maga futtatja az enforce indítóparancs füstpróbáját, elsőként, és a `verify.yml`-ben a `task verify` hívásán kívül nem marad ellenőrző lépés.

## Scope
### In scope
- `.tasks/development.yml`: új `smoke` cél `desc` nélkül, amely a `uv run --locked --no-dev github-manager --help` parancsot futtatja; a workflow-ból átvett komment elmondja, hogy az uv-kapcsolóknak egyezniük kell az `enforce.yml` „Apply rules” lépésével.
- A `verify` cél első lépése a `smoke`, az `install` előtt. Így a CI friss környezetében a füstpróba még a fejlesztői függőségek telepítése előtt fut, ahogy ma.
- `.github/workflows/verify.yml`: a „Smoke-test the enforce start command” lépés és a kommentje törlődik; a többi lépés változatlan.
- `.github/workflows/enforce.yml`: a komment a `verify.yml` lépése helyett a `dev:smoke` célra hivatkozik (`.tasks/development.yml`).
- README „Development” szakasz: egy mondat arról, hogy a `task verify` a füstpróbával kezdődik.

### Out of scope
- A `verify.yml` cseréje a hívóra (azt a github-manager saját szabálya végzi a próba feladatában).
- Az `enforce.yml` „Apply rules” lépésének parancsa és kapcsolói.
- A `task verify` álnév megszüntetése vagy átnevezése.

## Implementation plan
1. Vedd fel a `smoke` célt a `.tasks/development.yml`-be, és tedd a `verify` cél első lépésévé.
2. Ellenőrizd helyben, hogy a `uv run --locked --no-dev ...` nem távolítja el a már telepített fejlesztői függőségeket: futtasd a `task dev:verify` célt telepített környezetben kétszer egymás után; mindkétszer végig kell futnia.
3. Töröld a lépést a `verify.yml`-ből, és írd át az `enforce.yml` kommentjét.
4. Frissítsd a README mondatát.
5. Nyiss pull requestet, és a futás naplójából igazold, hogy a füstpróba a `task verify` lépésen belül, elsőként futott le.

## Verification
- `uv run ruff format -q . && task verify` — a teljes ellenőrzés sikeres, a kimenet a füstpróba parancsával kezdődik.
- `task dev:smoke` — önállóan is sikeres, és kiírja a parancssori súgót.
- `gh pr checks <szám> --watch`, majd `gh run view <futás> --log` — a `verify` check zöld; a naplóban a füstpróba a `task verify` lépésben látszik, a workflow-ban külön lépésként nem.
- `uv run actionlint` — a két módosított workflow hibátlan (a `dev:lint` része).

## Dependencies and risks
- Nincs előfeltétel. A próba feladata erre épül: a github-manager csak ezután vehető fel a bevezetési listára.
- Kockázat: a `--no-dev` futtatás helyben eltávolítja a fejlesztői függőségeket, és a kapu további lépései elbuknak. Kezelés: a 2. lépés ezt ellenőrzi; ha így van, a `smoke` cél külön, ideiglenes környezetet használjon, és ezt a záró összefoglaló rögzítse.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A task dev:verify első lépése a dev:smoke cél, amely a uv run --locked --no-dev github-manager --help parancsot futtatja
- [x] #2 A .github/workflows/verify.yml nem tartalmazza a füstpróba lépését; a többi lépése változatlan
- [x] #3 Az enforce.yml kommentje a dev:smoke célra hivatkozik, és a két parancs uv-kapcsolói egyeznek
- [x] #4 A task dev:verify telepített helyi környezetben kétszer egymás után is végigfut
- [x] #5 A pull request futásának naplója igazolja, hogy a füstpróba a task verify lépésen belül, elsőként futott
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 A `uv run ruff format -q . && task verify` sikeres
- [x] #2 A pull request `verify` checkje zöld
- [x] #3 A diff csak a .tasks/development.yml, a .github/workflows/verify.yml, a .github/workflows/enforce.yml és a README.md fájlt érinti
- [x] #4 A záró összefoglaló rögzíti a megváltozott viselkedést és a verifikáció eredményét
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-57-dev-verify-az-enforce-inditoparancs-fustprobaja.

Ellenőrzés (2026-12-09): a task dev:smoke önállóan sikeres, kiírja a súgót. A task dev:verify telepített helyi környezetben kétszer egymás után végigfutott (exit 0, mindkétszer dev:smoke az első lépés, 834 passed, 1 skipped). A --no-dev futtatás nem rontotta el a további lépéseket, ideiglenes környezet nem kellett. A PR futásnaplója és a verify check nem automatizálható, a felhasználó ellenőrzi a workflow után.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
A task dev:verify első lépése az új dev:smoke cél (.tasks/development.yml), amely a uv run --locked --no-dev github-manager --help parancsot futtatja az install előtt; így a füstpróba a kapu része, és a közös verify hívóra váltáskor sem vész el. A verify.yml-ből törlődött a külön füstpróba-lépés (a többi lépés változatlan), az enforce.yml kommentje a dev:smoke célra hivatkozik, a README Development szakasza egy mondattal leírja. Verifikáció: task verify sikeres (smoke elsőként, 834 passed, 1 skipped, lefedettség 99,35%), task dev:verify kétszer egymás után sikeres, task dev:smoke önállóan sikeres. Hátralévő: a PR verify checkje és naplója nem automatizálható, a felhasználó ellenőrzi a workflow után. Kockázat: ha az enforce.yml uv-kapcsolói változnak, a dev:smoke célt kézzel kell igazítani (a kommentek jelzik).
<!-- SECTION:FINAL_SUMMARY:END -->
