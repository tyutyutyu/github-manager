---
id: TASK-53
title: >-
  Szabályok: only kulcs – a szabály csak a felsorolt repókra vonatkozik
  (fokozatos bevezetéshez)
status: Done
assignee: []
created_date: '2026-12-06T01:45:07Z'
updated_date: '2026-12-06T02:21:26Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/base.py
  - src/github_manager/engine.py
  - tests/test_engine.py
  - tests/test_config.py
documentation:
  - README.md
priority: medium
type: feature
ordinal: 51000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Háttér (megerősített terv, 2026-12-06): a `verify` workflow ma repónként másolt fájl (32 példány a személyes repókban), amelyek eltérnek egymástól, és nem módosíthatók központilag. A terv szerint egy közös, nyilvános `tyutyutyu/workflows` repó tartalmazza a `verify` reusable workflow-t, amely a verziófájlokból ismeri fel az eszközláncot, és a repó `task dev:verify` célját futtatja. Minden repó szó szerint azonos hívó fájlt kap (`.github/workflows/verify.yml`), amelyet a github-manager szállít `file_sync` szabállyal; minden repóspecifikus lépés a repó `dev:verify` céljába kerül. A bevezetés fokozatos: előbb két próbarepó, majd hullámokban a többi. Három repó a mátrixos workflow-ja miatt kivétel marad, és megtartja a saját workflow-ját.

A fokozatos bevezetéshez olyan szabály kell, amely csak a felsorolt repókra hat. Ma ez nem fejezhető ki:

- Minden szabály közös kulcsai az `id`, az `exclude` és a `profiles` (README, „Rule types”, „Every rule also takes these keys” táblázat).
- A `Rule.applies_to` (`src/github_manager/rules/base.py`) csak az `exclude` mintáit nézi: a szabály minden repóra vonatkozik, amelyre egyik minta sem illik. A mintákat az `fnmatchcase` a repó nevére és az `OWNER/NAME` alakra is illeszti.
- A `Rule.from_options` olvassa be a közös kulcsokat, és `**common` néven adja át a szabálytípus `_build` metódusának.
- A motor a `_rule_applies` függvénnyel dönt (`src/github_manager/engine.py`): a repó profilja szerepel a szabály `profiles` listájában, és a `rule.applies_to` igaz. Ugyanezt használja az auto-merge döntése (`_verify_required`).

## Objective
Minden szabály elfogad egy opcionális `only` kulcsot. Ha meg van adva, a szabály csak azokra a repókra vonatkozik, amelyekre legalább egy mintája illik.

## Scope
### In scope
- Új közös kulcs: `only`, nem üres szövegek listája. A minták ugyanolyan shell globok, mint az `exclude` mintái, és ugyanúgy a repó nevére és az `OWNER/NAME` alakra illeszkednek (kis- és nagybetű számít).
- Jelentés:
  - A kulcs hiányzik: a szabály a mai módon minden repóra vonatkozik (az `exclude` és a `profiles` szűr).
  - A kulcs meg van adva: a szabály csak arra a repóra vonatkozik, amelyre legalább egy `only` minta illik. Az `exclude` ezután is érvényes: az a repó, amelyre egy `only` és egy `exclude` minta is illik, kimarad.
  - `only = []` érvényes, és azt jelenti, hogy a szabály egyetlen repóra sem vonatkozik (definiált, de még be nem vezetett szabály).
- Érvényesítés: nem lista, illetve üres szöveget vagy nem szöveget tartalmazó lista konfigurációs hiba, a szabály azonosítójával (`rule <id>: ...`), ahogy a többi közös kulcsnál.
- README: új sor a közös kulcsok táblázatában; a `github-manager.toml` fejkommentje (1–4. sor) megemlíti az `only` kulcsot az `exclude` mellett.

### Out of scope
- A felső szintű (globális) `exclude` és a `--repo` kapcsoló viselkedése.
- Bármelyik meglévő szabály módosítása a `github-manager.toml`-ban: ez a feladat egyetlen szabályra sem tesz `only` kulcsot.
- A közös verify hívó sablonja és szabálya (külön feladat, amely erre épül).

