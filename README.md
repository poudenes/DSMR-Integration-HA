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

## Versies

Versienummers volgen [Semantic Versioning](https://semver.org/lang/nl/); zie [CHANGELOG.md](CHANGELOG.md).
Elke versie is een GitHub-release (`vX.Y.Z`), zodat HACS updates netjes aanbiedt.
