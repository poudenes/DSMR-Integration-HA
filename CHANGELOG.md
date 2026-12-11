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

## [0.8.1] - 2026-12-11

### Toegevoegd

- Verdeling: de optie `max_devices`: per area alleen de grootste apparaten, de rest samen als
  "Overig (n)" (de tooltip noemt welke). Onderaan zet "Alles uitklappen" alle apparaten terug
  en "Inklappen" vat ze weer samen; ook in de popup. Standaard 0 = alles tonen.

## [0.8.0] - 2026-12-10

### Toegevoegd

- Verdeling: de optie `layout` met `vertical` (staand): het totaal bovenaan, de areas in een
  rij eronder en per area de apparaten als staven naar rechts. Beter leesbaar bij veel
  apparaten. `horizontal` (liggend) blijft de standaard. De popup volgt dezelfde weergave.

### Gewijzigd

- Verdeling: apparaten zonder verbruik in de gekozen periode worden weggelaten. Onderaan staat
  hoeveel het er zijn, met "Bekijken" voor de lijst per area.

## [0.7.4] - 2026-12-10

### Gewijzigd

- Verdeling: kWh staan altijd met minstens één cijfer achter de komma (onder 10 kWh twee),
  ook bij grote totalen zoals een jaar. Voorheen werd boven 100 kWh afgerond op hele getallen.

### Toegevoegd

- Verdeling: de optie `colors` met een eigen kleur per area (id of naam), groep of apparaat,
  in elke CSS-notatie. De `areas`-lijst blijft gewoon, zodat de editor blijft werken.

## [0.7.3] - 2026-12-09

### Toegevoegd

- Verdeling: `color_one` (gemeten: totaal, areas en apparaten) en `color_two` (Onbekend), net
  als bij de andere cards. Een eigen `color` per area of apparaat gaat voor.
- Alle cards: de optie `time_format` voor de tijdnotatie: `auto` (standaard, volgt het
  HA-profiel), `24` (21:00) of `12` (9 PM). Geldt voor assen, tooltips, het piekuur en de
  tijden in de live-card.

## [0.7.2] - 2026-12-09

### Opgelost

- Verdeling: de popup was doorzichtig bij thema's met een transparante cardachtergrond. Hij
  gebruikt nu de (dekkende) achtergrondkleur van het thema.

### Toegevoegd

- Verdeling: de optie `popup_opacity` (0–100%, standaard 100) om de popup toch doorzichtig te
  maken.

## [0.7.1] - 2026-12-09

### Toegevoegd

- Verdeling: klik op het diagram voor een groot overzicht in een popup, met volledige namen.
  Daar opent een klik op een apparaat de details van die sensor; sluiten met ✕, Escape of
  naast het venster klikken.

### Opgelost

- Verdeling: alle areas en apparaten zijn nu ook bij Dag en Maand te zien, ook als ze in die
  periode 0 verbruikten (voorheen werden die weggelaten).

- Verdeling: apparaten heten weer naar hun apparaat ("Fridge") in plaats van de algemene
  sensornaam ("Consumption [kWh]").
- Verdeling: areas die in YAML met hun naam zijn opgegeven, geven geen fouten meer in de editor
  (het area-veld wordt dan verborgen; aanpassen kan in YAML).

## [0.7.0] - 2026-12-09

### Toegevoegd

- Nieuwe card **Verdeling** (`custom:energy-contract-flow-card`): een Sankey-diagram van het
  stroomverbruik per area en apparaat, met het niet-gemeten deel als "Onbekend".
  - Areas vinden zelf hun energiesensoren (met statistieken); losse sensoren en eigen groepen
    kan ook, met `exclude`, `names` en eigen kleuren.
  - Dag / Maand / Jaar met bladeren door de geschiedenis, en wisselen tussen verbruik en kosten.
  - Kosten per apparaat met de prijs per uur (normaal / dal), zodat het totaal precies de
    verbruikskosten van stroom is.
  - Negatieve of onmogelijk grote meterstappen (zoals een overloop bij Z-Wave) worden genegeerd.

## [0.6.8] - 2026-12-07

### Toegevoegd

- Archief (stroom): `color_one` en `color_two` kleuren nu ook normaal en dal; in de editor
  heten ze daar "Kleur normaal" en "Kleur dal".

