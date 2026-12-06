# SPEC — `energy_contract` (Home Assistant custom integration)

> Ontwerpdocument om in Claude Code mee te starten.
> Taal UI: **Nederlands** (met Engelse vertaling). Code, identifiers en comments: **Engels**.
> Werkwijze in Claude Code: **stap voor stap**, per stap één vraag/opdracht, eerst laten zien wat er verandert.

---

## 1. Doel

Eén nette plek om de gegevens van het energiecontract in te voeren, en daaruit automatisch:

- **prijssensoren** (stroom normaal/dal, gas) die direct bruikbaar zijn in het Energie-dashboard;
- **kostensensoren** (vandaag / deze maand / dit jaar) voor stroom, gas, vaste kosten en totaal;
- een **mooie Lovelace-card** die met de integratie wordt meegeleverd;
- een eenmalige **migratie van de DSMR Reader-geschiedenis** naar long-term statistics.

Hiermee kan de **DSMR Reader-add-on** worden vervangen door de ingebouwde HA-integratie **DSMR Slimme Meter** + deze integratie.

### Waarom

| | DSMR Reader (nu) | Nieuw |
|---|---|---|
| Geheugen | ~415 MiB RAM + ~540 MB swap (nulmeting 6 dec 2026) | een paar MB |
| Keten | P1 → DSMR Reader → MQTT → Mosquitto → HA | P1 → HA |
| Entities | ~65 `sensor.dsmr_…` via MQTT | ±15–20 overzichtelijke sensoren |
| Contractgegevens | in DSMR Reader-UI | config/options flow in HA |

---

## 2. Context (huidige situatie)

- **HA OS**, Home Assistant **2026.11.3**, host met **3,7 GB RAM**.
- Slimme meter **DSMR 5.0**, **P1 via USB** in de HA-machine.
- Meter telt **normaal + dal** apart; leverancier rekent ook normaal/dal af (maandoverzicht toont dal en piek).
- Geen teruglevering (0,000 kWh) — geen zonnepanelen.
- Energie-dashboard is **leeg** (nog niets ingesteld).
- Contract: **"3 jaar Zeker"** (vaste leveringstarieven; belasting en netbeheer wijzigen per 1 januari).
- Tijdelijke oplossing aanwezig (wordt opgeruimd zodra de integratie draait):
  - `input_number.helpers_contract_*` (10 helpers)
  - template-sensoren `Energieprijs stroom normaal/dal`, `Energieprijs gas`, `Energie vaste kosten per dag/deze maand`

---

## 3. Basis

| | |
|---|---|
| Domain | `energy_contract` |
| Naam | Energiecontract |
| Type | `service` (config entry, `single_config_entry: false` → meerdere contracten mogelijk, bv. bij overstap) |
| IoT class | `calculated` |
| Distributie | HACS (custom repository) |
| Min. HA-versie | 2026.11 |

### Repo-structuur

```
energy_contract/
├── custom_components/energy_contract/
│   ├── __init__.py
│   ├── manifest.json
│   ├── const.py
│   ├── config_flow.py          # config + options flow
│   ├── coordinator.py          # rekenmodel, listeners op bronsensoren
│   ├── sensor.py
│   ├── binary_sensor.py        # contract loopt af
│   ├── dsmr_reader_import.py   # migratie DSMR Reader → statistics
│   ├── services.yaml
│   ├── strings.json
│   ├── translations/
│   │   ├── nl.json
│   │   └── en.json
│   └── frontend/
│       └── energy-contract-card.js
├── tests/
├── hacs.json
├── README.md
└── SPEC.md
```

---

## 4. Config flow (installatie)

Alle bedragen **incl. btw**, **6 decimalen**, invoer als tekstvak (`NumberSelector` met `mode: box`, `step: 0.000001`).

### Stap 1 — Bron (waar lezen we van?)

| Veld | Selector | Opmerking |
|---|---|---|
| Stroom normaal (meterstand) | `EntitySelector` domain `sensor`, device_class `energy` | cumulatief (kWh), `total_increasing` |
| Stroom dal (meterstand) | idem | |
| Gas (meterstand) | `EntitySelector` device_class `gas` | cumulatief (m³) |

- Valideer: unit `kWh` resp. `m³`, numerieke state.
- Werkt met elke bron (native DSMR, P1-dongle, DSMR Reader-MQTT) — de integratie is bron-onafhankelijk.

### Stap 2 — Stroom

