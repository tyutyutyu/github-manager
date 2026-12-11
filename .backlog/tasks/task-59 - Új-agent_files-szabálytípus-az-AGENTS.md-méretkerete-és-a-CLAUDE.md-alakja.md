---
id: TASK-59
title: 'Új agent_files szabálytípus: az AGENTS.md méretkerete és a CLAUDE.md alakja'
status: Done
assignee: []
created_date: '2026-12-07T00:26:49Z'
updated_date: '2026-12-11T01:14:40Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/files.py
  - src/github_manager/rules/base.py
  - src/github_manager/rules/__init__.py
  - tests/test_rules_files.py
  - tests/test_engine.py
  - README.md
type: feature
ordinal: 57000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context

A kezelt repók `AGENTS.md` fájljai nem egységesek és egy részük túl nagy: a legnagyobb (tyutyutyu-org/easy-github) 439 589 bájt, miközben a Codex a projektdokumentumokból összesen 32 KiB-ot tölt be, a Claude Code pedig a teljes fájlt minden munkamenet elején. Több repóban hiányzik az `AGENTS.md` mellől a `CLAUDE.md`, amely nélkül a régebbi Claude Code nem olvassa az `AGENTS.md`-t.

A megerősített egységes szerződés (a tyutyutyu-org/agent-skills repó `tyu-agents-md` skillje a forrása):

- a gyökér `AGENTS.md` kemény mérethatára 16 384 bájt (a sorszám félrevezet: az easy-github fájlja 240 sor);
- minden `AGENTS.md` mellett van `CLAUDE.md`, amelynek tartalma pontosan `@AGENTS.md`;
- `AGENTS.md` nélküli repó megfelel: nem kell fájlt generálni.

Döntés: a repók közti egységességet a github-manager jelzi központilag, repónkénti kapu helyett. A túlméretet csak jelezni lehet (a tartalmat ember zsugorítja), a hiányzó `CLAUDE.md` viszont pull requesttel pótolható.

A jelenlegi kód:

- `src/github_manager/rules/files.py`: `RequiredLines`, `FileSync`, `RequiredFiles`. A `RequiredFiles.apply` csak `FindingKind.MANUAL` megállapítást ad, a `FileSync.apply` a `workspace.write` hívással ír, és alapértelmezett (`PULL_REQUEST`) megállapítást ad.
- `src/github_manager/rules/base.py`: `Workspace` protokoll (`read`, `write`), `Finding`, `FindingKind`, `Options` (`text`, `text_list`, `flag`, `table`; egész szám olvasására nincs metódus), `Rule`.
- `src/github_manager/rules/__init__.py`: `__all__` és a `RULE_TYPES` regiszter.
- Tesztminták: `tests/test_rules_files.py` (`make_workspace` fixture, például `test_required_files_missing_file_is_manual_and_nothing_is_written`), `tests/test_engine.py` (`fake_github` fixture, például `test_required_files_missing_is_manual_and_never_written`).
- `README.md`: a „Rule types” táblázat és típusonként egy alfejezet (**Checks**, **Options**, **Fix**, **Reported as manual**), például a `required_files` alfejezete.
- Az `AGENTS.md` „Adding a rule type” szakasza írja le a lépéseket; a 7. lépés szerint a `github-manager.toml` csak a tulajdonos kérésére bővül (ez külön task).

## Objective

A github-manager új `agent_files` szabálytípusa jelzi a mérethatárnál nagyobb gyökér `AGENTS.md` fájlt és a nem `@AGENTS.md` tartalmú `CLAUDE.md`-t, a hiányzó `CLAUDE.md`-t pedig a megfelelőségi pull requestben pótolja.

## Scope

### In scope

- `AgentFiles` szabályosztály a `src/github_manager/rules/files.py` fájlban, regisztrálva a `rules/__init__.py` fájlban.
- Egész szám típusú `max_bytes` opció olvasása és ellenőrzése.
- Tesztek a `tests/test_rules_files.py` és a `tests/test_engine.py` fájlban.
- A README „Rule types” táblázatának új sora és egy `### agent_files` alfejezet.

### Out of scope