## Implementation plan
1. `src/github_manager/rules/base.py`, `Rule` osztály: vegyél fel egy `only: list[str] | None = None` mezőt az `exclude` mellé. A `None` jelenti a hiányzó kulcsot.
2. `Rule.from_options`: olvasd be az `only` kulcsot. Az `Options.text_list` alapértéke lista kell legyen, ezért a hiányzó kulcsot az `Options.has("only")` hívással különböztesd meg az üres listától; a beolvasott értéket add át a `_build`-nek a többi közös kulcs között. A szabálytípusok `_build` metódusai `**common`-t adnak tovább, ezért azokat nem kell módosítani.
3. `Rule.applies_to`: ha az `only` nem `None`, és egyik mintája sem illik a repó nevére vagy teljes nevére, adj vissza hamisat; különben a mai `exclude`-logika dönt.
4. Tesztek:
   - `tests/test_engine.py`, a `test_rule_exclude_matches_full_name` mellé: `only` névre és `OWNER/NAME` alakra; `only` és `exclude` együtt; `only = []`; hiányzó `only`.
   - `tests/test_engine.py`: egy `process_repo` teszt két repóval, ahol a szabály csak az `only` listán lévő repóban ad találatot (minta: `test_rules_run_only_on_repositories_of_their_profile`).
   - `tests/test_config.py`: az érvénytelen `only` értékek `ConfigError`-t adnak a szabály azonosítójával (minta: `test_invalid_rule_profiles_are_config_errors`).
5. README: a „Every rule also takes these keys” táblázatba új sor az `only` kulcsról (típus, alapérték: nincs, jelentés a három esettel). `github-manager.toml`: a fejkomment mondata az `exclude` mintákról említse az `only` kulcsot is.

## Verification
- `uv run ruff format -q . && task verify` — a teljes ellenőrzés (formázás, lint, típusellenőrzés, tesztek lefedettséggel) sikeres.
- `uv run pytest tests/test_engine.py tests/test_config.py -q` — az új és a meglévő tesztek zöldek.

## Dependencies and risks
- Nincs előfeltétel. A közös verify hívó szabálya erre a kulcsra épül.
- Kockázat: az `only = []` csendben kikapcsol egy szabályt. Kezelés: a README sora kimondja ezt a jelentést.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Hiányzó only kulcs mellett minden szabály viselkedése változatlan: a meglévő tesztek módosítás nélkül zöldek
- [x] #2 Megadott only mellett a szabály csak arra a repóra vonatkozik, amelynek a nevére vagy az OWNER/NAME alakjára legalább egy minta illik
- [x] #3 Az a repó, amelyre egy only és egy exclude minta is illik, kimarad a szabályból
- [x] #4 Az only = [] érvényes beállítás, és a szabály egyetlen repóra sem vonatkozik
- [x] #5 Az érvénytelen only érték (nem lista, üres szöveg, nem szöveg elem) konfigurációs hiba, amely megnevezi a szabály azonosítóját
- [x] #6 A README közös kulcsokat felsoroló táblázata és a github-manager.toml fejkommentje leírja az only kulcsot
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 A `uv run ruff format -q . && task verify` sikeres
- [x] #2 Egyik kezelt repóba sem történt írás (nem futott `task repos:fix`)
- [x] #3 A diff nem tartalmaz a feladathoz nem tartozó változást, ideiglenes fájlt vagy titkot
- [x] #4 A záró összefoglaló rögzíti a megváltozott viselkedést és a verifikáció eredményét
- [x] #5 A github-manager.toml egyetlen szabálya sem kapott only kulcsot
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-53-szabalyok-only-kulcs-a-szabaly-csak-a-felsorolt.

Finalization: workflow-owned `uv run ruff format -q . && task verify` exited 0 (793 passed, 1 skipped, coverage 99.37%, base.py 100%). Targeted run `uv run pytest tests/test_engine.py tests/test_config.py`: 148 passed. Existing tests unchanged (test diff is additions only). github-manager.toml: only header comment lines 3-4 changed, no rule has an `only` key. No managed repository was written.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Every rule now accepts an optional `only` key (list of non-empty shell globs, matched case-sensitively against the repo name and OWNER/NAME like `exclude`). Absent: behaviour unchanged. Set: the rule applies only to repositories matching at least one pattern, and `exclude` still skips. `only = []` applies the rule to no repository. Invalid values (non-list, empty string, non-string item) are config errors prefixed with `rule <id>:`. Implemented in `Rule` (`only` field, `from_options` using `Options.has`, `applies_to`); the engine's `_rule_applies` and the auto-merge check pick it up unchanged. Purpose: gradual rollout of the shared verify caller rule. Docs: README common-keys table row and github-manager.toml header comment. Tests: parametrized `applies_to` cases, a two-repo `process_repo` test, and config error tests. Verification: `task verify` passed (793 passed, 1 skipped, 99.37% coverage); targeted engine/config tests 148 passed. Risk: `only = []` silently disables a rule, documented in the README. No rule in github-manager.toml uses `only` yet; the verify caller rule is a separate task.
<!-- SECTION:FINAL_SUMMARY:END -->