## [0.6.7] - 2026-12-07

### Toegevoegd

- Vergelijken en Trend: de opties `color_one` en `color_two` om de kleuren van de eerste en
  tweede periode los van `accent_color` te kiezen (staven, lijnen, legenda en tooltip).

## [0.6.6] - 2026-12-07

### Gewijzigd

- Archief, Vergelijken, Trend en Live tonen met `show_fixed` nu alleen de vaste kosten van hun
  eigen energiesoort: stroom = vastrecht + netbeheer − vermindering energiebelasting, gas =
  vastrecht + netbeheer. Stroom + gas samen is weer het totaal van de hoofdcard (voorheen
  stond het volledige bedrag op beide cards).

### Toegevoegd

- De sensor `vaste_kosten_per_dag` heeft de attributen `electricity` en `gas` met de verdeling
  per dag.

## [0.6.5] - 2026-12-06

### Toegevoegd

- Hoofdcard: de opties `elec_color`, `gas_color` en `fixed_color` om de kleuren van de
  verdeling stroom / gas / vast (balk en legenda) aan te passen, naast `accent_color`.

## [0.6.4] - 2026-12-06

### Toegevoegd

- Optie `show_fixed` voor Archief, Vergelijken, Trend en Live (ook in de visuele editor): toont
  de vaste kosten (stroom en gas samen) naast de verbruikskosten.
  - Archief: onder de kosten "+ vast € … = € …", en de vaste kosten in de tooltip.
  - Vergelijken: extra regels Vaste kosten en Totaal, met verschil.
  - Trend: kosten per dag, plus vast en het totaal.
  - Live: onder de kosten van vandaag "+ vast € … = € …".

### Gewijzigd

- Vergelijken: het verschil staat op twee vaste regels (bedrag, daaronder het percentage), zodat
  alle regels en de stroom- en gascard even hoog zijn.

## [0.6.3] - 2026-12-06

### Gewijzigd

- Stroom- en gascards van hetzelfde type zijn nu even hoog, zodat ze netjes naast elkaar staan:
  - Archief gas toont onder het verbruik het gemiddelde per uur, dag of maand (bij stroom staat
    daar normaal · dal).
  - Live stroom heeft net als gas een kopje boven de grafiek ("Vermogen").

## [0.6.2] - 2026-12-06

### Gewijzigd

- Live-card gas: zonder statistieken in de gekozen periode staat er nu een uitleg (met de
  gassensor en een verwijzing naar de recorder) in plaats van een lege grafiek. Is er wel data maar
  geen verbruik, dan staat er 0,00 m³.
- Live-card: het veld Vermogenssensor staat alleen in de editor als Energie op Stroom staat.

## [0.6.1] - 2026-12-06

### Opgelost

- De kostensensoren voor vandaag, deze maand en dit jaar telden alleen vanaf het moment dat de
  integratie zelf mat. Ze nemen nu ook het geïmporteerde deel van de lopende periode mee (bv.
  1 december tot de start van de integratie). Dit gebeurt bij het starten en na elke import, en
  wordt bij opnieuw toepassen vervangen, dus er telt niets dubbel. De vaste kosten van de startdag
  telt de integratie zelf al en worden niet nog eens opgeteld.
- Live-card: staat er een vermogenssensor ingesteld die niet meer bestaat (bv. na een overstap van
  DSMR Reader), dan zoekt de card zelf een andere. Bij het zoeken worden sensoren per fase
  overgeslagen. Het label in de editor noemt nu "W of kW".

## [0.6.0] - 2026-12-06

### Toegevoegd

- Overstappen naar andere meters zonder gat in de verbruiksgeschiedenis. Kies je in
  *Configureren → Bron wijzigen* een andere sensor, dan toont een extra stap per meter hoeveel
  verbruik de oude sensor heeft sinds het einde van de geschiedenis, en neemt dat (standaard aan)
  over tot het eerste uur van de nieuwe sensor. Daarna volgt een melding.
- Een latere DSMR Reader-import herschrijft alleen het deel vóór de overname; de overgenomen uren
  blijven staan.

## [0.5.3] - 2026-12-06

### Gewijzigd