| Veld (UI-label = contractterm) | Key | Eenheid | Testwaarde |
|---|---|---|---|
| Variabele leveringskosten normaal | `elec_delivery_normal` | €/kWh | 0,127171 |
| Variabele leveringskosten dal | `elec_delivery_low` | €/kWh | 0,111441 |
| Energiebelasting | `elec_tax` | €/kWh | 0,122863 |
| Opslag duurzame energie | `elec_ode` | €/kWh | 0,000000 |
| Vaste leveringskosten | `elec_fixed_month` | €/maand | 9,499710 |
| Netbeheerkosten | `elec_grid_day` | €/dag | 1,248599 |
| Vermindering energiebelasting | `elec_tax_reduction_day` | €/dag | **−1,740245** (negatief invoeren, zoals op contract) |

### Stap 3 — Gas

| Veld | Key | Eenheid | Testwaarde |
|---|---|---|---|
| Variabele leveringskosten | `gas_delivery` | €/m³ | 0,629563 |
| Energiebelasting | `gas_tax` | €/m³ | 0,699574 |
| Opslag duurzame energie | `gas_ode` | €/m³ | 0,000000 |
| Vaste leveringskosten | `gas_fixed_month` | €/maand | 8,499040 |
| Netbeheerkosten | `gas_grid_day` | €/dag | 0,656062 |

### Stap 4 — Contract

| Veld | Key | Voorbeeld |
|---|---|---|
| Naam | `name` | 3 jaar Zeker |
| Leverancier | `supplier` | (vrij tekstveld) |
| Ingangsdatum | `start_date` | `DateSelector` |
| Einddatum | `end_date` | `DateSelector`, optioneel |

### Stap 5 — (optioneel) Geschiedenis importeren uit DSMR Reader

Zie §8. Overslaan moet altijd kunnen; later starten via de actie `energy_contract.import_dsmr_reader`.

---

## 5. Options flow

Dezelfde velden als stap 2–4 (bron wijzigen mag ook). Typisch gebruik: **1 januari** energiebelasting, vermindering energiebelasting en netbeheerkosten bijwerken.

- Tariefwijziging geldt **vanaf het moment van opslaan** (geen herberekening van het verleden).
- Sla per wijziging een regel op in een **tariefhistorie** (`entry.options["tariff_history"]`: lijst van `{valid_from, values}`) zodat de card en een eventuele herberekening weten welk tarief wanneer gold.

---

## 6. Rekenmodel

### Prijzen (per eenheid)

```
price_elec_normal = elec_delivery_normal + elec_tax + elec_ode   → 0,250034 €/kWh
price_elec_low    = elec_delivery_low    + elec_tax + elec_ode   → 0,234304 €/kWh
price_gas         = gas_delivery         + gas_tax  + gas_ode    → 1,329137 €/m³
```

### Variabele kosten (delta-gebaseerd)

- Listener (`async_track_state_change_event`) op de drie bronsensoren.
- `delta = new - old`; alleen tellen als beide numeriek zijn en `delta > 0`.
- `delta < 0` (meterwissel/reset) → negeren, nieuwe basis vastleggen, warning loggen.
- Niet-numeriek (`unknown`/`unavailable`) → overslaan, laatste geldige waarde onthouden.
- Absurde sprong (bv. > 50 kWh of > 20 m³ in één update) → negeren + repair issue (beschermt tegen een foute eerste waarde na herstart).
- `cost += delta * price_x` voor de juiste tariefsensor.

### Vaste kosten (per dag)

```
fixed_day = elec_fixed_month * 12 / days_in_year
          + elec_grid_day
          + elec_tax_reduction_day        (negatief)
          + gas_fixed_month  * 12 / days_in_year
          + gas_grid_day
```

- `days_in_year` = 365 of 366 (schrikkeljaar).
- Met de testwaarden: **≈ € 0,7563 per dag** (zonder vermindering ≈ € 2,50).
- Opbouw: **lineair door de dag** (bij elke update van de coordinator: `fixed_day * verstreken_fractie_van_de_dag`), zodat de totalen vloeiend lopen. Alternatief (eenvoudiger): per dag in één keer bijtellen om 00:00 — keuze vastleggen in de eerste implementatiestap.

### Periodes

- Resets op **lokale** middernacht, eerste van de maand, 1 januari (`async_track_time_change`).
- Bij reset: vorige waarde opslaan als attribuut `previous_period` (voor de card: "vorige maand").
- Alle kostensensoren zijn `RestoreSensor` → overleven een herstart, inclusief de laatst gebruikte meterstand.
- Gemiste reset (HA stond uit over middernacht) → bij opstarten detecteren via opgeslagen `period_start` en alsnog resetten.

---

## 7. Entities

Device: **"Energiecontract – <naam>"** (één device per config entry).

### Prijzen

