---
id: decision-11
title: >-
  repo_ruleset: a megbízható reusable workflow-hívó check számít, a függő
  tartalomból is
date: '2026-12-06T21:55:03Z'
status: accepted
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
A reusable workflow-t hívó job checkje nem `verify`, hanem `verify / verify`. A közös verify hívó bevezetésekor a compliance pull request már csak ezt a checket jelenti; ha a ruleset a régi `verify` checket követeli, a pull request nem olvasztható be. A korábbi szabály szerint a függő (a futás korábbi szabályai által írt) fájl nem számít.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
A megbízható hívó (a `reusable_workflow_checks` beállításban megnevezett reusable workflow-t hívó, megfelelő triggerű, mátrix nélküli job) a függő tartalomból is számít, és elsőbbséget élvez a sima check előtt: ilyenkor a kötelező workflow-check a `verify / <job>`. A `repo_ruleset` szabályok a többi szabály után futnak, a configbeli helyüktől függetlenül; a riport a config sorrendjét tartja.
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Az átállás ablakában a többi nyitott pull request várakozik, mert azokon még nem jelenik meg az új check. Ha a compliance pull request checkje elbukik, a repó visszaállítható úgy, hogy lekerül a hívó szabályának bevezetési listájáról (a következő futás visszaállítja a régi checket).
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
(a) A hívóban egy összesítő job tartja meg a `verify` nevet: elvetve, mert külön runner-jobot és láthatóságtól függő `runs-on` kifejezést kíván az azonos hívóban.
(b) Az átállás idejére a check elhagyása: elvetve, mert addig ellenőrizetlenül lehetne beolvasztani.
(c) A config sorrendjére bízott kiértékelés: elvetve, mert egy átrendezés csendben elrontaná az átállást.
<!-- SECTION:ALTERNATIVES:END -->