- Met `accent_color` krijgt ook de achtergrond van de card een zachte gloed in die kleur,
  vanuit de rechterbovenhoek (zoals de Hevy-cards).

## [0.5.2] - 2026-12-06

### Toegevoegd

- Optie `accent_color` voor alle cards, ook in de visuele editor (bv. `rgb(77, 34, 179)`,
  `#FF7A59` of `var(--primary-color)`). Kleurt staven, lijnen, de actieve tab, de gekozen dag in
  de kalender en de laad-indicator. Zonder de optie blijven de energiekleuren van het thema.

## [0.5.1] - 2026-12-06

### Toegevoegd

- Archief en Vergelijken: tik op de datum voor een kalender (zoals in DSMR Reader). Dag toont
  een maandkalender, Maand een raster van maanden, Jaar een raster van jaren; tik op de titel om
  uit te zoomen (dagen → maanden → jaren) en snel ver terug te gaan.

### Gewijzigd

- Archief en Vergelijken laden sneller aanvoelend: opgehaalde periodes worden onthouden (terug
  bladeren is direct), de vorige periode wordt op de achtergrond alvast opgehaald, en tijdens het
  laden blijft het vorige beeld gedimd staan met een laad-indicator in plaats van een lege card.
  Een periode met "nu" erin wordt na 5 minuten opnieuw opgehaald.

## [0.5.0] - 2026-12-06

### Toegevoegd

Vier nieuwe cards, elk voor stroom of gas, met visuele editor en tooltip (aanwijzen of tikken):

- **Archief** (`custom:energy-contract-archive-card`): verbruik en kosten per uur, dag of maand;
  blader met ‹ › door de geschiedenis, met een knop terug naar vandaag. Stroom gestapeld in
  normaal en dal.
- **Vergelijken** (`custom:energy-contract-compare-card`): twee vrij te kiezen periodes naast
  elkaar (standaard: nu tegenover vorig jaar) met verbruik, kosten, het verschil en een grafiek.
- **Trend** (`custom:energy-contract-trend-card`): gemiddeld verbruik per uur van de dag en per
  weekdag over 7 dagen, 30 dagen of 1 jaar, met dezelfde periode vorig jaar als stippellijn,
  plus gemiddelde per dag en piekuur.
- **Live** (`custom:energy-contract-live-card`): stroom toont het actuele vermogen en de lijn van
  de laatste 1, 6 of 24 uur (pieken blijven zichtbaar); gas toont het verbruik per 5 minuten of
  per uur. De vermogenssensor wordt automatisch gezocht of is in te stellen.

## [0.4.0] - 2026-12-06

### Toegevoegd

- De DSMR Reader-import neemt nu ook het **verbruik** over (kWh normaal, kWh dal en m³ gas).
  Het komt in eigen statistieken van de integratie
  (`energy_contract:<contract>_verbruik_stroom_normaal`, `…_verbruik_stroom_dal` en
  `…_verbruik_gas`), tot het eerste uur waarin je huidige meter zelf statistieken heeft.
  De statistieken van je meters zelf worden niet aangepast.
- Bij elke import worden deze verbruiksstatistieken eerst gewist en opnieuw geschreven, dus
  opnieuw importeren telt niets dubbel. Na een overstap naar andere meters (bv. de DSMR-integratie
  van HA) importeer je opnieuw om de geschiedenis tot de overstap aan te vullen.
- De prijssensoren hebben een attribuut `history` met de bijbehorende verbruiksstatistiek; de card
  telt die op bij de statistieken van de meter, zodat de tooltip ook vóór november kWh en m³ toont.
- De melding na de import noemt ook het geïmporteerde verbruik.
- Bij het verwijderen van een contract worden de verbruiksstatistieken ook verwijderd.

## [0.3.2] - 2026-12-06

### Toegevoegd

- Card: horizontale hulplijnen met bedragen in de grafiek.
- Card: aanwijzen (muis) of tikken (tablet/telefoon) op een staaf toont een tooltip met de
  kosten, kWh en m³ van die periode, voor dit jaar en vorig jaar, plus de verwachting bij de
  lopende periode.
- De prijssensoren hebben een attribuut `source` met de meter waar de prijs bij hoort; de card
  haalt daarmee het verbruik op.