- A szabály felvétele a `github-manager.toml` fájlba (a következő task).
- Beágyazott (nem gyökér) `AGENTS.md` és `CLAUDE.md` fájlok ellenőrzése.
- Az `AGENTS.md` tartalmának, szakaszainak vagy hivatkozásainak ellenőrzése.
- Létező, eltérő tartalmú `CLAUDE.md` felülírása.
- A repó saját `AGENTS.md` fájljának bővítése: a szabálytípusokat ma is modulonként sorolja fel, új sor nem kell bele.

## Implementation plan

1. Kövesd a repó `AGENTS.md` fájljának „Adding a rule type” szakaszát (1–6. lépés).
2. Vegyél fel `@dataclass(frozen=True, kw_only=True)` `AgentFiles(Rule)` osztályt a `rules/files.py` fájlba: `type_name = "agent_files"`, mező: `max_bytes: int`.
3. `_build`: a `max_bytes` kötelező egész szám, legalább 1. A hiányzó kulcs, a nem egész érték, a `true` / `false` (a `bool` az `int` alosztálya, ezt külön ki kell zárni) és az 1-nél kisebb érték `ValueError`. Ehhez vagy vegyél fel egész számot olvasó metódust az `Options` osztályba a `flag` mintájára (teszttel a `tests/test_rules_base.py` fájlban), vagy ellenőrizd az értéket a `_build`-ben; a választás a tiéd, a hibaüzenet nevezze meg a kulcsot.
4. `apply(workspace)`:
   - `workspace.read("AGENTS.md")` értéke `None`: nincs megállapítás, nincs írás.
   - A méret `len(content.encode("utf-8"))`. Ha nagyobb, mint `max_bytes`: egy `FindingKind.MANUAL` megállapítás, amely tartalmazza a tényleges méretet és a határt, például `AGENTS.md: 439589 bytes, over the 16384 byte limit`. Pontosan `max_bytes` méretnél nincs megállapítás.
   - `workspace.read("CLAUDE.md")` értéke `None`: `workspace.write("CLAUDE.md", "@AGENTS.md\n")` és egy alapértelmezett (`PULL_REQUEST`) megállapítás: `CLAUDE.md: missing`.
   - Ha a `CLAUDE.md` létezik, és a tartalma szélső whitespace nélkül nem pontosan `@AGENTS.md`: egy `FindingKind.MANUAL` megállapítás (`CLAUDE.md: content is not exactly @AGENTS.md`), írás nélkül.
   - A méret és a `CLAUDE.md` megállapítása független: egy repó mindkettőt megkaphatja.
5. Exportáld az osztályt a `rules/__init__.py` `__all__` listájában, és vedd fel a `RULE_TYPES` regiszterbe.
6. Tesztek a `tests/test_rules_files.py` fájlban a `make_workspace` fixture-rel minden fenti ágra, a határértékekre (`max_bytes` és `max_bytes + 1`, többbájtos UTF-8 karakterrel is) és a `_build` hibáira; a `tests/test_engine.py` fájlban a `fake_github` fixture-rel: a hiányzó `CLAUDE.md` bekerül a pull requestbe, a túlméret kézi megállapítás és semmit nem ír.
7. README: új sor a „Rule types” táblázatban (`agent_files`, cél, „pull request / report only”), és `### agent_files` alfejezet a `required_files` alfejezet formátumában.

## Verification

- `uv run ruff format -q . && task verify` — a repó ellenőrző parancsa (formátum, lint, típus, függőségek, tesztek, audit, build); elvárt: 0 kilépési kód.
- `uv run pytest tests/test_rules_files.py tests/test_engine.py -k agent_files` — az új tesztek; elvárt: mind sikeres.
- `git diff --stat -- github-manager.toml` — elvárt: üres kimenet.

## Dependencies and risks

