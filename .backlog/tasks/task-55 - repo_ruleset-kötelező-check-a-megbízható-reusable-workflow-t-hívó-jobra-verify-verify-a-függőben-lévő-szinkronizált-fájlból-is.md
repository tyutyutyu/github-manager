---
id: TASK-55
title: >-
  repo_ruleset: kötelező check a megbízható reusable workflow-t hívó jobra
  (verify / verify), a függőben lévő szinkronizált fájlból is
status: Done
assignee: []
created_date: '2026-12-06T01:45:12Z'
updated_date: '2026-12-06T22:00:02Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/ruleset.py
  - src/github_manager/rules/workflows.py
  - src/github_manager/engine.py
  - tests/test_rules_ruleset.py
  - tests/test_engine.py
documentation:
  - README.md
priority: high
type: feature
ordinal: 53000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Háttér (megerősített terv, 2026-12-06): a `verify` workflow ma repónként másolt fájl (32 példány a személyes repókban), amelyek eltérnek egymástól, és nem módosíthatók központilag. A terv szerint egy közös, nyilvános `tyutyutyu/workflows` repó tartalmazza a `verify` reusable workflow-t, amely a verziófájlokból ismeri fel az eszközláncot, és a repó `task dev:verify` célját futtatja. Minden repó szó szerint azonos hívó fájlt kap (`.github/workflows/verify.yml`), amelyet a github-manager szállít `file_sync` szabállyal; minden repóspecifikus lépés a repó `dev:verify` céljába kerül. A bevezetés fokozatos: előbb két próbarepó, majd hullámokban a többi. Három repó a mátrixos workflow-ja miatt kivétel marad, és megtartja a saját workflow-ját.

A hívó fájl jobja reusable workflow-t hív, ezért a GitHubon a check neve nem `verify`, hanem `<hívó job> / <hívott job>`, azaz `verify / verify`:

```yaml
on:
  pull_request:
jobs:
  verify:
    uses: tyutyutyu/workflows/.github/workflows/verify.yml@v1
```

Mai viselkedés:

- A `repo_ruleset` szabály (`RepoRuleset`, `src/github_manager/rules/ruleset.py`) a `required_workflow_check = "verify"` beállítással csak akkor teszi kötelezővé a checket, ha az alapértelmezett ág egy workflow-ja biztosan futtatja pull requesten. A döntést a `_workflow_check_problem`, a `_file_problem` és a `_check_job_problem` hozza (`src/github_manager/rules/workflows.py`).
- A `_check_job_problem` a reusable workflow-t hívó jobot elutasítja: `job verify calls a reusable workflow (its check is 'verify / <job>')`. Ilyenkor a check nem kötelező, a szabály kézi találatot ad (`required check verify is not added: ...`), és a compliance pull request nem kap auto-merge-et.
- Csak az alapértelmezett ág commitja számít (`workspace.original_paths`, `workspace.original`); a futás korábbi szabályai által írt fájlok nem. Ezt a `tests/test_rules_ruleset.py::test_verify_check_ignores_files_written_by_earlier_rules` rögzíti.
- A motor a szabályokat a config sorrendjében alkalmazza (`_evaluate`, `src/github_manager/engine.py`); a valódi configban a `repo_ruleset` szabály a `file_sync` szabályok előtt áll.
- Az auto-merge feltétele a `_verify_required` (`engine.py`): `rule.required_workflow_check == VERIFY_CHECK` és `rule.requires_workflow_check(workspace)`.

Az átállás pillanata külön kezelést kíván. Amikor a compliance pull request egy repó saját `verify` workflow-ját a hívóra cseréli, azon a pull requesten már csak a `verify / verify` check jelenik meg. Ha a ruleset közben a régi `verify` checket követeli, a pull request soha nem olvasztható be.

## Objective
Ahol a repó workflow-ja a beállításban megnevezett reusable workflow-t hívja a `verify` nevű jobból, ott a kezelt ruleset a `verify / <hívott job>` checket követeli meg, akkor is, ha a hívó fájl még csak a futás függőben lévő írásai között szerepel.

