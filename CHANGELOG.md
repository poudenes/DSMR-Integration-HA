# Changelog

Alle noemenswaardige wijzigingen in deze integratie staan in dit bestand.

Het formaat volgt [Keep a Changelog](https://keepachangelog.com/nl/1.1.0/) en de
versienummering volgt [Semantic Versioning](https://semver.org/lang/nl/):

- **MAJOR** (`x.0.0`): wijziging die bestaande installaties breekt (bv. entity-id's of opslag veranderen).
- **MINOR** (`0.x.0`): nieuwe functionaliteit, achterwaarts compatibel.
- **PATCH** (`0.0.x`): bugfix zonder nieuwe functionaliteit.

Zolang de versie onder `1.0.0` ligt is de integratie in ontwikkeling; `1.0.0` volgt
zodra alles uit de SPEC (import, card, acties, tests) klaar is.

## [Unreleased]

## [0.1.1] - 2026-12-06

### Opgelost

- Repareren van de melding "tarieven bijwerken per 1 januari" sloeg het stroomscherm over
  en sloeg alleen de gastarieven op.
- Een contractnaam zonder letters of cijfers (bv. `!!!`) werd niet geweigerd.

### Toegevoegd

- Testsuite (56 tests) voor rekenmodel, config flow, options flow, coordinator/sensoren
  en repairs, met `pytest-homeassistant-custom-component`.
- CI-workflow met HACS-validatie, Hassfest en de tests bij elke push.

## [0.1.0] - 2026-12-06

Eerste versie.

### Toegevoegd

- Config flow in vier stappen: bronsensoren (controle op eenheid en numerieke waarde),
  tarieven stroom, tarieven gas (6 decimalen, negatieve vermindering energiebelasting)
  en contractgegevens.
- Rekenmodel: prijzen per eenheid, vaste kosten per dag (schrikkeljaar-bewust, om 00:00
  in één keer geboekt) en delta-logica met bescherming tegen `unavailable`, meterwissels
  en onwaarschijnlijke sprongen.
- Periodes vandaag / deze maand / dit jaar met reset op lokale middernacht, inhalen van
  gemiste dagen en `previous_period`.
- Alle stand in één opslag (`.storage/energy_contract.<entry_id>`), zodat er na een
  herstart niets dubbel wordt geteld.
- 18 entities: prijssensoren (EUR/kWh, EUR/m³) voor het Energie-dashboard, vaste kosten
  per dag, 12 kostensensoren, dagen resterend en "contract loopt af".
- Options flow: tarieven bijwerken (met tariefhistorie), bron wijzigen (nieuwe basis bij
  overstap) en contractgegevens.
- Repairs: tarieven bijwerken per 1 januari (direct te repareren), contract loopt af,
  bronsensor zonder waarde en genegeerde sprong.
- Nederlandse en Engelse vertalingen, iconen per sensor en een eigen integratie-icoon
  (licht en donker).

[Unreleased]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/poudenes/DSMR-Integration-HA/releases/tag/v0.1.0
