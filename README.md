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
