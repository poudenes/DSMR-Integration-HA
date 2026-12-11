# DSMR Energy/Gas Costs (Home Assistant)

Custom integration om de gegevens van je energiecontract in te voeren en daaruit automatisch
prijssensoren (voor het Energie-dashboard), kostensensoren (dag / maand / jaar) en een
Lovelace-card te maken. Werkt met elke bron van meterstanden (native DSMR, P1-dongle, DSMR Reader).

> 🚧 In ontwikkeling — zie [SPEC.md](SPEC.md) voor het ontwerp.

## Installatie (HACS)

1. HACS → Integraties → ⋮ → *Custom repositories* → `https://github.com/poudenes/DSMR-Integration-HA` (type: Integration).
2. Installeer **DSMR Energy/Gas Costs** en herstart Home Assistant.
3. Instellingen → Apparaten & diensten → *Integratie toevoegen* → **DSMR Energy/Gas Costs**.

## Card

De integratie levert een eigen Lovelace-card mee; je hoeft niets apart via HACS te installeren.
Na de update en een herstart staat **DSMR Energy/Gas Costs** in de cardkiezer van je dashboard.

```yaml
type: custom:energy-contract-card
entry: 3_jaar_zeker      # begin van de entity-id's van je contract
period: month            # day | month | year
show_breakdown: true     # verdeling stroom / gas / vast
show_forecast: true      # verwachting voor de gekozen periode
show_months: true        # grafiek per uur, dag of maand, naast vorig jaar
show_tariffs: true       # lopende tarieven en resterende contractdagen
```

Alle opties zijn ook in de visuele editor in te stellen. Tik op een bedrag om de bijbehorende sensor te openen.

### Extra cards

Vier extra cards, elk voor stroom of gas (`energy: electricity | gas`). Ook die staan in de
cardkiezer en hebben een visuele editor.

| Card | Wat |
|---|---|
| `custom:energy-contract-archive-card` | verbruik en kosten per uur (dag), per dag (maand) of per maand (jaar); blader met ‹ › door de geschiedenis |
| `custom:energy-contract-compare-card` | twee periodes naast elkaar met verbruik, kosten en het verschil |
| `custom:energy-contract-trend-card` | gemiddeld verbruik per uur en per weekdag over 7 dagen, 30 dagen of 1 jaar, met vorig jaar als stippellijn |
| `custom:energy-contract-live-card` | stroom: actueel vermogen van de laatste 1, 6 of 24 uur; gas: verbruik per 5 minuten of per uur |

```yaml
type: custom:energy-contract-archive-card
entry: 3_jaar_zeker
energy: electricity      # of gas
level: month             # day | month | year (archive en compare)
```

```yaml
type: custom:energy-contract-trend-card
entry: 3_jaar_zeker
energy: gas
range: 30                # 7 | 30 | 365
```

```yaml
type: custom:energy-contract-live-card
entry: 3_jaar_zeker
energy: electricity
power_entity: sensor.dsmr_reading_electricity_currently_delivered   # optioneel, wordt anders gezocht
range: 1                 # 1 | 6 | 24 uur
```

De live-card voor stroom gebruikt de geschiedenis van de vermogenssensor; die moet dus door de
recorder worden bewaard.

### Vaste kosten

Archief, Vergelijken, Trend en Live tonen standaard alleen de verbruikskosten van stroom of gas.
Met `show_fixed: true` komen de vaste kosten (vaste leveringskosten, netbeheer, min de
vermindering energiebelasting) erbij, met het totaal. Elke card toont alleen de vaste kosten van
zijn eigen energiesoort:

- **stroom**: vastrecht stroom + netbeheer stroom − vermindering energiebelasting (zoals op de
  jaarnota; dit kan negatief zijn);
- **gas**: vastrecht gas + netbeheer gas.

Stroom + gas samen is dus precies het totaal in de hoofdcard. De verdeling staat als attributen
`electricity` en `gas` op de sensor `vaste_kosten_per_dag`; voor periodes met andere tarieven
gebruiken de cards de verhouding van de huidige tarieven.

```yaml
type: custom:energy-contract-archive-card
entry: 3_jaar_zeker
energy: electricity
show_fixed: true
```

### Tijdnotatie

Elke card heeft de optie `time_format`: `auto` (standaard; volgt de instelling in je HA-profiel),
`24` voor 21:00 of `12` voor 9 PM. Dat geldt voor de assen, de tooltips, het piekuur en de tijden
in de live-card.

```yaml
time_format: 24
```

### Accentkleur

Elke card (ook de hoofdcard) heeft de optie `accent_color`: elke CSS-kleur, bijvoorbeeld
`"rgb(77, 34, 179)"`, `"#FF7A59"` of `var(--primary-color)`. Die kleurt de staven en lijnen,
de actieve tab, de gekozen dag in de kalender en de laad-indicator, en geeft de achtergrond
een zachte gloed vanuit de rechterbovenhoek. Zonder deze optie gebruiken
de cards de energiekleuren van je thema (stroom blauw, gas rood).

Vergelijken, Trend en Archief (stroom) tonen twee reeksen. Standaard krijgen beide de
accentkleur, de tweede lichter. Met `color_one` en `color_two` kies je ze los, bijvoorbeeld
voor meer contrast:

| Card | `color_one` | `color_two` |
|---|---|---|
| Vergelijken | Vergelijk | met |
| Trend | Deze periode | Vorig jaar |
| Archief (stroom) | Normaal | Dal |
| Verdeling | Gemeten (totaal, areas, apparaten) | Onbekend |

