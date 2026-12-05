---
id: TASK-50
title: ADR-ek tartalmának átköltöztetése a dokumentumokból az üres natív döntésekbe
status: To Do
assignee: []
created_date: '2026-12-05T23:09:48Z'
labels: []
dependencies: []
ordinal: 49000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
A projektben 10 natív Backlog-döntés van (`decision-1` … `decision-10`), de a szakaszaik üresek: mindegyik csak címet és állapotot tartalmaz. A teljes szöveg 10 Backlog-dokumentumban él a `.backlog/docs/adr/` alatt. A dokumentumok (`doc-1` … `doc-10`) címe megnevezi a döntést, például `ADR decision-3: …`. Kivétel a `doc-9` (`ADR: GitHub App hitelesítés a PAT-ek helyett`), amelynek címében nincs döntésszám; a tárgya alapján a `decision-9`-hez tartozik, ezt a két rekord elolvasásával kell megerősíteni. A dokumentumok szakaszai: `Context`, `Decision`, `Consequences`, `Sources`; `Alternatives` szakaszuk nincs.

Azért így vannak tárolva, mert a rögzítésükkor a Backlog CLI nem tudta megírni egy natív döntés tartalmát. A telepített CLI már tudja (1.57.4-gyel ellenőrizve): a `backlog decision create` és a `backlog decision edit` elfogadja a `--context`, `--decision`, `--alternatives` és `--consequences` kapcsolót. A `backlog decision list` és a `backlog search --type decision` csak a natív döntéseket adja vissza, ezért aki ezeken keresztül olvassa a projekt döntéseit, a valódi tartalmat nem látja. Az új ADR-ek mostantól teljes natív döntésként készülnek; a meglévők átköltöznek, hogy a projekt döntései egy helyen legyenek.

## Objective
A projekt minden ADR-je teljes natív Backlog-döntés, és egyetlen ADR sem marad aktív Backlog-dokumentumként.

## Scope
### In scope
- A 10 natív döntés tartalmának kitöltése a hozzá tartozó dokumentumból.
- A 10 dokumentum archiválása a kitöltés után.
- A dokumentumokra mutató hivatkozások az `AGENTS.md`-ben, a `README.md`-ben, más aktív Backlog-dokumentumokban és a nem `Done` állapotú feladatokban. Több feladat illeszkedik a keresési mintára; minden találatot ellenőrizni kell.

### Out of scope
- A döntések tartalmának vagy kimenetelének megváltoztatása. Ez költöztetés, nem felülvizsgálat.
- A `Done` állapotú feladatok és az archivált rekordok: a szövegük változatlan marad.
- Forráskód, tesztek, CI.

## Implementation plan
1. Futtasd: `backlog decision edit --help`, `backlog decision view --help`, `backlog doc archive --help`. Ellenőrizd, hogy az alább használt kapcsolók megvannak a telepített CLI-ben; ha nincsenek, állj meg és jelezd.
2. Állítsd össze a döntés–dokumentum párokat a `backlog decision list --plain` és a `backlog doc list --plain` kimenetéből, és minden párt erősíts meg mindkét rekord elolvasásával.
3. Minden párnál olvasd be a dokumentumot a `backlog doc view <doc-id> --plain` paranccsal, és képezd le:
   - Kontextus szakasz (`Context` vagy `Context and constraints`) -> `--context`. Ha a dokumentumban van `Date`, és eltér a döntés tárolt dátumától, kerüljön bele a `Decided on <dátum>.` sor. A `Status` szakasz magyarázó szövege kerüljön az elejére, a `Sources` / `Sources and related work` tartalma pedig a végére, egy `Sources:` sor alá.
   - `Decision` -> `--decision`.
   - `Alternatives considered` -> `--alternatives`.
   - `Consequences` -> `--consequences`. Aminek nincs megfelelője (például `Open points`), ide kerül a saját címsora alatt.
   - Ami a dokumentumban nincs meg, az beállítatlan marad. Tartalmat kitalálni tilos.
   - A szöveg jelentése nem változhat. Minden szakasz egy idézőjelezett shell-változóban menjen át valódi sortörésekkel, és a Markdown backtick ne kerüljön kiértékelt shell-forrásba (aposztróf, vagy fájlból olvasott változó).
   - Cím: a döntés jelenlegi címe változatlan marad.
   - Állapot: a döntés meglévő állapota marad, kivéve ha a dokumentum mást rögzít.