## Scope
### In scope
- Új opcionális `repo_ruleset` beállítás: `reusable_workflow_checks`, tábla, alapértéke `{}`. Kulcs: a reusable workflow hivatkozása ref nélkül (például `tyutyutyu/workflows/.github/workflows/verify.yml`). Érték: a hívott workflow azon jobjának neve, amely a checket jelenti (például `verify`).
- Érvényesítés (konfigurációs hiba): a tábla meg van adva, de a `required_workflow_check` nincs; üres kulcs vagy érték; nem szöveg érték; `@`-ot tartalmazó vagy `./`-rel kezdődő kulcs; `${{`-t tartalmazó érték.
- „Megbízható hívó” egy workflow-fájlban, ha mind teljesül:
  - a `pull_request` trigger megfelel a mai feltételeknek (nincs `paths`/`paths-ignore` szűrő, a `branches` szűrő nem zárja ki az alapértelmezett ágat, a `types` szűrő tartalmazza az `opened`, `synchronize`, `reopened` értéket);
  - van olyan job, amelynek a checkneve (a `name`, annak hiányában az azonosítója) pontosan a `required_workflow_check` értéke;
  - ennek a jobnak a `uses` értéke az utolsó `@` előtt pontosan egy kulccsal egyezik, és utána nem üres ref áll;
  - a jobnak nincs `strategy.matrix`-a.
  A hívó checkje: `<required_workflow_check> / <a kulcshoz tartozó érték>`.
- A megbízható hívót a szabály a függő tartalomban keresi: `workspace.paths(WORKFLOWS_DIR)` és `workspace.read(path)`, vagyis az alapértelmezett ág fájljai a futás korábbi írásaival együtt.
- Elsőbbség: ha legalább egy fájlban van megbízható hívó, a ruleset kötelező workflow-checkjei a talált hívó-checkek (ismétlés nélkül, rendezve), és a sima `required_workflow_check` nem kerül be, akkor sem, ha egy másik fájlban van ilyen nevű sima job.
- Ha nincs megbízható hívó, a mai viselkedés érvényes változatlanul: csak az alapértelmezett ág commitja számít, a check neve `required_workflow_check`, a problémák üzenetei ugyanazok.
- Motor: a `_evaluate` a repóra vonatkozó `repo_ruleset` szabályokat minden más szabály után alkalmazza, a configbeli helyüktől függetlenül. A riportban a találatok sorrendje a config sorrendje marad.
- Auto-merge: a `_verify_required` akkor is igaz, ha a megkövetelt check a hívó formájú.
- README: a „`repo_ruleset`” szakasz (Options táblázat és a statikus döntést leíró bekezdések) és az „Auto-merge” szakasz frissítése.
- A tervezési döntés rögzítése natív Backlog-döntésként (lásd a megvalósítási terv utolsó lépését).

### Out of scope
- A `github-manager.toml` módosítása: a beállítást a közös verify hívó feladata kapcsolja be.
- A `self_hosted_runners` szabály (külön feladat) és a hívó sablonja (külön feladat).
- A sima workflow-check szabályainak lazítása: a nem megbízható, függőben lévő fájlok továbbra sem számítanak.
- A `required_status_checks` globos beállítás.

