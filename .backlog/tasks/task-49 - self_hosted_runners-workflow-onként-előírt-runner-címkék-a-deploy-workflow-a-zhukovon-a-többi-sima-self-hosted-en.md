---
id: TASK-49
title: >-
  self_hosted_runners: workflow-onként előírt runner címkék (a deploy workflow a
  zhukovon, a többi sima self-hosted-en)
status: In Progress
assignee:
  - '@claude'
created_date: '2026-11-27T00:20:33Z'
updated_date: '2026-12-01T21:39:11Z'
labels: []
dependencies: []
ordinal: 48000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
A tyutyutyu-org repókban minden workflow jobjai bármelyik org szintű self-hosted runneren futhatnak (`[self-hosted]`), a deploy workflow (`.github/workflows/deploy.yml`) jobjai viszont csak a zhukov runneren (`[self-hosted, zhukov]`), mert ott építik és indítják a docker compose stacket. Eddig a szabály csak repószintű `allowed_runs_on` halmazokat ismert, így vagy a zhukov címkét írta ki a deploy workflow-ból, vagy bármelyik job futhatott volna a zhukovon. (Első változat job-azonosító szerint kötött; a tulajdonos kérésére workflow-fájl szerintire módosítva.)
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Az új, opcionális `workflow_runs_on` tábla workflow-fájl útvonalhoz (pontos egyezés, a kis- és nagybetű számít) egy címkekészletet rendel; az adott workflow minden `runs-on`-os jobjának pontosan ezt kell használnia (halmazként, kis- és nagybetű nélkül)
- [ ] #2 A `workflow_runs_on`-ban nem szereplő workflow-k jobjai változatlanul az `allowed_runs_on` halmazok egyikét használhatják, a csere értéke a `runs_on`
- [ ] #3 Egy `workflow_runs_on`-beli workflow jobjainak ubuntu-* vagy más self-hosted címkekészletét a fix a workflow saját készletére írja át; a többi esetet (expression, mátrix stb.) manuálisként jelzi, mint eddig
- [ ] #4 Érvénytelen `workflow_runs_on` (nem tábla, nem közvetlenül a .github/workflows/ alatti .yml/.yaml kulcs, üres vagy nem szöveges lista, `self-hosted` nélküli készlet) konfigurációs hiba
- [ ] #5 Unit tesztek a tests/test_rules_workflows.py-ban és engine teszt a tests/test_engine.py-ban; a README szabályleírása dokumentálja az opciót
- [ ] #6 A github-manager.toml private-self-hosted-runners szabálya: `allowed_runs_on = [["self-hosted"]]`, `workflow_runs_on = { ".github/workflows/deploy.yml" = ["self-hosted", "zhukov"] }`
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. SelfHostedRunners: workflow_runs_on mező (workflow útvonal -> címkekészlet), validálás a _build-ben.
2. Workflow-fájlonkénti cél (_Target: engedett halmazok + csere érték); _job_problem, _rewritable, _replacement, _verified ezt kapja.
3. Unit és engine tesztek, README, github-manager.toml.
4. uv run ruff format -q . && task verify
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Megvalósítva: job_runs_on mező és validálás, jobonkénti _Target; unit, config és engine tesztek; README; github-manager.toml. task verify zöld (776 passed, 99% coverage). A zhukov-deployment skill (~/.claude/skills) deploy.yml példája és leírása is frissítve.

Módosítás a tulajdonos kérésére: nem a deploy jobnak, hanem a deploy workflow-nak kell a zhukovon futnia. A job_runs_on helyett workflow_runs_on (kulcs: a workflow fájl útvonala, közvetlenül a .github/workflows/ alatt); a cél fájlonként számolódik, a lokális uses: ./ hívások továbbra is kimaradnak. Tesztek, README, github-manager.toml és a zhukov-deployment skill frissítve. task verify zöld (779 passed, 1 skipped, 99.36%).
<!-- SECTION:NOTES:END -->