### Opmerking

- Verbruik (kWh/m³) is zichtbaar voor de periode waarin je meters statistieken hebben. De
  verbruiksgeschiedenis uit DSMR Reader volgt in een volgende versie.

## [0.3.1] - 2026-12-06

### Gewijzigd

- Card: de grafiek en de verwachting wisselen nu mee met Dag / Maand / Jaar:
  - **Dag**: kosten per uur (stroom + gas) van vandaag naast dezelfde dag vorig jaar, en de
    verwachting voor vandaag;
  - **Maand**: kosten per dag van deze maand naast dezelfde maand vorig jaar, en de
    verwachting voor deze maand;
  - **Jaar**: kosten per maand naast vorig jaar, en de verwachting voor dit jaar.

## [0.3.0] - 2026-12-06

### Toegevoegd

- Lovelace-card `custom:energy-contract-card`, meegeleverd met de integratie (geen aparte
  installatie nodig):
  - totaal van vandaag, deze maand of dit jaar, met vergelijking t.o.v. dezelfde periode
    vorig jaar;
  - verdeling stroom / gas / vast;
  - verwachting voor deze maand en dit jaar (vaste kosten exact, stroom en gas op basis van
    vorig jaar, gecorrigeerd met de afgelopen 30 dagen);
  - staafjes per maand, dit jaar naast vorig jaar, met de verwachting van de lopende maand;
  - lopende tarieven, resterende contractdagen en een badge als de tarieven bijgewerkt
    moeten worden;
  - visuele editor; werkt met licht en donker thema.

## [0.2.2] - 2026-12-06

### Gewijzigd

- De sensoren voor vaste kosten (vandaag, deze maand en dit jaar) staan nu onder het
  apparaat **Energiecontract – <naam> – Tarieven**. Het kostenapparaat bevat nu de 9
  sensoren voor stroom, gas en totaal.

## [0.2.1] - 2026-12-06

### Gewijzigd

- De sensoren staan nu verdeeld over twee apparaten:
  - **Energiecontract – <naam>**: de 12 kostensensoren (stroom, gas, vast en totaal;
    vandaag, deze maand en dit jaar).
  - **Energiecontract – <naam> – Tarieven**: de vaste gegevens uit de setup (prijs stroom
    normaal/dal, prijs gas, vaste kosten per dag, contract dagen resterend en contract
    loopt af).
- Entity-id's, statistieken en opslag blijven ongewijzigd; na de update verhuizen de
  sensoren vanzelf naar het juiste apparaat.

## [0.2.0] - 2026-12-06

### Toegevoegd

- Import van de DSMR Reader-geschiedenis (REST API v2) als long-term statistics onder de
  12 kostensensoren, via *Configureren → Geschiedenis importeren* of de actie
  `energy_contract.import_dsmr_reader`.
  - Kosten standaard **herberekend** met het contract vanaf de ingangsdatum (juiste
    dal-prijs, vaste kosten incl. vermindering energiebelasting, tariefhistorie per moment);
    daarvóór de bedragen van DSMR Reader, verdeeld over de uren naar verbruik.
  - Sluit aan op de eigen statistieken zonder sprong en is herhaalbaar zonder dubbeltelling.
  - Draait op de achtergrond met een melding bij start en einde; de API-key wordt niet
    opgeslagen of gelogd.
- 19 extra tests (75 in totaal).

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

[Unreleased]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.8.1...HEAD
[0.8.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.7.4...v0.8.0
[0.7.4]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.7.3...v0.7.4
[0.7.3]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.7.2...v0.7.3
[0.7.2]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.8...v0.7.0
[0.6.8]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.7...v0.6.8
[0.6.7]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.6...v0.6.7
[0.6.6]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.5...v0.6.6
[0.6.5]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.4...v0.6.5
[0.6.4]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.3...v0.6.4
[0.6.3]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.2...v0.6.3
[0.6.2]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.5.3...v0.6.0
[0.5.3]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.3.2...v0.4.0
[0.3.2]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.2.2...v0.3.0
[0.2.2]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/poudenes/DSMR-Integration-HA/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/poudenes/DSMR-Integration-HA/releases/tag/v0.1.0