## Implementation plan
1. `RepoRuleset._build` (`ruleset.py`): olvasd be a táblát `options.table("reusable_workflow_checks", {})` hívással, érvényesítsd a Scope szerint, és tárold új mezőben (`dict[str, str]`).
2. `workflows.py`: tedd lehetővé, hogy egy workflow-szövegről eldönthető legyen, megbízható hívó-e, és mi a checkje. Használd újra a `_compose`, a `_jobs_of`, a `_pull_request_trigger` és a `_filter_problem` függvényt, hogy a trigger feltételei egy helyen maradjanak. A `_workflow_check_problem(workspace, check, branch)` mai viselkedése a hívó nélküli esetre maradjon meg.
3. Új függvény a hívó-checkek összegyűjtésére a függő tartalomból (`workspace.paths` és `workspace.read`, a `_workflow_files` szűrőjével). Ha a fájllista nem olvasható (`None`), az eredmény üres, és a mai ág dönt.
4. `RepoRuleset`: az `apply` és a `_checks` a hívó-checkeket használja, ha vannak; különben a mai logikát. A `workflow_check_problem` `None`-t ad, ha van megbízható hívó; a `requires_workflow_check` ilyenkor igaz, ha a rulesetek elérhetők.
5. `engine.py`, `_evaluate`: alkalmazd előbb a nem `RepoRuleset` szabályokat a config sorrendjében, utána a `RepoRuleset` szabályokat; a `findings` lista a config sorrendjében álljon össze. A `_verify_required` feltétele maradjon a `required_workflow_check == VERIFY_CHECK`, és a `requires_workflow_check` új viselkedése révén fedje a hívó formát is.
6. Tesztek a `tests/test_rules_ruleset.py`-ban (segédek: `verify_rule`, `workflow`, `VERIFY_PATH`, `SIMPLE_VERIFY`, `make_workspace`):
   - hívó az alapértelmezett ágon: a payload `required_status_checks` listájában `verify / verify` van, `verify` nincs;
   - sima `verify` az alapértelmezett ágon, a hívó a `workspace.write`-tal ugyanarra az útvonalra írva: csak `verify / verify`;
   - sima `verify` egy másik fájlban (például `ci.yml`), a hívó függőben a `verify.yml`-ben: csak `verify / verify`;
   - a hívó job mátrixos, a trigger szűrt, a `uses` nem konfigurált workflow-ra mutat, vagy nincs ref: a hívó nem számít, a mai eredmény és üzenet marad (a nem konfigurált hívásra a „calls a reusable workflow” üzenet);
   - a beállítás nélkül a `test_verify_check_ignores_files_written_by_earlier_rules` és a `test_verify_check_problem_is_named` módosítás nélkül zöld;
   - az érvénytelen beállítások a `test_ruleset_options_are_validated` paraméterlistájában.
7. Tesztek a `tests/test_engine.py`-ban (`FakeGitHub`, `process_repo`):
   - egy repó, amelynek az alapértelmezett ágán sima `verify` workflow van; a config egy `file_sync` szabályt (a hívót írja) és egy `repo_ruleset` szabályt tartalmaz. `fix=True` után a ruleset csak a `verify / verify` checket követeli, a pull request tartalmazza a hívót, és az auto-merge bekapcsolt;
   - ugyanez mindkét szabálysorrenddel azonos rulesetet ad;
   - a riport találatai a config sorrendjében állnak.
8. README a Scope szerint. Írd le az átállás következményét is: a ruleset frissítése és a compliance pull request beolvasztása között a többi nyitott pull request nem olvasztható be, mert azokon még nem jelenik meg az új check.
9. Rögzítsd a döntést a `backlog decision create` paranccsal, magyarul, `accepted` státusszal, a négy szakasszal:
   - Context: a hívó check neve `verify / verify`; az átálláskor a compliance pull request már csak ezt jelenti; a korábbi szabály szerint függő fájl nem számít.
   - Decision: a megbízható hívó a függő tartalomból is számít, és elsőbbséget élvez a sima check előtt; a `repo_ruleset` szabályok a többi szabály után futnak.
   - Alternatives: (a) a hívóban egy összesítő job tartja meg a `verify` nevet: elvetve, mert külön runner-jobot és láthatóságtól függő `runs-on` kifejezést kíván az azonos hívóban; (b) az átállás idejére a check elhagyása: elvetve, mert addig ellenőrizetlenül lehetne beolvasztani; (c) a config sorrendjére bízott kiértékelés: elvetve, mert egy átrendezés csendben elrontaná az átállást.
   - Consequences: az átállás ablakában a többi nyitott pull request várakozik; ha a compliance pull request checkje elbukik, a repó visszaállítható úgy, hogy lekerül a hívó szabályának bevezetési listájáról (a következő futás visszaállítja a régi checket).

## Verification
- `uv run ruff format -q . && task verify` — a teljes ellenőrzés sikeres.
- `uv run pytest tests/test_rules_ruleset.py tests/test_engine.py -q` — az új és a meglévő tesztek zöldek.
- `backlog decision list --plain` — az új döntés szerepel a listában; `backlog decision view <azonosító> --plain` mind a négy szakaszt mutatja.