```yaml
type: custom:energy-contract-compare-card
entry: 3_jaar_zeker
energy: electricity
color_one: "#FFD600"
color_two: "#29B6F6"
```

De verdeling stroom / gas / vast in de hoofdcard gebruikt standaard ook die energiekleuren.
Met `elec_color`, `gas_color` en `fixed_color` kies je per onderdeel een eigen CSS-kleur:

```yaml
type: custom:energy-contract-card
entry: 3_jaar_zeker
accent_color: rgb(77, 34, 179)
elec_color: "#4D9DE0"
gas_color: "#E15554"
fixed_color: "#9E9E9E"
```

```yaml
type: custom:energy-contract-archive-card
entry: 3_jaar_zeker
energy: electricity
accent_color: rgb(77, 34, 179)
```

### Verdeling (Sankey)

`custom:energy-contract-flow-card` laat zien waar je stroom heen gaat. Links staat het totaal
van het contract, in het midden de areas (of eigen groepen) en rechts de apparaten. Wat niet
apart gemeten wordt, komt samen in **Onbekend**. Met Dag / Maand / Jaar en de pijltjes blader
je door de geschiedenis, met Verbruik / Kosten wissel je tussen kWh en euro's.

- **areas**: kies ze in de editor, of geef in YAML de naam (zoals in HA) of het area-id. De card zoekt zelf de energiesensoren in die area (ook via het apparaat): sensoren
  met `device_class: energy`, een oplopende stand en statistieken in de recorder. Dubbele
  sensoren zonder statistieken vallen zo vanzelf weg. Met `exclude` sluit je sensoren uit.
- **entities**: losse sensoren, of een eigen groep met `name` en `children`.
- **colors**: een eigen kleur per area (id of naam), groep of apparaat, in elke CSS-notatie
  (`blue`, `"#2E7D32"`, `rgb(255, 120, 0)`). Apparaten krijgen de kleur van hun area, tenzij
  ze er zelf een hebben.
- **names**: eigen namen per sensor. Standaard is het de apparaatnaam; een woord dat in alle
  namen voorkomt (zoals "Switch") wordt weggelaten.
- **total_entity**: een andere totaalsensor dan het stroomverbruik van het contract.
- **Kosten**: per uur het verbruik maal de gemiddelde prijs van dat uur (normaal of dal), dus
  alles samen is precies de verbruikskosten van stroom; vaste kosten tellen niet mee.

Met `layout: vertical` staat het diagram rechtop: het totaal bovenaan, de areas in een rij
eronder en per area de apparaten als staven naar rechts; handig bij veel apparaten.
Met `max_devices` (bijvoorbeeld 4) toont elke area alleen de grootste apparaten en komt de rest
samen als "Overig (n)"; onderaan klap je met "Alles uitklappen" alles open.
Apparaten zonder verbruik in de gekozen periode worden weggelaten; onderaan staat hoeveel, met
"Bekijken" voor de lijst. Klik op het diagram voor een groot
overzicht met volledige namen; daar opent een klik op een apparaat de details. Met `popup_opacity`
(0–100%, standaard 100) maak je die popup doorzichtig.

De card rekent alleen met statistieken, nooit met de huidige stand; negatieve sprongen of
onmogelijk grote stappen van een meter worden genegeerd.

```yaml
type: custom:energy-contract-flow-card
entry: 3_jaar_zeker
level: day             # day | month | year
layout: vertical       # horizontal | vertical
max_devices: 4         # per area; de rest als "Overig" (0 = alles)
display: usage         # usage | cost
areas:
  - Kitchen
  - Bathroom
  - area: Living Room
    name: Woonkamer
    color: "#FF7A59"
    exclude:
      - sensor.xmas_1_kwh
entities:
  - name: Slaapkamer
    children:
      - sensor.bed_left_kwh
      - sensor.bed_right_kwh
names:
  sensor.fridge_kwh: Koelkast
colors:
  Kitchen: "#2E7D32"
  7658e17d8ede44a7be3562808673ca97: blue
  sensor.fridge_kwh: rgb(255, 120, 0)
```

## Overstappen naar andere meters

Stap je over op andere sensoren (bijvoorbeeld van DSMR Reader naar de integratie DSMR Slimme
Meter), kies dan de nieuwe meterstanden in *Configureren → Bron wijzigen*. De integratie ziet
welke bronnen veranderen en biedt aan het verbruik van de oude sensoren over te nemen: van het
einde van de verbruiksgeschiedenis tot het eerste uur van de nieuwe sensor. Zo tonen de cards
geen gat, ook als DSMR Reader daarna verdwijnt. De kosten lopen gewoon door.

Volgorde bij een overstap van DSMR Reader:

1. Stop de DSMR Reader-app (die gebruikt de P1-poort).
2. Voeg DSMR Slimme Meter toe op dezelfde poort.
3. Kies in *Bron wijzigen* de nieuwe meterstanden (tarief 1, tarief 2, gas) en laat
   *Verbruik van de oude bronnen overnemen* aan.
4. Kies in de live-card de nieuwe vermogenssensor en pas het energiedashboard aan.

Een latere DSMR Reader-import laat de overgenomen uren staan.

## Versies

Versienummers volgen [Semantic Versioning](https://semver.org/lang/nl/); zie [CHANGELOG.md](CHANGELOG.md).
Elke versie is een GitHub-release (`vX.Y.Z`), zodat HACS updates netjes aanbiedt.