4. Töltsd ki a meglévő döntést egy hívással: `backlog decision edit <decision-id> -t "<cím>" --context "$context" --decision "$decision" --alternatives "$alternatives" --consequences "$consequences" --plain`. Új döntés nem készülhet.
5. Olvasd vissza a `backlog decision view <decision-id> --plain` paranccsal, és vesd össze minden szakaszát a forrásdokumentummal.
6. Keresd meg a hivatkozásokat: `git grep -n -E 'docs/adr/|doc-[0-9]+' -- . ':!.backlog/archive'`. Ahol a találat a 10 dokumentum egyikére mutat, az `AGENTS.md`, a `README.md` és az aktív dokumentumok a döntés azonosítóját nevezzék meg; a nem `Done` állapotú feladatokat a `backlog task edit` paranccsal frissítsd.
7. Minden költöztetett dokumentumot archiválj a `backlog doc archive <doc-id>` paranccsal, de csak a döntés ellenőrzése után.

## Verification
- `backlog decision list --plain`: 10 döntést listáz, a címekben nincs dokumentumra mutató utalás.
- `backlog decision view <decision-id> --plain` mindegyikre: a Context és a Decision nem üres, és minden szakasz egyezik a forrásdokumentummal.
- `backlog doc list --plain`: a `.backlog/docs/adr/` alatti dokumentumok egyikét sem mutatja.
- `git grep -n -E 'docs/adr/|doc-[0-9]+' -- AGENTS.md README.md`: nincs olyan találat, amely költöztetett dokumentumra mutat.
- `task verify`: sikeres.

## Dependencies and risks
- Más feladattól nem függ.
- A döntés `Date` mezőjét a CLI a létrehozáskor állítja be, és nem módosítható; az eredeti dátum csak a Context szövegében marad meg.
- A `--superseded-by` nem változtatja meg az állapotot; az állapotot ugyanabban a hívásban kell beállítani.
- A hiányos szakaszú döntés részeredmény: ugyanazon az azonosítón kell kiegészíteni a `backlog decision edit` paranccsal, második döntés nem készülhet.
- A `backlog doc archive` után a dokumentum olvasható marad (`backlog doc view <doc-id>`), de csak olvasható; archiválni csak a döntés ellenőrzése után szabad.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A 10 natív döntés mindegyikének Context és Decision szakasza ki van töltve, és minden szakasza jelentésváltozás nélkül adja vissza a hozzá tartozó dokumentum tartalmát.
- [ ] #2 Új döntés nem jött létre: a döntések száma és azonosítói változatlanok.
- [ ] #3 A döntések címe nem utal dokumentumra, és az állapotuk megegyezik a forrásdokumentuméval.
- [ ] #4 A backlog doc list --plain a költöztetett dokumentumok egyikét sem mutatja; mindegyik archiválva van, nem törölve.
- [ ] #5 Az AGENTS.md, a README.md, az aktív Backlog-dokumentumok és a nem Done állapotú feladatok a döntések azonosítóját nevezik meg a költöztetett dokumentumok helyett.
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Minden Backlog-módosítás a backlog CLI-vel történt; a Backlog könyvtárában egyetlen fájl sem lett kézzel szerkesztve.
- [ ] #2 A lezáró jegyzet felsorolja minden költöztetett dokumentum azonosítóját a hozzá tartozó döntés azonosítójával.
<!-- DOD:END -->