## Dependencies and risks
- Nincs kódbeli előfeltétel. A közös verify hívó feladata erre épül.
- Feltevés: a közös workflow jobjának neve `verify` lesz; a név a beállítás értéke, ezért később kódváltozás nélkül módosítható.
- Kockázat: az átállás ablakában a repó többi pull requestje várakozik, és ha a közös workflow a repóban elbukik, a repó elakad. Kezelés: fokozatos bevezetés próbarepókkal, és visszaállítás a bevezetési listáról való levétellel.
- Kockázat: a szabályok futási sorrendjének változása eltérő találatsorrendet adhat a riportban. Kezelés: a találatok sorrendje a config sorrendje marad, és ezt teszt rögzíti.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 reusable_workflow_checks nélkül a repo_ruleset viselkedése változatlan: a meglévő tesztek módosítás nélkül zöldek
- [x] #2 Ha az alapértelmezett ág workflow-jában a verify nevű job a beállított reusable workflow-t hívja megfelelő pull_request triggerrel, a ruleset kötelező checkjei között a verify / <érték> szerepel, a verify nem
- [x] #3 Ha az alapértelmezett ágon sima verify job van, de a futás egy korábbi szabálya megbízható hívót írt ugyanabba vagy másik workflow-fájlba, a ruleset csak a verify / <érték> checket követeli meg
- [x] #4 A mátrixos hívó job, a szűrt trigger, a nem beállított workflow hívása és a ref nélküli uses nem számít megbízható hívónak; ilyenkor a mai eredmény és a mai üzenetek érvényesek
- [x] #5 A ruleset tartalma nem függ attól, hogy a repo_ruleset szabály a configban a hívót író szabály előtt vagy után áll, és a riport találatai a config sorrendjében maradnak
- [x] #6 Az auto-merge bekapcsol azon a compliance pull requesten is, amelynél a megkövetelt check a hívó formájú
- [x] #7 Az érvénytelen reusable_workflow_checks beállítás (required_workflow_check nélkül megadva, üres kulcs vagy érték, @-ot tartalmazó vagy ./-rel kezdődő kulcs) konfigurációs hiba
- [x] #8 A README repo_ruleset és Auto-merge szakasza leírja az új beállítást, a függő tartalom szerepét, az elsőbbséget és az átállás következményét
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 A `uv run ruff format -q . && task verify` sikeres
- [x] #2 Egyik kezelt repóba sem történt írás (nem futott `task repos:fix`)
- [x] #3 A diff nem tartalmaz a feladathoz nem tartozó változást, ideiglenes fájlt vagy titkot
- [x] #4 A záró összefoglaló rögzíti a megváltozott viselkedést és a verifikáció eredményét
- [x] #5 A tervezési döntés natív Backlog-döntésként rögzítve és visszaolvasva (négy szakasz, accepted státusz)
- [x] #6 A github-manager.toml nem változott
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-55-repo-ruleset-kotelezo-check-a-megbizhato-reusabl.

Ellenőrzés (2026-12-06): uv run ruff format -q . && task verify sikeres (831 passed, 1 skipped – élő integrációs teszt; lefedettség ~99%). A meglévő tesztek nem módosultak (tests diff: csak hozzáadás). A decision-11 accepted, négy szakasszal visszaolvasva. github-manager.toml nem változott.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Új opcionális repo_ruleset beállítás: reusable_workflow_checks (reusable workflow hivatkozás ref nélkül → a checket adó job). A required_workflow_check nevű, a beállított workflow-t nem üres reffel, mátrix nélkül, megbízható pull_request triggerrel hívó job megbízható hívó; a szabály a függő tartalomban (alapértelmezett ág + a futás korábbi írásai) is keresi. Ha van ilyen, a kötelező workflow-check a '<check> / <job>' (pl. verify / verify), a sima check nem kerül be; ha nincs, a korábbi viselkedés változatlan. A motor a repo_ruleset szabályokat a többi után futtatja, a riport a config sorrendjét tartja; az auto-merge a hívó formájú checkkel is bekapcsol. Érvényesítés: tábla required_workflow_check nélkül, üres kulcs/érték, nem szöveg érték, @ vagy ./ a kulcsban, ${{ az értékben konfigurációs hiba. README (repo_ruleset, Auto-merge) frissítve, az átállás ablakának költségével; döntés: decision-11. Ellenőrzés: task verify sikeres, 831 passed, 1 skipped. Kockázat: az átállás alatt a repó többi nyitott PR-je várakozik; a beállítást a közös verify hívó feladata kapcsolja be a github-manager.toml-ban.
<!-- SECTION:FINAL_SUMMARY:END -->