| Entity | Eenheid | Opmerking |
|---|---|---|
| `sensor.<naam>_prijs_stroom_normaal` | EUR/kWh | voor Energie-dashboard |
| `sensor.<naam>_prijs_stroom_dal` | EUR/kWh | voor Energie-dashboard |
| `sensor.<naam>_prijs_gas` | EUR/m³ | voor Energie-dashboard |
| `sensor.<naam>_vaste_kosten_per_dag` | EUR | `device_class: monetary` |

### Kosten — per periode `vandaag` / `deze_maand` / `dit_jaar`

| Entity-patroon | Eenheid | Klasse |
|---|---|---|
| `sensor.<naam>_kosten_stroom_<periode>` | EUR | `monetary`, `state_class: total` + `last_reset` |
| `sensor.<naam>_kosten_gas_<periode>` | EUR | idem |
| `sensor.<naam>_kosten_vast_<periode>` | EUR | idem |
| `sensor.<naam>_kosten_totaal_<periode>` | EUR | idem |

Attributen (waar zinvol): `previous_period`, `period_start`, `consumption` (kWh/m³ in die periode), `tariff_snapshot`.

### Overig

| Entity | Type | Opmerking |
|---|---|---|
| `binary_sensor.<naam>_contract_loopt_af` | `problem` | `on` vanaf 60 dagen voor `end_date` |
| `sensor.<naam>_contract_dagen_resterend` | dagen | |

### Repairs

- **1 januari**: repair issue "Werk energiebelasting en netbeheerkosten bij" (met link naar options flow), tot de options één keer zijn opgeslagen na 1 januari.
- 60 dagen voor einddatum: repair issue "Contract loopt af op …".
- Onbekende/niet-numerieke bronsensor langer dan 1 uur.

---

## 8. Migratie DSMR Reader-geschiedenis

### Doel

De historie van DSMR Reader (verbruik + kosten) als **long-term statistics** onder de eigen sensoren importeren, zodat cards en Energie-dashboard de volledige geschiedenis tonen.

### Bron — ⚠️ eerst verifiëren in Claude Code

- DSMR Reader heeft een **REST API** (v2) met o.a. dag- en uurstatistieken incl. kosten.
  Te verifiëren: exacte endpoints (verwacht iets als `/api/v2/statistics/day` en `/api/v2/statistics/hour`), paginering, veldnamen (verwacht o.a. `electricity1`, `electricity2`, `gas`, `electricity1_cost`, `electricity2_cost`, `gas_cost`, `fixed_cost`, `total_cost`) en auth (header `Authorization: Token <key>`).
- API moet in DSMR Reader zijn aangezet (API-key). Bereikbaarheid vanuit HA-core naar de add-on (poort/hostname) testen.
- Fallback als de API niet bruikbaar is: CSV-export uit DSMR Reader inlezen (`import_from_file`-variant).

### Config (stap 5 of actie)

| Veld | |
|---|---|
| URL DSMR Reader | bv. `http://<addon-hostname>:<poort>` |
| API-key | `TextSelector(type=password)` — nooit loggen |
| Vanaf datum | standaard: alles |
| Historische kosten | keuze: **(a)** bedragen van DSMR Reader overnemen zoals toen berekend, **(b)** opnieuw berekenen met dit contract (alleen voor periode ≥ `start_date`) |

> Let op bij (a): in DSMR Reader stond voor **dal én normaal 0,250034** ingesteld → dal is historisch ~1,6 ct/kWh te duur berekend. Bij (b) wordt dat gecorrigeerd voor de contractperiode.

### Werking

1. Ophalen in batches (uurdata waar mogelijk, anders daguren verdelen op 00:00).
2. Omzetten naar `StatisticData` per uur: `start`, `state`, `sum` (cumulatief, oplopend).
3. Wegschrijven met `homeassistant.components.recorder.statistics.async_import_statistics` onder de `statistic_id` = `entity_id` van de eigen kostensensoren (source `recorder`), met correcte `StatisticMetaData` (`has_sum: True`, unit `EUR` / `kWh` / `m³`).
4. **Aansluiten:** import loopt t/m het uur vóór de eerste eigen meting; de `sum` van de eerste eigen statistiek wordt hierop aangesloten (offset), zodat er geen sprong ontstaat.
5. **Idempotent:** opnieuw uitvoeren overschrijft dezelfde uren, geen dubbeltelling.
6. Afsluiten met een persistent notification: *"X jaar geïmporteerd, Y uren, € Z totaal"*.

### Optioneel (aparte, expliciete keuze)

- Ook de **kWh/m³-historie** importeren onder de geselecteerde **bronsensoren** (de native DSMR-entities), zodat het Energie-dashboard de volledige verbruikshistorie toont.
  Dit raakt statistieken van een andere integratie → alleen na bevestiging, met waarschuwing en een backup-advies.