- Nincs előfeltétel ebben a Backlogban. A szabály bekapcsolása a következő task.
- A mérethatár forrása a tyutyutyu-org/agent-skills repó `tyu-agents-md` skillje; a szabály a határt opcióként kapja, nem égeti be.
- A fejlesztés közben a kezelt repókba írni tilos; csak olvasó `gh` lekérdezés megengedett.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 `AGENTS.md` nélküli repóban az `agent_files` szabály nem ad megállapítást és nem ír fájlt.
- [x] #2 Pontosan `max_bytes` bájtos `AGENTS.md` esetén nincs méretmegállapítás; `max_bytes + 1` bájtnál egy `manual` megállapítás keletkezik, amely tartalmazza a tényleges méretet és a határt, és semmi nem íródik.
- [x] #3 A méret UTF-8 bájtban számolódik: egy többbájtos karaktereket tartalmazó fájl a bájtmérete, nem a karakterszáma szerint minősül.
- [x] #4 `AGENTS.md` mellett hiányzó `CLAUDE.md` esetén a szabály `@AGENTS.md` tartalmú, újsorral záruló `CLAUDE.md`-t ír, és egy pull requesttel javítható megállapítást ad.
- [x] #5 Létező `CLAUDE.md` esetén, ha a tartalma szélső whitespace nélkül nem pontosan `@AGENTS.md`, egy `manual` megállapítás keletkezik és a fájl nem íródik felül; `@AGENTS.md` záró újsorral vagy anélkül nem ad megállapítást.
- [x] #6 A hiányzó, nem egész, logikai vagy 1-nél kisebb `max_bytes` konfigurációs hibát okoz, amelynek üzenete megnevezi a kulcsot.
- [x] #7 Az `agent_files` szerepel a `RULE_TYPES` regiszterben, és a README „Rule types” táblázatában és saját alfejezetében dokumentálva van.
- [x] #8 A `github-manager.toml` nem változott, és az `uv run ruff format -q . && task verify` 0 kilépési kóddal fut.
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 Minden elfogadási feltétel teljesül.
- [x] #2 A szükséges tesztek elkészültek vagy frissültek, és az `uv run ruff format -q . && task verify` 0 kilépési kóddal fut.
- [x] #3 A végső diff nem tartalmaz ide nem tartozó módosítást, ideiglenes fájlt vagy titkot.
- [x] #4 A lezáró összefoglaló rögzíti a megváltozott viselkedést és az ellenőrző parancsok eredményét.
- [x] #5 Dokumentációként a `README.md` frissült; a repó `AGENTS.md` fájlja nem változott.
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-59-uj-agent-files-szabalytipus-az-agents-md-meretke.

Validation: Options.integer added to rules/base.py (rejects bool explicitly) instead of an inline check in _build. The repo AGENTS.md no longer has an 'Adding a rule type' section (removed in #165); its 'Conventions' rule-type checklist was followed instead. Workflow verification (task verify) exited 0: 868 passed, 1 skipped (sandbox test, GITHUB_MANAGER_SANDBOX_REPO unset), total coverage 99.36%, rules/files.py and rules/base.py 100%. Targeted run 'pytest -k "agent_files or integer"' on test_rules_files/test_engine/test_rules_base: 34 passed. git diff --stat 2d847d5 -- github-manager.toml AGENTS.md CLAUDE.md is empty.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added the agent_files rule type (AgentFiles in src/github_manager/rules/files.py, registered in rules/__init__.py __all__ and RULE_TYPES). It ignores repositories without a root AGENTS.md; reports an AGENTS.md larger than max_bytes (UTF-8 bytes) as a manual finding naming size and limit; writes a missing CLAUDE.md as '@AGENTS.md\n' with a pull-request finding; reports an existing CLAUDE.md whose stripped content is not exactly '@AGENTS.md' as manual without overwriting. The size and CLAUDE.md findings are independent. max_bytes is read with a new Options.integer helper (rejects bool and non-int, names the key) and must be at least 1. Tests: MemoryWorkspace cases in tests/test_rules_files.py (boundaries incl. multibyte UTF-8, option errors), FakeGitHub cases in tests/test_engine.py (missing CLAUDE.md goes into the PR; oversize is manual and never written), Options.integer tests in tests/test_rules_base.py. README: Rule types table row and '### agent_files' subsection. Verification: task verify exited 0 (868 passed, 1 skipped, coverage 99.36%); github-manager.toml and AGENTS.md unchanged. Follow-up: TASK-60 enables the rule in github-manager.toml.
<!-- SECTION:FINAL_SUMMARY:END -->
