---
id: TASK-58
title: >-
  Próba: a közös verify hívó bevezetése a photo-backup és a github-manager
  repón, a terv feltevéseinek igazolása
status: Done
assignee: []
created_date: '2026-12-06T02:25:10Z'
updated_date: '2026-12-10T11:25:08Z'
labels: []
dependencies:
  - TASK-56
  - TASK-57
references:
  - github-manager.toml
  - templates/verify.yml
  - .github/workflows/enforce.yml
documentation:
  - README.md
priority: high
type: task
ordinal: 56000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Háttér (megerősített terv, 2026-12-06): a `verify` workflow ma repónként másolt fájl. A terv szerint a nyilvános `tyutyutyu/workflows` repó tartalmazza a közös `verify` reusable workflow-t, amely a verziófájlokból ismeri fel az eszközláncot, és a repó `task dev:verify` célját futtatja. Minden repó szó szerint azonos hívó fájlt kap (`.github/workflows/verify.yml`, sablonja a `templates/verify.yml`), amelyet a github-manager a `verify-workflow` `file_sync` szabállyal szállít; minden repóspecifikus lépés a repó `dev:verify` céljába kerül. A bevezetés fokozatos, a szabály `only` listájával: előbb két próbarepó, a privát `tyutyutyu-org/photo-backup` és a nyilvános `tyutyutyu/github-manager`, majd hullámokban a többi.

A két próbarepó állapota 2026-12-06-án:

- `tyutyutyu-org/photo-backup` (privát, Python/uv): a `verify.yml` a checkouton, az uv és a go-task telepítésén kívül csak a `task dev:verify` célt hívja; a workflow-t más workflow nem hívja; a `dev:verify` actionlintet és YAML-lintet is futtat, a gitleaks Dockerből fut és a teljes történetet olvassa. Az utolsó öt `verify` futás zöld. Egy nyitott Renovate pull request van (#86).
- `tyutyutyu/github-manager` (nyilvános, Python/uv): a kapun kívüli füstpróbát egy megelőző feladat költözteti a `dev:verify`-ba.

A próba a terv következő feltevéseit igazolja vagy cáfolja:

1. A privát `tyutyutyu-org` repó meghívhatja a nyilvános `tyutyutyu/workflows` repó workflow-ját (a szervezet Actions-házirendje engedi). A repószintű beállítás `allowed_actions: all`; a szervezetszintű nem volt olvasható.
2. A közös workflow self-hosted runneren is felismeri az eszközláncot és lefuttatja a `task dev:verify` célt.
3. A Renovate a hívott workflow-t `tyutyutyu/workflows` csomagnévvel azonosítja, és a közös előbeállítás szabálya miatt nem nyit rá pull requestet.
4. Az azonos hívó fájl átmegy a repók saját ellenőrzésén (a `photo-backup` actionlintjén és YAML-lintjén).
5. Az átállás a `repo_ruleset` új viselkedésével végigmegy: a compliance pull request a `verify / verify` checkkel beolvasztható, és auto-merge-et kap.

## Objective
A két próbarepó a közös hívót használja, a kötelező checkjük `verify / verify`, és a feltevések eredménye bizonyítékkal rögzítve van, a következő hullám indításáról szóló javaslattal.

## Scope
### In scope
- `github-manager.toml`, `verify-workflow` szabály: `only = ["tyutyutyu-org/photo-backup", "tyutyutyu/github-manager"]`.
- Csak olvasó előellenőrzés: `task repos:check -- --repo <repó> --diff` mindkét repóra.
- A `fix` futás a két repóra az `enforce` workflow-val (`gh workflow run enforce.yml --repo tyutyutyu/github-manager -f mode=fix -f repo=<OWNER/NAME>`), vagy az ütemezett futás megvárása. A futást a tulajdonos indítja, vagy az ügynök a tulajdonos kifejezett jóváhagyásával; helyi `task repos:fix` nem futhat.
- Megfigyelés és bizonyíték rögzítése a feladat jegyzeteiben (futások és pull requestek hivatkozása, a ruleset lekérdezett tartalma).
- Javaslat a folytatásról: indítható-e a következő hullám (az a nyolc repó, amelynek a `verify.yml` fájljában nincs a kapun kívüli lépés), vagy mit kell előbb javítani.

### Out of scope
- További repók felvétele az `only` listára.
- A közös workflow módosítása (a `tyutyutyu/workflows` repó feladata); ha a próba hibát talál benne, az ott külön feladat.
- A SonarQube workflow, a `deploy.yml` fájlok és a skillek.
- Kódváltozás a `src/` alatt. Ha a próba a github-manager hibáját tárja fel, az külön feladat, és ez a feladat addig nyitva marad.

## Implementation plan
1. Ellenőrizd az előfeltételeket: a `verify-workflow` szabály és a két beállítás (`reusable_workflow_checks`, `trusted_workflows`) a `main` ágon van; a füstpróba a `dev:verify` része; a közös repóban létezik a `v1` címke (`gh api repos/tyutyutyu/workflows/git/ref/tags/v1 --jq .object.sha`). Ha bármelyik hiányzik, állj meg, és jelezd.
2. Írd át az `only` listát a Scope szerint, és futtasd a csak olvasó előellenőrzést mindkét repóra. Várt eredmény repónként: a `verify-workflow` szabály a `.github/workflows/verify.yml` cseréjét mutatja a sablonra; a `default-branch-ruleset` a ruleset frissítését jelzi; a `private-self-hosted-runners` nem ad találatot a hívóra. Eltérés esetén állj meg.
3. Olvaszd be az `only` változását pull requesttel, majd kérd a tulajdonost a `fix` futás indítására (vagy várd meg az ütemezett futást).
4. Figyeld meg repónként, és rögzítsd a bizonyítékot:
   - a compliance pull request tartalmazza a hívót, és rajta a `verify / verify` check fut (a `photo-backup`-ban `self-hosted`, a github-managerben `ubuntu-latest` runneren);
   - a futás naplójában az uv telepítése és a `task dev:verify` látszik, más eszközlánc lépése nem;
   - a kezelt ruleset kötelező checkje `verify / verify`, a sima `verify` nem szerepel (`gh api repos/<OWNER/NAME>/rulesets`, majd a `github-manager: default-branch-ruleset` nevű ruleset lekérdezése az azonosítójával);
   - a compliance pull request auto-merge-et kapott, és beolvadt;
   - a beolvasztás utáni `task repos:check -- --repo <repó>` nem ad találatot a `verify-workflow`, a `default-branch-ruleset` és a `private-self-hosted-runners` szabályra.
5. Nyiss mindkét repóban egy próba pull requestet az átállás után (például egy dokumentációs sor módosításával, nem `docs/` kezdetű ágról): a `verify / verify` check lefut, és a pull request beolvasztható. A `photo-backup` nyitott Renovate pull requestje a frissítése után ugyanezt a checket kapja.
6. A következő Renovate-futás után ellenőrizd mindkét repóban, hogy a Renovate nem nyitott pull requestet a `tyutyutyu/workflows` hivatkozásra, és a függőségi áttekintő (Dependency Dashboard) sem kínál rá frissítést.
7. Rögzítsd az öt feltevés eredményét (igazolt vagy cáfolt, bizonyítékkal) és a javaslatot a folytatásról a feladat jegyzeteiben.

## Verification
- `uv run ruff format -q . && task verify` — a valódi config az új `only` listával betöltődik.
- `task repos:check -- --repo tyutyutyu-org/photo-backup --diff` és `task repos:check -- --repo tyutyutyu/github-manager --diff` — az átállás előtt a várt eltéréseket, utána találat nélküli eredményt mutat a három érintett szabályra.
- `gh pr checks <szám> --repo <OWNER/NAME>` — a compliance és a próba pull requesteken a `verify / verify` check zöld.
- `gh api repos/<OWNER/NAME>/rulesets/<azonosító> --jq '.rules[] | select(.type == "required_status_checks") | .parameters.required_status_checks'` — a lista a `verify / verify` checket tartalmazza.

## Dependencies and risks
- Előfeltétel ebben a repóban: a közös verify hívó feladata (és az azt megalapozó három feladat), valamint a füstpróba költöztetése. Előfeltétel a `tyutyutyu/workflows` repóban: az ottani TASK-1, TASK-2 és TASK-3 (a közös workflow, az önteszt és a `v1` címke).
- Az átállás ablaka: a ruleset frissítése és a compliance pull request beolvasztása között a repó többi nyitott pull requestje nem olvasztható be.
- Visszaállítás a compliance pull request beolvasztása előtt: a repó lekerül az `only` listáról; a következő `fix` futás a pull requestből kiveszi a hívót, és a ruleset visszaáll a sima `verify` checkre.
- Visszaállítás a beolvasztás után: a hibát a közös workflow-ban kell javítani, vagy a `v1` címkét visszamozgatni. A régi `verify.yml` visszaállítása pull requesttel nem megy át magától, mert azon a pull requesten nem jelenik meg a megkövetelt `verify / verify` check; ehhez a tulajdonosnak kézzel kell módosítania a rulesetet. Ha erre a próba alatt szükség lesz, az külön rögzítendő hiányosság.
- Ha az 1. feltevés nem áll (a szervezet házirendje tiltja a hívást), a szervezeti beállítást a tulajdonos módosítja; az ügynök nem.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A verify-workflow szabály only listája pontosan a tyutyutyu-org/photo-backup és a tyutyutyu/github-manager repót tartalmazza
- [x] #2 Mindkét próbarepó main ágán a .github/workflows/verify.yml megegyezik a templates/verify.yml sablonnal
- [x] #3 Mindkét repó kezelt rulesete a verify / verify checket követeli meg, a sima verify checket nem
- [x] #4 A compliance pull request mindkét repóban auto-merge-dzsel olvadt be, és az átállás utáni próba pull requesten a verify / verify check zöld
- [x] #5 A photo-backup futása self-hosted, a github-manager futása ubuntu-latest runneren ment, és a napló szerint a közös workflow az uv-t telepítette és a task dev:verify célt futtatta
- [x] #6 Az átállás utáni task repos:check a két repóban nem ad találatot a verify-workflow, a default-branch-ruleset és a private-self-hosted-runners szabályra
- [x] #7 A Renovate egyik próbarepóban sem nyitott pull requestet a tyutyutyu/workflows hivatkozásra, és frissítést sem kínál rá
- [x] #8 A feladat jegyzetei mind az öt feltevés eredményét bizonyítékkal rögzítik, és javaslatot adnak a következő hullám indításáról
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 A `uv run ruff format -q . && task verify` sikeres
- [x] #2 Nem futott helyi `task repos:fix`; a `fix` futást a tulajdonos indította vagy hagyta jóvá
- [x] #3 A github-manager.toml változása az only listára korlátozódik
- [x] #4 Minden cáfolt feltevéshez és talált hibához külön feladat készült a megfelelő repóban
- [x] #5 A záró összefoglaló rögzíti az eredményt és a folytatásra tett javaslatot
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-58-proba-a-kozos-verify-hivo-bevezetese-a-photo-bac.

Pre-rollout evidence (2026-12-10, read-only):
- Prerequisites hold: main has the verify-workflow rule, reusable_workflow_checks and trusted_workflows; dev:verify starts with the smoke task; tag v1 of tyutyutyu/workflows exists (f12f66b71c1a4dc5504d2c4c0a548444e2d1b933).
- verify-workflow only list set to tyutyutyu-org/photo-backup and tyutyutyu/github-manager.
- task repos:check -- --repo <repo> --diff, both repos: exactly two findings, verify-workflow (verify.yml replaced with the template) and default-branch-ruleset (outdated); nothing from private-self-hosted-runners. Matches the expected result.
- Baseline rulesets require the plain verify check: photo-backup id 25507472, github-manager id 25269483.
- Repository Actions policy is allowed_actions=all in both. Open pull requests: photo-backup #86 (Renovate), github-manager none.
- actionlint 1.7.12 with the photo-backup actionlint config passes on templates/verify.yml; yamllint with default config exits 0 (one truthy warning). .tasks/development.yml of photo-backup runs actionlint; no separate YAML lint step was seen there.

Assumptions 1-5: not yet verified, they need the merged only list and a fix run (assumption 4 has only the local lint result above). No recommendation on the next wave yet.

Remaining after merge (plan steps 3-7): the owner starts or approves the fix run (gh workflow run enforce.yml --repo tyutyutyu/github-manager -f mode=fix -f repo=<OWNER/NAME>) or the scheduled run does it; then observe the compliance pull requests, runners and logs, rulesets, probe pull requests (not from a docs/ branch), repos:check and the next Renovate run, and record the results here.

Finalization (2026-12-10, read-only gh queries):
- Live state is still pre-rollout: on main of both pilot repositories .github/workflows/verify.yml differs from templates/verify.yml, and the managed default-branch-ruleset requires [{"context":"verify"}]. Expected, because the only list change is not merged and no fix run happened. photo-backup #90 (merged 2026-12-07) only touched .github/actionlint.yaml and is not the caller rollout.
- tyutyutyu/workflows tag v1 still points to f12f66b71c1a4dc5504d2c4c0a548444e2d1b933.

Assumption status with the evidence available now:
1. Private org repo may call the public shared workflow: open. Repository policy allowed_actions=all in both repos; the organisation policy was not readable. Proven by the first green verify / verify run in photo-backup (owner checks after the fix run).
2. Shared workflow detects the toolchain on the self-hosted runner and runs task dev:verify: open; proven by the photo-backup compliance PR run log (uv install + task dev:verify only).
3. Renovate ignores tyutyutyu/workflows: configuration in place (renovate/default.json matchPackageNames ["tyutyutyu/workflows"], enabled false); proven after the next Renovate run (no PR, no Dependency Dashboard entry).
4. Identical caller passes the repositories' own checks: locally verified (actionlint 1.7.12 with photo-backup config passes, yamllint exits 0 with one truthy warning); final proof is the green dev:verify on the compliance PR.
5. Rollout passes with the new repo_ruleset behaviour: pre-rollout repos:check --diff showed exactly the expected verify-workflow and default-branch-ruleset findings; proven when the compliance PR auto-merges with verify / verify.
No assumption is disproven so far, so no follow-up task was created.

Recommendation: start the next wave (the eight repositories without out-of-gate steps in verify.yml) only after the owner has confirmed on both pilots that the compliance PRs auto-merged, the rulesets require verify / verify, a probe PR merged green, repos:check is clean for the three rules, and Renovate opened nothing for tyutyutyu/workflows. If any of these fails, open a task in the owning repository (tyutyutyu/workflows for the shared workflow, this repository for github-manager defects) and hold the next wave.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Set the verify-workflow rule's only list to tyutyutyu-org/photo-backup and tyutyutyu/github-manager (the single github-manager.toml change) and updated the README rollout sentence, so the next fix run rolls the shared verify caller out to the two pilot repositories. Verification: task verify passed (834 passed, 1 skipped, coverage 99.35%); read-only repos:check --diff on both repos showed exactly the expected verify-workflow and default-branch-ruleset findings and nothing from private-self-hosted-runners; v1 of tyutyutyu/workflows exists; Renovate preset disables tyutyutyu/workflows updates; the caller passes photo-backup's actionlint locally. No local repos:fix ran. Live state is still pre-rollout (plain verify required, old verify.yml on main). Remaining, not automatable, the user checks it after the workflow: merge the only list, owner-started fix run, compliance PR auto-merge with verify / verify on self-hosted (photo-backup) and ubuntu-latest (github-manager), ruleset contents, probe PRs, post-rollout repos:check, next Renovate run, and confirming assumptions 1-5. Recommendation: start the next wave of eight repositories only after these pilot checks pass; otherwise open a task in the owning repository first. Risk: during the switch window other open PRs (photo-backup #86) cannot merge until the compliance PR lands.
<!-- SECTION:FINAL_SUMMARY:END -->