### Volgorde bij de overstap

1. Backup HA.
2. Integratie installeren en configureren **met DSMR Reader nog actief** als bron.
3. Geschiedenis importeren.
4. Controleren in card + Energie-dashboard.
5. DSMR Reader stoppen (geeft de USB-poort vrij) → native **DSMR Slimme Meter** toevoegen (minimale tijd tussen updates: 30 s).
6. In de options flow de **bron** omzetten naar de native DSMR-sensoren (delta-logica vangt de overgang op; eerste waarde = nieuwe basis).
7. Energie-dashboard instellen met de prijssensoren.
8. Opruimen: `input_number.helpers_contract_*`, tijdelijke template-sensoren, DSMR Reader-add-on, MQTT-sensoren, `/lovelace/dsmr` ombouwen.
9. Nameting geheugen: `docker stats --no-stream` (nulmeting DSMR Reader: 415 MiB RAM + ~540 MB swap).

---

## 9. Lovelace-card — `energy-contract-card`

### Levering

- Meegeleverd in `custom_components/energy_contract/frontend/`.
- Registreren in `async_setup`: static path via `hass.http.async_register_static_paths` + `frontend.add_extra_js_url` (met versie-querystring voor cache-busting).
- Geen aparte HACS-frontend-installatie nodig.
- Vanilla web component (LitElement via HA's eigen `customElements.get("ha-card")`-omgeving), geen build-stap nodig — of met een kleine build als dat netter is; keuze in implementatiestap.

### Config

```yaml
type: custom:energy-contract-card
entry: 3_jaar_zeker        # of device_id
period: month              # day | month | year
show_breakdown: true
show_tariffs: true
show_compare: true          # vergelijking met vorige periode
```

- Visuele editor (`getConfigElement`) met dropdown voor contract en periode.

### Inhoud

- **Groot**: totaalbedrag van de gekozen periode.
- **Verdeling**: stroom / gas / vast (staafje of donut), in HA-themakleuren.
- **Vergelijking**: t.o.v. vorige periode (↑/↓ en %).
- **Verbruik**: kWh normaal/dal en m³ in de periode.
- **Tarieven**: lopende prijzen, met badge als het 1-januari-repair openstaat.
- **Contract**: naam + "nog X dagen" (waarschuwingskleur < 60 dagen).
- Werkt in licht en donker thema (gebruiker gebruikt eigen themes `peter_light` / `peter_dark`; gebruik CSS-variabelen, geen vaste kleuren).
- Goed bruikbaar op tablet (Fully Kiosk) en iPhone; tikken opent more-info van de betreffende sensor.

---

## 10. Acties (services)

| Actie | Doel |
|---|---|
| `energy_contract.import_dsmr_reader` | migratie §8 starten (met dezelfde velden als stap 5) |
| `energy_contract.recalculate` | kosten van een periode opnieuw berekenen uit statistieken + tariefhistorie |
| `energy_contract.reset_period` | handmatig resetten (debug) |

---

## 11. Testen

- `pytest-homeassistant-custom-component`.
- Config flow: alle stappen, validatie van eenheden, negatieve vermindering toegestaan.
- Rekenmodel:
  - prijzen = 0,250034 / 0,234304 / 1,329137 met de testwaarden;
  - `fixed_day` ≈ 0,7563 (365 dagen) en correct in schrikkeljaar;
  - delta's: normaal, `unavailable` ertussen, negatieve delta, absurde sprong;
  - resets dag/maand/jaar, ook na gemiste middernacht;
  - restore na herstart (geen dubbeltelling).
- Import: idempotentie, aansluiting zonder sprong, keuze (a)/(b), API-fouten netjes afgehandeld.
- Card: rendert met ontbrekende entities zonder crash.

---

## 12. Buiten scope (later)

- Teruglevering / salderen (tarief 0,035 €/kWh staat al op het contract) — pas bij zonnepanelen.
- Dynamische tarieven (prijs-entity als bron i.p.v. vaste prijs).
- Enkeltarief (contract kent het, maar wordt niet gebruikt: meter + afrekening zijn normaal/dal).

---

## 13. Afspraken / stijl

- Elke YAML-automation/-voorbeeld: `id:` als **UUID**, ANSI Shadow-banner (`#  `-regels) + `#####` / `# DESCRIPTION` / `#####`.
- In YAML-voorbeelden een lege regel tussen blokken.
- Geen secrets/API-keys in logs, diagnostics of voorbeelden (diagnostics: `async_redact_data`).
- Eerst laten zien wat er verandert, dan pas toepassen.
