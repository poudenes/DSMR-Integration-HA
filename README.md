# DSMR Energy/Gas Costs (Home Assistant)

Custom integration om de gegevens van je energiecontract in te voeren en daaruit automatisch
prijssensoren (voor het Energie-dashboard), kostensensoren (dag / maand / jaar) en een
Lovelace-card te maken. Werkt met elke bron van meterstanden (native DSMR, P1-dongle, DSMR Reader).

> 🚧 In ontwikkeling — zie [SPEC.md](SPEC.md) voor het ontwerp.

## Installatie (HACS)

1. HACS → Integraties → ⋮ → *Custom repositories* → `https://github.com/poudenes/DSMR-Integration-HA` (type: Integration).
2. Installeer **DSMR Energy/Gas Costs** en herstart Home Assistant.
3. Instellingen → Apparaten & diensten → *Integratie toevoegen* → **DSMR Energy/Gas Costs**.

## Versies

Versienummers volgen [Semantic Versioning](https://semver.org/lang/nl/); zie [CHANGELOG.md](CHANGELOG.md).
Elke versie is een GitHub-release (`vX.Y.Z`), zodat HACS updates netjes aanbiedt.
