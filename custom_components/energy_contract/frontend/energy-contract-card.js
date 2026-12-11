/*
 * energy-contract-card — bundled with the "DSMR Energy/Gas Costs" integration.
 *
 * Overview of one contract: total for today / this month / this year, split into
 * electricity, gas and fixed costs, comparison with the same period last year,
 * a forecast for this month and this year, and monthly bars (this year vs last year).
 * Plain web component, no build step; colours come from the HA theme.
 */

const CARD_VERSION = "0.8.1";
const STATS_REFRESH_MS = 15 * 60 * 1000;
const WARNING_DAYS = 60;
const TOTAL_MONTH_SUFFIX = "_kosten_totaal_deze_maand";

const PERIOD_SUFFIX = { day: "vandaag", month: "deze_maand", year: "dit_jaar" };

const STRINGS = {
  nl: {
    day: "Dag",
    month: "Maand",
    year: "Jaar",
    title_day: "Vandaag",
    title_month: "{month} tot nu toe",
    title_year: "{year} tot nu toe",
    elec: "Stroom",
    gas: "Gas",
    fixed: "Vast",
    vs_last_year: "t.o.v. {label}",
    same_day_last_year: "dezelfde dag vorig jaar",
    forecast_day: "Verwachting vandaag",
    forecast_month: "Verwachting {month}",
    forecast_year: "Verwachting {year}",
    last_year_value: "{label}: {value}",
    per_hour_variable: "Per uur (stroom + gas)",
    per_day: "Per dag",
    per_month: "Per maand",
    today: "vandaag",
    forecast_short: "Verwachting",
    days_left: "nog {days} dagen",
    contract_ended: "contract afgelopen",
    tariffs_due: "Tarieven bijwerken",
    not_found: "Geen contract gevonden voor “{entry}”. Kies een contract in de editor.",
    no_contracts: "Geen contracten van DSMR Energy/Gas Costs gevonden.",
    editor_entry: "Contract",
    editor_period: "Standaardperiode",
    editor_show_breakdown: "Verdeling tonen",
    editor_show_forecast: "Verwachting tonen",
    editor_show_months: "Grafiek tonen",
    editor_show_tariffs: "Tarieven en contract tonen",
    editor_accent_color: "Accentkleur (CSS, optioneel)",
    editor_time_format: "Tijdnotatie",
    time_auto: "Automatisch (HA-profiel)",
    time_24: "24 uur (21:00)",
    time_12: "12 uur (9 PM)",
    editor_elec_color: "Kleur stroom in verdeling (CSS, optioneel)",
    editor_gas_color: "Kleur gas in verdeling (CSS, optioneel)",
    editor_fixed_color: "Kleur vaste kosten in verdeling (CSS, optioneel)",
    card_description: "Kosten, verwachting en maandvergelijking van je energiecontract.",
  },
  en: {
    day: "Day",
    month: "Month",
    year: "Year",
    title_day: "Today",
    title_month: "{month} so far",
    title_year: "{year} so far",
    elec: "Electricity",
    gas: "Gas",
    fixed: "Fixed",
    vs_last_year: "vs {label}",
    same_day_last_year: "same day last year",
    forecast_day: "Forecast today",
    forecast_month: "Forecast {month}",
    forecast_year: "Forecast {year}",
    last_year_value: "{label}: {value}",
    per_hour_variable: "Per hour (electricity + gas)",
    per_day: "Per day",
    per_month: "Per month",
    today: "today",
    forecast_short: "Forecast",
    days_left: "{days} days left",
    contract_ended: "contract ended",
    tariffs_due: "Update tariffs",
    not_found: "No contract found for “{entry}”. Pick a contract in the editor.",
    no_contracts: "No DSMR Energy/Gas Costs contracts found.",
    editor_entry: "Contract",
    editor_period: "Default period",
    editor_show_breakdown: "Show breakdown",
    editor_show_forecast: "Show forecast",
    editor_show_months: "Show chart",
    editor_show_tariffs: "Show tariffs and contract",
    editor_accent_color: "Accent colour (CSS, optional)",
    editor_time_format: "Time format",
    time_auto: "Automatic (HA profile)",
    time_24: "24 hours (21:00)",
    time_12: "12 hours (9 PM)",
    editor_elec_color: "Electricity colour in breakdown (CSS, optional)",
    editor_gas_color: "Gas colour in breakdown (CSS, optional)",
    editor_fixed_color: "Fixed costs colour in breakdown (CSS, optional)",
    card_description: "Costs, forecast and monthly comparison of your energy contract.",
  },
};

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function lang(hass) {
  const code = (hass?.locale?.language || hass?.language || "en").split("-")[0];
  return STRINGS[code] ? code : "en";
}

function t(hass, key, vars = {}) {
  let text = STRINGS[lang(hass)][key] ?? STRINGS.en[key] ?? key;
  for (const [name, value] of Object.entries(vars)) text = text.replace(`{${name}}`, value);
  return text;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

// A user colour option: any CSS colour, or [r, g, b]. Returns an escaped CSS value or null.
function cssColor(value) {
  if (Array.isArray(value) && value.length === 3) value = `rgb(${value.map(Number).join(", ")})`;
  if (typeof value !== "string" || !value.trim()) return null;
  value = value.trim();
  if (window.CSS?.supports && !CSS.supports("color", value)) return null;
  return esc(value);
}

// Optional accent_color, plus extra CSS variables ({ "--name": colour option }).
// Returns a style attribute for ha-card.
function accentStyle(config, extra = {}) {
  const vars = { "--ec-accent": config?.accent_color, ...extra };
  const style = Object.entries(vars)
    .map(([name, option]) => [name, cssColor(option)])
    .filter(([, value]) => value)
    .map(([name, value]) => `${name}: ${value}`)
    .join("; ");
  return style ? ` style="${style}"` : "";
}

// Own colours for the two series of a card (instead of the accent). ``kind`` picks the
// editor labels: "period" (compare, trend) or "tariff" (archive: normal / low).
function seriesColorSchema(kind) {
  return ["one", "two"].map((n) => ({ name: `color_${n}`, labelKey: `editor_color_${n}_${kind}`, selector: { text: {} } }));
}

const ACCENT_SCHEMA = { name: "accent_color", selector: { text: {} } };

// time_format: "auto" (the setting in the HA user profile), "24" or "12" (AM/PM).
function use12h(hass, config) {
  const choice = String(config?.time_format ?? "auto");
  if (choice === "12") return true;
  if (choice === "24") return false;
  const profile = hass?.locale?.time_format;
  if (profile === "12") return true;
  if (profile === "24") return false;
  const loc = profile === "system" ? undefined : locale(hass);
  return new Intl.DateTimeFormat(loc, { hour: "numeric" }).resolvedOptions().hour12 === true;
}

// A whole hour: "21:00" / "9 PM"; compact for axis ticks: "21" / "9p".
function hourText(hass, config, hour, compact = false) {
  const h = ((hour % 24) + 24) % 24;
  if (use12h(hass, config)) {
    const n = h % 12 || 12;
    return compact ? `${n}${h < 12 ? "a" : "p"}` : `${n} ${h < 12 ? "AM" : "PM"}`;
  }
  return compact ? String(h) : `${String(h).padStart(2, "0")}:00`;
}

function hourRange(hass, config, hour) {
  return `${hourText(hass, config, hour)} – ${hourText(hass, config, hour + 1)}`;
}

function timeFormat(hass, config, options) {
  return new Intl.DateTimeFormat(locale(hass), { ...options, hour12: use12h(hass, config) });
}

function timeSchema(hass) {
  return {
    name: "time_format",
    selector: {
      select: {
        mode: "dropdown",
        options: ["auto", "24", "12"].map((value) => ({ value, label: t(hass, `time_${value}`) })),
      },
    },
  };
}

function locale(hass) {
  return hass?.locale?.language || hass?.language || "nl";
}

function money(hass, value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(value)) return "–";
  return new Intl.NumberFormat(locale(hass), {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

function number(hass, value, digits) {
  return new Intl.NumberFormat(locale(hass), { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
}

function monthName(hass, monthIndex, style = "long") {
  return new Intl.DateTimeFormat(locale(hass), { month: style }).format(new Date(2000, monthIndex, 1));
}

function dayKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function addDays(date, days) {
  const d = new Date(date);
  d.setDate(d.getDate() + days);
  return d;
}

function startOfDay(date) {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

function daysInMonth(year, month) {
  return new Date(year, month + 1, 0).getDate();
}

function rowStart(row) {
  return new Date(typeof row.start === "number" ? row.start : Date.parse(row.start));
}

// Round axis steps (1, 2, 2.5 or 5 × 10^n) with about four gridlines.
function niceTicks(max) {
  if (!(max > 0)) return [0, 1];
  const raw = max / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * power).find((v) => v >= raw);
  const ticks = [];
  for (let v = 0; v < max + step * 0.999; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return ticks;
}

function stateNumber(hass, entityId) {
  const state = hass?.states?.[entityId];
  if (!state) return null;
  const value = parseFloat(state.state);
  return Number.isFinite(value) ? value : null;
}

function findContracts(hass) {
  if (!hass?.states) return [];
  return Object.keys(hass.states)
    .filter((id) => id.startsWith("sensor.") && id.endsWith(TOTAL_MONTH_SUFFIX))
    .filter((id) => {
      const entry = hass.entities?.[id];
      return !entry || !entry.platform || entry.platform === "energy_contract";
    })
    .map((id) => id.slice("sensor.".length, -TOTAL_MONTH_SUFFIX.length))
    .sort();
}

function contractLabel(hass, prefix) {
  const entry = hass?.entities?.[`sensor.${prefix}${TOTAL_MONTH_SUFFIX}`];
  const device = entry?.device_id ? hass.devices?.[entry.device_id] : undefined;
  return device?.name_by_user || device?.name || prefix.replace(/_/g, " ");
}

// ---------------------------------------------------------------------------
// Card
// ---------------------------------------------------------------------------

class EnergyContractCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("energy-contract-card-editor");
  }

  static getStubConfig(hass) {
    return { entry: findContracts(hass)[0] || "", period: "month" };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._stats = null;
    this._statsFor = null;
    this._statsAt = 0;
    this._fetching = false;
    this._tariffsDue = false;
    this._signature = "";
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = {
      period: "month",
      show_breakdown: true,
      show_forecast: true,
      show_months: true,
      show_tariffs: true,
      ...config,
    };
    this._period = PERIOD_SUFFIX[this._config.period] ? this._config.period : "month";
    this._signature = "";
    this._statsFor = null;
    if (this._hass) this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  connectedCallback() {
    this._timer = setInterval(() => this._loadStats(true), STATS_REFRESH_MS);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  get _prefix() {
    return this._config?.entry || findContracts(this._hass)[0] || "";
  }

  _eid(suffix, domain = "sensor") {
    return `${domain}.${this._prefix}_${suffix}`;
  }

  _update() {
    if (!this._config || !this._hass) return;
    if (this._statsFor !== this._prefix) this._loadStats(false);
    const ids = [];
    for (const kind of ["stroom", "gas", "vast", "totaal"]) {
      for (const p of Object.values(PERIOD_SUFFIX)) ids.push(this._eid(`kosten_${kind}_${p}`));
    }
    ids.push(
      this._eid("prijs_stroom_normaal"),
      this._eid("prijs_stroom_dal"),
      this._eid("prijs_gas"),
      this._eid("vaste_kosten_per_dag"),
      this._eid("contract_dagen_resterend"),
      this._eid("contract_loopt_af", "binary_sensor"),
    );
    const signature = [this._period, this._statsAt, this._tariffsDue, lang(this._hass), ...ids.map((id) => this._hass.states[id]?.state)].join("|");
    if (signature === this._signature) return;
    this._signature = signature;
    this._render();
  }

  async _loadStats(force) {
    const prefix = this._prefix;
    if (!this._hass || !prefix || this._fetching) return;
    if (!force && this._statsFor === prefix) return;
    this._fetching = true;
    this._statsFor = prefix;
    try {
      this._stats = await this._fetchStats(prefix);
    } catch (err) {
      // Statistics are optional: the card still shows the live sensor values.
      console.warn("energy-contract-card: could not load statistics", err);
      this._stats = null;
    }
    this._tariffsDue = await this._checkTariffRepair();
    this._fetching = false;
    this._statsAt = Date.now();
    this._update();
  }

  async _fetchStats(prefix) {
    const now = new Date();
    const year = now.getFullYear();
    const total = `sensor.${prefix}_kosten_totaal_vandaag`;
    const elec = `sensor.${prefix}_kosten_stroom_vandaag`;
    const gas = `sensor.${prefix}_kosten_gas_vandaag`;
    // Meters behind the contract: the meter's own statistics ("source") plus the
    // consumption history imported from DSMR Reader ("history"); they don't overlap.
    const meter = (suffix) => {
      const attributes = this._hass.states[`sensor.${prefix}_${suffix}`]?.attributes || {};
      return [attributes.source, attributes.history].filter(Boolean);
    };
    const meters = {
      kwh: [...meter("prijs_stroom_normaal"), ...meter("prijs_stroom_dal")],
      m3: meter("prijs_gas"),
    };
    const meterIds = [...meters.kwh, ...meters.m3];
    const sameDayLastYear = new Date(year - 1, now.getMonth(), now.getDate());
    const ws = (start, end, ids, period) =>
      this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        statistic_ids: ids,
        period,
        types: ["change"],
      });

    const [months, days, hours, hoursToday] = await Promise.all([
      ws(new Date(year - 1, 0, 1), now, [total, ...meterIds], "month"),
      ws(addDays(sameDayLastYear, -32), now, [total, elec, gas, ...meterIds], "day"),
      ws(sameDayLastYear, addDays(sameDayLastYear, 1), [total, elec, gas, ...meterIds], "hour"),
      ws(startOfDay(now), now, [elec, gas, ...meterIds], "hour"),
    ]);

    // Sum several statistics into one series keyed by bucket.
    const collect = (result, ids, keyOf) => {
      const map = new Map();
      for (const id of ids) {
        for (const row of result[id] || []) {
          const key = keyOf(rowStart(row));
          map.set(key, (map.get(key) || 0) + (row.change ?? 0));
        }
      }
      return map;
    };
    const monthKey = (date) => `${date.getFullYear()}-${date.getMonth()}`;
    const hourKey = (date) => date.getHours();
    const toMonthly = (map) => {
      const out = { [year - 1]: Array(12).fill(null), [year]: Array(12).fill(null) };
      for (const [key, value] of map) {
        const [y, m] = key.split("-").map(Number);
        if (out[y]) out[y][m] = value;
      }
      return out;
    };
    const toHours = (map) => Array.from({ length: 24 }, (_, h) => (map.has(h) ? map.get(h) : null));
    const lastYearHours = collect(hours, [total], hourKey);

    return {
      year,
      monthly: toMonthly(collect(months, [total], monthKey)),
      total: collect(days, [total], dayKey),
      elec: collect(days, [elec], dayKey),
      gas: collect(days, [gas], dayKey),
      hourly: [...lastYearHours].map(([hour, change]) => ({ hour, change })),
      // Electricity + gas only: fixed costs are booked at 00:00 and would dwarf the other hours.
      hourlyVariable: toHours(collect(hours, [elec, gas], hourKey)),
      hourlyVariableToday: toHours(collect(hoursToday, [elec, gas], hourKey)),
      usage: {
        monthly: { kwh: toMonthly(collect(months, meters.kwh, monthKey)), m3: toMonthly(collect(months, meters.m3, monthKey)) },
        daily: { kwh: collect(days, meters.kwh, dayKey), m3: collect(days, meters.m3, dayKey) },
        hourLast: { kwh: toHours(collect(hours, meters.kwh, hourKey)), m3: toHours(collect(hours, meters.m3, hourKey)) },
        hourToday: {
          kwh: toHours(collect(hoursToday, meters.kwh, hourKey)),
          m3: toHours(collect(hoursToday, meters.m3, hourKey)),
        },
      },
    };
  }

  async _checkTariffRepair() {
    try {
      const result = await this._hass.callWS({ type: "repairs/list_issues" });
      return (result.issues || []).some(
        (issue) => issue.domain === "energy_contract" && issue.issue_id.startsWith("tariff_update_") && !issue.ignored,
      );
    } catch (_err) {
      return false; // non-admin users cannot list repairs
    }
  }

  // --- calculations -------------------------------------------------------

  _comparison(current) {
    const s = this._stats;
    if (!s || current === null) return null;
    const now = new Date();
    const y = now.getFullYear() - 1;
    const m = now.getMonth();
    const d = now.getDate();
    const hoursToday = s.hourly.filter((h) => h.hour <= now.getHours()).reduce((a, h) => a + h.change, 0);
    let previous = hoursToday;
    let available = s.hourly.length > 0;
    let label;
    if (this._period === "day") {
      label = t(this._hass, "same_day_last_year");
    } else {
      for (let day = 1; day < d; day++) {
        const key = dayKey(new Date(y, m, day));
        if (s.total.has(key)) {
          previous += s.total.get(key);
          available = true;
        }
      }
      if (this._period === "year") {
        for (let month = 0; month < m; month++) {
          if (s.monthly[y][month] !== null) {
            previous += s.monthly[y][month];
            available = true;
          }
        }
        label = String(y);
      } else {
        label = `${monthName(this._hass, m, "short")} ${y}`;
      }
    }
    if (!available || previous <= 0) return null;
    return { pct: ((current - previous) / previous) * 100, label };
  }

  _variable(key) {
    const s = this._stats;
    if (!s.elec.has(key) && !s.gas.has(key)) return null;
    return (s.elec.get(key) || 0) + (s.gas.get(key) || 0);
  }

  _forecast() {
    const s = this._stats;
    const hass = this._hass;
    const fixedDay = stateNumber(hass, this._eid("vaste_kosten_per_dag")) || 0;
    const monthNow = stateNumber(hass, this._eid("kosten_totaal_deze_maand"));
    const yearNow = stateNumber(hass, this._eid("kosten_totaal_dit_jaar"));
    if (!s || monthNow === null || yearNow === null) return null;

    const now = new Date();
    const today = startOfDay(now);
    const y = now.getFullYear();
    const lastYear = (date) => dayKey(new Date(date.getFullYear() - 1, date.getMonth(), date.getDate()));

    // How much cheaper/more expensive the last 30 days were compared with last year.
    let thisYear30 = 0;
    let lastYear30 = 0;
    const recent = [];
    for (let i = 1; i <= 30; i++) {
      const date = addDays(today, -i);
      const current = this._variable(dayKey(date));
      const previous = this._variable(lastYear(date));
      if (current !== null && i <= 14) recent.push(current);
      if (current !== null && previous !== null) {
        thisYear30 += current;
        lastYear30 += previous;
      }
    }
    const ratio = thisYear30 > 0 && lastYear30 > 0 ? Math.min(3, Math.max(0.3, thisYear30 / lastYear30)) : 1;
    const avgRecent = recent.length ? recent.reduce((a, v) => a + v, 0) / recent.length : 0;

    const todaySoFar =
      (stateNumber(hass, this._eid("kosten_stroom_vandaag")) || 0) + (stateNumber(hass, this._eid("kosten_gas_vandaag")) || 0);
    const fractionLeft = 1 - (now - today) / 86400000;

    const variableUntil = (end) => {
      let total = 0;
      let known = 0;
      let count = 0;
      for (let date = addDays(today, 1); date <= end; date = addDays(date, 1)) {
        count++;
        const previous = this._variable(lastYear(date));
        if (previous !== null) {
          total += previous * ratio;
          known++;
        }
      }
      const previousToday = this._variable(lastYear(today));
      const restToday =
        previousToday !== null ? Math.max(0, previousToday * ratio - todaySoFar) : avgRecent * fractionLeft;
      if (count && known < count / 2) return { variable: avgRecent * count + avgRecent * fractionLeft, days: count };
      return { variable: total + restToday, days: count };
    };

    const monthEnd = new Date(y, now.getMonth(), daysInMonth(y, now.getMonth()));
    const yearEnd = new Date(y, 11, 31);
    const month = variableUntil(monthEnd);
    const year = variableUntil(yearEnd);
    const todayRest = variableUntil(today);
    const dayNow = stateNumber(hass, this._eid("kosten_totaal_vandaag")) || 0;
    const lastMonth = s.monthly[y - 1][now.getMonth()];
    const lastYearTotal = s.monthly[y - 1].some((v) => v !== null) ? s.monthly[y - 1].reduce((a, v) => a + (v || 0), 0) : null;
    const lastDay = s.hourly.length ? s.hourly.reduce((a, h) => a + h.change, 0) : null;
    return {
      day: dayNow + todayRest.variable,
      month: monthNow + month.variable + month.days * fixedDay,
      year: yearNow + year.variable + year.days * fixedDay,
      lastDay,
      lastMonth,
      lastYearTotal,
    };
  }

  // --- rendering ------------------------------------------------------------

  _moreInfo(entityId) {
    const event = new Event("hass-more-info", { bubbles: true, composed: true });
    event.detail = { entityId };
    this.dispatchEvent(event);
  }

  _render() {
    const hass = this._hass;
    const c = this._config;
    const prefix = this._prefix;
    const p = PERIOD_SUFFIX[this._period];
    const totalId = this._eid(`kosten_totaal_${p}`);

    if (!prefix || !hass.states[this._eid("kosten_totaal_deze_maand")]) {
      const message = prefix ? t(hass, "not_found", { entry: esc(prefix) }) : t(hass, "no_contracts");
      this.shadowRoot.innerHTML = `${STYLE}<ha-card${accentStyle(c)}><div class="content"><div class="notice">${message}</div></div></ha-card>`;
      return;
    }

    const now = new Date();
    const total = stateNumber(hass, totalId);
    const parts = [
      { key: "elec", id: this._eid(`kosten_stroom_${p}`), color: cssColor(c.elec_color) || "var(--energy-grid-consumption-color, #488fc2)" },
      { key: "gas", id: this._eid(`kosten_gas_${p}`), color: cssColor(c.gas_color) || "var(--energy-gas-color, #8e021b)" },
      { key: "fixed", id: this._eid(`kosten_vast_${p}`), color: cssColor(c.fixed_color) || "var(--secondary-text-color, #727272)" },
    ].map((part) => ({ ...part, value: stateNumber(hass, part.id) || 0 }));
    const partsSum = parts.reduce((a, part) => a + part.value, 0);

    const title =
      this._period === "day"
        ? t(hass, "title_day")
        : this._period === "month"
          ? t(hass, "title_month", { month: monthName(hass, now.getMonth()) })
          : t(hass, "title_year", { year: now.getFullYear() });

    const compare = this._comparison(total);
    const compareHtml = compare
      ? `<span class="compare ${compare.pct <= 0 ? "down" : "up"}">
          <ha-icon icon="${compare.pct <= 0 ? "mdi:arrow-bottom-right" : "mdi:arrow-top-right"}"></ha-icon>
          ${number(hass, Math.abs(compare.pct), 0)}% ${esc(t(hass, "vs_last_year", { label: compare.label }))}
        </span>`
      : "";

    const tabs = ["day", "month", "year"]
      .map((period) => `<button class="tab ${period === this._period ? "active" : ""}" data-period="${period}">${t(hass, period)}</button>`)
      .join("");

    let html = `${STYLE}<ha-card${accentStyle(c)}><div class="content">
      <div class="header">
        <span class="name"><ha-icon icon="mdi:lightning-bolt"></ha-icon>${esc(contractLabel(hass, prefix))}</span>
        <span class="tabs">${tabs}</span>
      </div>
      <div class="label">${esc(title)}</div>
      <div class="total-row">
        <span class="total clickable" data-entity="${totalId}">${money(hass, total)}</span>
        ${compareHtml}
      </div>`;

    if (c.show_breakdown) {
      const bar = parts
        .filter((part) => part.value > 0 && partsSum > 0)
        .map((part) => `<div style="width:${(part.value / partsSum) * 100}%;background:${part.color}"></div>`)
        .join("");
      const legend = parts
        .map(
          (part) => `<span class="legend-item clickable" data-entity="${part.id}">
            <span class="dot" style="background:${part.color}"></span>${t(hass, part.key)} ${money(hass, part.value)}</span>`,
        )
        .join("");
      html += `<div class="bar">${bar}</div><div class="legend">${legend}</div>`;
    }

    const forecast = c.show_forecast || c.show_months ? this._forecast() : null;

    if (c.show_forecast && forecast) {
      const y = now.getFullYear();
      const m = now.getMonth();
      const tile = {
        day: [t(hass, "forecast_day"), forecast.day, 2, t(hass, "same_day_last_year"), forecast.lastDay],
        month: [t(hass, "forecast_month", { month: monthName(hass, m) }), forecast.month, 0, `${monthName(hass, m, "short")} ${y - 1}`, forecast.lastMonth],
        year: [t(hass, "forecast_year", { year: y }), forecast.year, 0, String(y - 1), forecast.lastYearTotal],
      }[this._period];
      const [label, value, digits, previousLabel, previous] = tile;
      const sub =
        previous !== null && previous !== undefined
          ? `<div class="tile-sub">${esc(t(hass, "last_year_value", { label: previousLabel, value: money(hass, previous, digits) }))}</div>`
          : "";
      html += `<div class="tile">
          <div class="tile-label">${esc(label)}</div>
          <div class="tile-value">≈&nbsp;${money(hass, value, digits)}</div>${sub}
        </div>`;
    }

    if (c.show_months && this._stats) {
      html += this._periodChart(forecast);
    }

    if (c.show_tariffs) {
      html += this._footer();
    }

    html += `</div></ha-card>`;
    this.shadowRoot.innerHTML = html;

    this.shadowRoot.querySelectorAll(".tab").forEach((el) =>
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        this._period = el.dataset.period;
        this._hoverIndex = null;
        this._update();
      }),
    );
    this.shadowRoot.querySelectorAll(".clickable").forEach((el) =>
      el.addEventListener("click", () => this._moreInfo(el.dataset.entity)),
    );
    this._bindTooltip();
  }

  _periodChart(forecast) {
    const hass = this._hass;
    const s = this._stats;
    const u = s.usage;
    const now = new Date();
    const y = now.getFullYear();
    const m = now.getMonth();
    const d = now.getDate();
    const shortDate = (year, month, day) => `${day} ${monthName(hass, month, "short")} ${year}`;
    const fromMap = (map, keys) => keys.map((key) => (key !== null && map.has(key) ? map.get(key) : null));

    if (this._period === "day") {
      const current = s.hourlyVariableToday.slice();
      const counted = current.reduce((a, v) => a + (v || 0), 0);
      const elecNow = stateNumber(hass, this._eid("kosten_stroom_vandaag"));
      const gasNow = stateNumber(hass, this._eid("kosten_gas_vandaag"));
      if (elecNow !== null || gasNow !== null) {
        current[now.getHours()] = Math.max(0, (elecNow || 0) + (gasNow || 0) - counted);
      }
      return this._chart({
        head: t(hass, "per_hour_variable"),
        legendCur: t(hass, "today"),
        legendPrev: shortDate(y - 1, m, d),
        current,
        previous: s.hourlyVariable,
        usageCur: u.hourToday,
        usagePrev: u.hourLast,
        label: (i) => (i % 3 === 0 ? hourText(hass, this._config, i, true) : ""),
        tipTitle: (i) => hourRange(hass, this._config, i),
      });
    }

    if (this._period === "month") {
      const n = daysInMonth(y, m);
      const keysCur = Array.from({ length: n }, (_, i) => dayKey(new Date(y, m, i + 1)));
      const keysPrev = Array.from({ length: n }, (_, i) => (i < daysInMonth(y - 1, m) ? dayKey(new Date(y - 1, m, i + 1)) : null));
      const current = fromMap(s.total, keysCur).map((v, i) => (i < d - 1 ? v : null));
      const dayNow = stateNumber(hass, this._eid("kosten_totaal_vandaag"));
      if (dayNow !== null) current[d - 1] = dayNow;
      return this._chart({
        head: t(hass, "per_day"),
        legendCur: `${monthName(hass, m, "short")} ${y}`,
        legendPrev: `${monthName(hass, m, "short")} ${y - 1}`,
        current,
        previous: fromMap(s.total, keysPrev),
        usageCur: { kwh: fromMap(u.daily.kwh, keysCur), m3: fromMap(u.daily.m3, keysCur) },
        usagePrev: { kwh: fromMap(u.daily.kwh, keysPrev), m3: fromMap(u.daily.m3, keysPrev) },
        projectedIndex: d - 1,
        projected: forecast ? forecast.day : null,
        label: (i) => ([0, 4, 9, 14, 19, 24, 29].includes(i) ? String(i + 1) : ""),
        tipTitle: (i) => `${i + 1} ${monthName(hass, m)}`,
      });
    }

    const current = s.monthly[y] ? s.monthly[y].slice() : Array(12).fill(null);
    const monthNow = stateNumber(hass, this._eid("kosten_totaal_deze_maand"));
    if (monthNow !== null) current[m] = monthNow;
    const empty = Array(12).fill(null);
    return this._chart({
      head: t(hass, "per_month"),
      legendCur: String(y),
      legendPrev: String(y - 1),
      current,
      previous: s.monthly[y - 1] || empty,
      usageCur: { kwh: u.monthly.kwh[y] || empty, m3: u.monthly.m3[y] || empty },
      usagePrev: { kwh: u.monthly.kwh[y - 1] || empty, m3: u.monthly.m3[y - 1] || empty },
      projectedIndex: m,
      projected: forecast ? forecast.month : null,
      label: (i) => monthName(hass, i, "narrow"),
      tipTitle: (i) => monthName(hass, i),
    });
  }

  _chart({ head, legendCur, legendPrev, current, previous, usageCur, usagePrev, projectedIndex = null, projected = null, label, tipTitle }) {
    const hass = this._hass;
    const n = current.length;
    const values = [...current, ...previous, projected].filter((v) => v !== null && v !== undefined);
    const ticks = niceTicks(Math.max(0, ...values));
    const max = ticks[ticks.length - 1];
    const height = 100;
    const left = 36;
    const width = 360;
    const plot = width - left;
    const scale = (v) => Math.max(0, (v / max) * height);
    const col = plot / n;
    const bar = Math.max(1.5, col * 0.38);
    const gap = Math.max(0.5, col * 0.04);
    const tickDigits = max < 5 ? 2 : 0;

    let grid = "";
    for (const tick of ticks) {
      const ty = height - scale(tick);
      grid += `<line class="grid" x1="${left}" x2="${width}" y1="${ty}" y2="${ty}"></line>`;
      grid += `<text class="axis" x="${left - 4}" y="${ty + 3}" text-anchor="end">${esc(money(hass, tick, tickDigits))}</text>`;
    }

    let bars = "";
    let hits = "";
    for (let i = 0; i < n; i++) {
      const x0 = left + i * col;
      const x = x0 + (col - 2 * bar - gap) / 2;
      const prev = previous[i];
      const cur = current[i];
      if (prev !== null && prev !== undefined) {
        bars += `<rect class="bar-prev" x="${x}" y="${height - scale(prev)}" width="${bar}" height="${scale(prev)}" rx="1.5"></rect>`;
      }
      const xc = x + bar + gap;
      if (i === projectedIndex && projected !== null && cur !== null && projected > cur) {
        bars += `<rect class="bar-forecast" x="${xc + 0.5}" y="${height - scale(projected)}" width="${Math.max(0.5, bar - 1)}" height="${scale(projected) - scale(cur)}" rx="1.5"></rect>`;
      }
      if (cur !== null && cur !== undefined) {
        bars += `<rect class="bar-cur" x="${xc}" y="${height - scale(cur)}" width="${bar}" height="${scale(cur)}" rx="1.5"></rect>`;
      }
      const text = label(i);
      if (text) bars += `<text x="${x0 + col / 2}" y="${height + 14}" text-anchor="middle">${esc(text)}</text>`;
      hits += `<rect class="hit" data-i="${i}" x="${x0}" y="0" width="${col}" height="${height}"></rect>`;
    }

    // Tooltip content per column: costs plus kWh / m³ for this year and last year.
    const line = (legend, cost, kwh, m3, cls) => {
      const parts = [];
      if (cost !== null && cost !== undefined) parts.push(money(hass, cost));
      if (kwh !== null && kwh !== undefined) parts.push(`${number(hass, kwh, kwh < 10 ? 2 : 0)} kWh`);
      if (m3 !== null && m3 !== undefined) parts.push(`${number(hass, m3, m3 < 10 ? 2 : 0)} m³`);
      return `<div class="tip-row"><span class="dot ${cls}"></span><span class="tip-legend">${esc(legend)}</span>${esc(parts.join(" · ") || "–")}</div>`;
    };
    this._tips = Array.from({ length: n }, (_, i) => {
      const forecastLine =
        i === projectedIndex && projected !== null
          ? `<div class="tip-row tip-muted">${esc(t(hass, "forecast_short"))} ≈&nbsp;${money(hass, projected)}</div>`
          : "";
      return `<div class="tip-title">${esc(tipTitle(i))}</div>
        ${line(legendCur, current[i], usageCur.kwh[i], usageCur.m3[i], "cur")}
        ${line(legendPrev, previous[i], usagePrev.kwh[i], usagePrev.m3[i], "prev")}${forecastLine}`;
    });
    this._tipColumns = { n, left, width };

    return `<div class="chart-head">${esc(head)}
        <span class="dot cur"></span>${esc(legendCur)}<span class="dot prev"></span>${esc(legendPrev)}</div>
      <div class="chart-wrap">
        <svg class="chart" viewBox="0 -8 ${width} ${height + 28}" role="img" aria-label="${esc(head)}">${grid}${bars}${hits}</svg>
        <div class="tip" hidden></div>
      </div>`;
  }

  _bindTooltip() {
    const wrap = this.shadowRoot.querySelector(".chart-wrap");
    if (!wrap || !this._tips) return;
    const tip = wrap.querySelector(".tip");
    const hits = wrap.querySelectorAll(".hit");
    const show = (i) => {
      if (i === null || i === undefined || i >= this._tips.length) return hide();
      this._hoverIndex = i;
      hits.forEach((el) => el.classList.toggle("active", Number(el.dataset.i) === i));
      tip.innerHTML = this._tips[i];
      tip.hidden = false;
      const { n, left, width } = this._tipColumns;
      const center = ((left + ((width - left) / n) * (i + 0.5)) / width) * wrap.clientWidth;
      const tipWidth = tip.offsetWidth;
      tip.style.left = `${Math.min(Math.max(0, center - tipWidth / 2), wrap.clientWidth - tipWidth)}px`;
    };
    const hide = () => {
      this._hoverIndex = null;
      hits.forEach((el) => el.classList.remove("active"));
      tip.hidden = true;
    };
    hits.forEach((el) => {
      const i = Number(el.dataset.i);
      el.addEventListener("pointerenter", (ev) => ev.pointerType === "mouse" && show(i));
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (this._hoverIndex === i && ev.pointerType !== "mouse") hide();
        else show(i);
      });
    });
    wrap.addEventListener("pointerleave", (ev) => ev.pointerType === "mouse" && hide());
    if (this._hoverIndex !== null && this._hoverIndex !== undefined) show(this._hoverIndex);
  }

  _footer() {
    const hass = this._hass;
    const normal = stateNumber(hass, this._eid("prijs_stroom_normaal"));
    const low = stateNumber(hass, this._eid("prijs_stroom_dal"));
    const gas = stateNumber(hass, this._eid("prijs_gas"));
    const daysId = this._eid("contract_dagen_resterend");
    const days = stateNumber(hass, daysId);
    const expiring = hass.states[this._eid("contract_loopt_af", "binary_sensor")]?.state === "on";
    const price = (value, digits = 4) => (value === null ? "–" : money(hass, value, digits));

    const tariffs = `<span class="clickable" data-entity="${this._eid("prijs_stroom_normaal")}">${t(hass, "elec")} ${price(normal)} / ${price(low)}</span>
      · <span class="clickable" data-entity="${this._eid("prijs_gas")}">${t(hass, "gas")} ${price(gas)}</span>`;
    const badge = this._tariffsDue ? `<span class="badge">${t(hass, "tariffs_due")}</span>` : "";
    let contract = "";
    if (days !== null) {
      const text = days > 0 ? t(hass, "days_left", { days: number(hass, days, 0) }) : t(hass, "contract_ended");
      contract = `<span class="clickable ${expiring || days < WARNING_DAYS ? "warning" : ""}" data-entity="${daysId}">${text}</span>`;
    }
    return `<div class="footer"><span>${tariffs} ${badge}</span>${contract}</div>`;
  }
}

const STYLE = `<style>
  ha-card { overflow: hidden; --accent: var(--ec-accent, var(--primary-color)); --chart: var(--ec-accent, var(--energy-grid-consumption-color, #488fc2)); }
  ha-card[style*="--ec-accent"] {
    background-image: radial-gradient(560px 340px at 100% 0%, color-mix(in srgb, var(--ec-accent) 14%, transparent), transparent 70%);
  }
  .content { padding: 16px; color: var(--primary-text-color); }
  .notice { color: var(--secondary-text-color); font-size: 14px; }
  .header { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .name { display: flex; align-items: center; gap: 6px; font-size: 14px; color: var(--secondary-text-color); min-width: 0; }
  .name ha-icon { --mdc-icon-size: 18px; }
  .tabs { display: flex; gap: 2px; flex-shrink: 0; }
  .tab { font: inherit; font-size: 12px; border: none; background: none; color: var(--secondary-text-color);
    padding: 4px 10px; border-radius: 12px; cursor: pointer; }
  .tab.active { background: color-mix(in srgb, var(--accent) 15%, transparent); color: var(--accent); }
  .label { margin-top: 12px; font-size: 13px; color: var(--secondary-text-color); }
  .total-row { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; }
  .total { font-size: 32px; font-weight: 500; line-height: 1.3; }
  .compare { display: inline-flex; align-items: center; gap: 2px; font-size: 13px; }
  .compare ha-icon { --mdc-icon-size: 16px; }
  .compare.down { color: var(--success-color, #43a047); }
  .compare.up { color: var(--error-color, #db4437); }
  .bar { display: flex; height: 10px; border-radius: 5px; overflow: hidden; margin: 12px 0 6px;
    background: var(--divider-color); }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; color: var(--secondary-text-color); }
  .legend-item { display: inline-flex; align-items: center; gap: 5px; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin: 0 4px 0 10px; }
  .legend .dot { margin: 0; }
  .dot.cur { background: var(--chart); }
  .dot.prev { background: var(--chart); opacity: 0.35; }
  .tile { background: var(--secondary-background-color); border-radius: 8px; padding: 10px 12px; margin: 14px 0; }
  .tile-label { font-size: 12px; color: var(--secondary-text-color); }
  .tile-value { font-size: 20px; font-weight: 500; }
  .tile-sub { font-size: 11px; color: var(--secondary-text-color); }
  .chart-head { font-size: 12px; color: var(--secondary-text-color); margin: 14px 0 4px; display: flex; align-items: center; }
  .chart-wrap { position: relative; }
  .chart { width: 100%; height: auto; display: block; touch-action: pan-y; }
  .chart .grid { stroke: var(--divider-color); stroke-width: 0.5; }
  .chart .axis { font-size: 9px; }
  .chart .hit { fill: transparent; cursor: pointer; }
  .chart .hit.active { fill: var(--primary-text-color); fill-opacity: 0.06; }
  .tip { position: absolute; bottom: calc(100% + 4px); z-index: 2; pointer-events: none; white-space: nowrap;
    background: var(--card-background-color, var(--ha-card-background, #fff)); color: var(--primary-text-color);
    border: 1px solid var(--divider-color); border-radius: 8px; padding: 6px 10px; font-size: 12px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15); }
  .tip[hidden] { display: none; }
  .tip-title { font-weight: 500; margin-bottom: 2px; }
  .tip-row { display: flex; align-items: center; gap: 4px; color: var(--secondary-text-color); }
  .tip-row .dot { margin: 0 2px 0 0; }
  .tip-legend { min-width: 52px; }
  .tip-muted { font-style: italic; }
  .chart text { font-size: 10px; fill: var(--secondary-text-color); }
  .bar-cur { fill: var(--chart); }
  .bar-prev { fill: var(--chart); fill-opacity: 0.35; }
  .bar-forecast { fill: none; stroke: var(--chart); stroke-dasharray: 3 2; stroke-width: 1; }
  .footer { border-top: 1px solid var(--divider-color); margin-top: 12px; padding-top: 10px; display: flex;
    justify-content: space-between; flex-wrap: wrap; gap: 4px 12px; font-size: 12px; color: var(--secondary-text-color); }
  .warning { color: var(--warning-color, #ffa600); font-weight: 500; }
  .badge { margin-left: 6px; padding: 1px 8px; border-radius: 10px; font-size: 11px;
    background: var(--warning-color, #ffa600); color: var(--text-primary-color, #fff); }
  .clickable { cursor: pointer; }
</style>`;

// ---------------------------------------------------------------------------
// Visual editor
// ---------------------------------------------------------------------------

class EnergyContractCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (schema) => t(this._hass, schema.labelKey || `editor_${schema.name}`);
      this._form.addEventListener("value-changed", (ev) => {
        const event = new Event("config-changed", { bubbles: true, composed: true });
        event.detail = { config: { ...this._config, ...ev.detail.value } };
        this.dispatchEvent(event);
      });
      this.appendChild(this._form);
    }
    const hass = this._hass;
    this._form.hass = hass;
    this._form.schema = [
      {
        name: "entry",
        selector: {
          select: {
            mode: "dropdown",
            options: findContracts(hass).map((prefix) => ({ value: prefix, label: contractLabel(hass, prefix) })),
          },
        },
      },
      {
        name: "period",
        selector: {
          select: {
            mode: "dropdown",
            options: ["day", "month", "year"].map((period) => ({ value: period, label: t(hass, period) })),
          },
        },
      },
      { name: "show_breakdown", selector: { boolean: {} } },
      { name: "show_forecast", selector: { boolean: {} } },
      { name: "show_months", selector: { boolean: {} } },
      { name: "show_tariffs", selector: { boolean: {} } },
      ACCENT_SCHEMA,
      timeSchema(hass),
      { name: "elec_color", selector: { text: {} } },
      { name: "gas_color", selector: { text: {} } },
      { name: "fixed_color", selector: { text: {} } },
    ];
    this._form.data = {
      period: "month",
      show_breakdown: true,
      show_forecast: true,
      show_months: true,
      show_tariffs: true,
      ...this._config,
    };
  }
}

// ---------------------------------------------------------------------------
// Extra cards: archive, compare, trend and live (electricity or gas)
// ---------------------------------------------------------------------------

Object.assign(STRINGS.nl, {
  archive_title: "Archief",
  compare_title: "Vergelijken",
  trend_title: "Trend",
  live_title: "Live",
  power: "Vermogen",
  normal: "Normaal",
  low: "Dal",
  usage: "Verbruik",
  cost: "Kosten",
  total: "Totaal",
  difference: "Verschil",
  period_a: "Vergelijk",
  period_b: "met",
  day_n: "dag {n}",
  avg_per_hour: "Gemiddeld per uur",
  avg_per_weekday: "Gemiddeld per weekdag",
  avg_per_day: "Gemiddeld per dag",
  avg_per_month: "Gemiddeld per maand",
  peak_hour: "Piekuur",
  range_7: "7 dagen",
  range_30: "30 dagen",
  range_365: "1 jaar",
  this_period: "Deze periode",
  last_year_period: "Vorig jaar",
  hours_n: "{n} uur",
  in_range: "Laatste {range}",
  today_cost: "Vandaag",
  now: "Nu",
  loading: "Gegevens laden…",
  no_data: "Geen gegevens voor deze periode.",
  no_power: "Geen vermogenssensor gevonden. Kies er een in de editor.",
  no_history: "Geen geschiedenis van {entity}. Staat de sensor in de recorder?",
  no_gas_stats: "Nog geen statistieken van {entity} in deze periode. Staat de sensor in de recorder? Na een herstart duurt het tot 5 minuten.",
  back_to_today: "Vandaag",
  editor_energy: "Energie",
  editor_show_fixed: "Vaste kosten van deze energiesoort tonen",
  editor_color_one_period: "Kleur eerste periode (CSS, optioneel)",
  editor_color_two_period: "Kleur tweede periode (CSS, optioneel)",
  editor_color_one_tariff: "Kleur normaal (CSS, optioneel)",
  editor_color_two_tariff: "Kleur dal (CSS, optioneel)",
  editor_color_one_flow: "Kleur gemeten (CSS, optioneel)",
  editor_color_two_flow: "Kleur onbekend (CSS, optioneel)",
  fixed_costs: "Vaste kosten",
  fixed_short: "vast",
  cost_per_day: "Kosten per dag",
  editor_level: "Standaardniveau",
  editor_range: "Standaardperiode",
  editor_power_entity: "Vermogenssensor (W of kW)",
  energy_electricity: "Stroom",
  energy_gas: "Gas",
  archive_description: "Verbruik en kosten per uur, dag of maand; blader door de geschiedenis.",
  compare_description: "Vergelijk verbruik en kosten van twee periodes.",
  trend_description: "Gemiddeld verbruik per uur en per weekdag.",
  live_description: "Actueel vermogen (stroom) of gasverbruik van de laatste uren.",
  flow_title: "Verdeling",
  flow_description: "Waar je stroom heen gaat: per area en apparaat, in kWh of euro's.",
  flow_head: "Per area en apparaat",
  flow_empty: "Kies in de editor areas of energiesensoren.",
  flow_expand: "Klik voor een groot overzicht",
  flow_zero: "{count} entiteiten zonder verbruik weggelaten",
  flow_zero_show: "Bekijken",
  flow_zero_hide: "Verbergen",
  flow_other: "Overig ({count})",
  flow_combined: "Kleinere apparaten van {count} areas samengevoegd",
  flow_all_shown: "Alle apparaten getoond",
  flow_expand_all: "Alles uitklappen",
  flow_collapse: "Inklappen",
  editor_max_devices: "Max. apparaten per area (rest samen als Overig; 0 = alles)",
  editor_layout: "Weergave",
  layout_horizontal: "Liggend (van links naar rechts)",
  layout_vertical: "Staand (naar beneden, dan naar rechts)",
  close: "Sluiten",
  unknown: "Onbekend",
  measured: "Gemeten",
  share: "Aandeel",
  editor_display: "Standaardweergave",
  editor_areas: "Areas (energiesensoren worden zelf gevonden)",
  editor_entities: "Losse energiesensoren",
  editor_exclude: "Uitsluiten",
  editor_total_entity: "Totaalsensor (optioneel; standaard het contract)",
  editor_popup_opacity: "Dekking van de popup (100% = niet doorzichtig)",
});

Object.assign(STRINGS.en, {
  archive_title: "Archive",
  compare_title: "Compare",
  trend_title: "Trend",
  live_title: "Live",
  power: "Power",
  normal: "Normal",
  low: "Low",
  usage: "Usage",
  cost: "Cost",
  total: "Total",
  difference: "Difference",
  period_a: "Compare",
  period_b: "with",
  day_n: "day {n}",
  avg_per_hour: "Average per hour",
  avg_per_weekday: "Average per weekday",
  avg_per_day: "Average per day",
  avg_per_month: "Average per month",
  peak_hour: "Peak hour",
  range_7: "7 days",
  range_30: "30 days",
  range_365: "1 year",
  this_period: "This period",
  last_year_period: "Last year",
  hours_n: "{n} h",
  in_range: "Last {range}",
  today_cost: "Today",
  now: "Now",
  loading: "Loading data…",
  no_data: "No data for this period.",
  no_power: "No power sensor found. Pick one in the editor.",
  no_history: "No history for {entity}. Is the sensor recorded?",
  no_gas_stats: "No statistics for {entity} in this period yet. Is the sensor recorded? After a restart this takes up to 5 minutes.",
  back_to_today: "Today",
  editor_energy: "Energy",
  editor_show_fixed: "Show fixed costs of this energy type",
  editor_color_one_period: "First period colour (CSS, optional)",
  editor_color_two_period: "Second period colour (CSS, optional)",
  editor_color_one_tariff: "Normal colour (CSS, optional)",
  editor_color_two_tariff: "Low colour (CSS, optional)",
  editor_color_one_flow: "Measured colour (CSS, optional)",
  editor_color_two_flow: "Unknown colour (CSS, optional)",
  fixed_costs: "Fixed costs",
  fixed_short: "fixed",
  cost_per_day: "Cost per day",
  editor_level: "Default level",
  editor_range: "Default range",
  editor_power_entity: "Power sensor (W or kW)",
  energy_electricity: "Electricity",
  energy_gas: "Gas",
  archive_description: "Usage and cost per hour, day or month; browse the history.",
  compare_description: "Compare usage and cost of two periods.",
  trend_description: "Average usage per hour and per weekday.",
  live_description: "Current power (electricity) or gas usage of the last hours.",
  flow_title: "Breakdown",
  flow_description: "Where your electricity goes: per area and device, in kWh or euros.",
  flow_head: "Per area and device",
  flow_empty: "Choose areas or energy sensors in the editor.",
  flow_expand: "Click for a large view",
  flow_zero: "{count} entities without usage left out",
  flow_zero_show: "Show",
  flow_zero_hide: "Hide",
  flow_other: "Other ({count})",
  flow_combined: "Smaller devices of {count} areas combined",
  flow_all_shown: "All devices shown",
  flow_expand_all: "Expand all",
  flow_collapse: "Collapse",
  editor_max_devices: "Max. devices per area (rest together as Other; 0 = all)",
  editor_layout: "Layout",
  layout_horizontal: "Horizontal (left to right)",
  layout_vertical: "Vertical (down, then right)",
  close: "Close",
  unknown: "Unknown",
  measured: "Measured",
  share: "Share",
  editor_display: "Default view",
  editor_areas: "Areas (energy sensors are found automatically)",
  editor_entities: "Single energy sensors",
  editor_exclude: "Exclude",
  editor_total_entity: "Total sensor (optional; default the contract)",
  editor_popup_opacity: "Popup opacity (100% = not see-through)",
});

const pad2 = (n) => String(n).padStart(2, "0");
const CACHE_SIZE = 60;
const CACHE_LIVE_MS = 5 * 60 * 1000;

function usageText(hass, value, unit) {
  if (value === null || value === undefined) return "–";
  const digits = Math.abs(value) < 10 ? 2 : Math.abs(value) < 100 ? 1 : 0;
  return `${number(hass, value, digits)} ${unit}`;
}

function sumOf(values) {
  let total = null;
  for (const v of values) if (v !== null && v !== undefined) total = (total || 0) + v;
  return total;
}

function addArrays(arrays) {
  const n = Math.max(0, ...arrays.map((a) => a.length));
  return Array.from({ length: n }, (_, i) => sumOf(arrays.map((a) => a[i])));
}

function pctText(hass, a, b) {
  if (a === null || b === null || !b) return "";
  const pct = ((a - b) / b) * 100;
  return `${pct > 0 ? "+" : ""}${number(hass, pct, 0)}%`;
}

// A period at a level: day (per hour), month (per day) or year (per month).
function timeFrame(hass, level, anchor, config) {
  const a = new Date(anchor);
  const y = a.getFullYear();
  const m = a.getMonth();
  if (level === "day") {
    const start = startOfDay(a);
    return {
      level,
      start,
      end: addDays(start, 1),
      period: "hour",
      n: 24,
      index: (d) => d.getHours(),
      label: new Intl.DateTimeFormat(locale(hass), { weekday: "short", day: "numeric", month: "long", year: "numeric" }).format(start),
      tick: (i) => (i % 3 === 0 ? hourText(hass, config, i, true) : ""),
      tip: (i) => hourRange(hass, config, i),
    };
  }
  if (level === "month") {
    const start = new Date(y, m, 1);
    return {
      level,
      start,
      end: new Date(y, m + 1, 1),
      period: "day",
      n: daysInMonth(y, m),
      index: (d) => d.getDate() - 1,
      label: `${monthName(hass, m)} ${y}`,
      tick: (i) => ([0, 4, 9, 14, 19, 24, 29].includes(i) ? String(i + 1) : ""),
      tip: (i) => `${i + 1} ${monthName(hass, m)} ${y}`,
    };
  }
  const start = new Date(y, 0, 1);
  return {
    level: "year",
    start,
    end: new Date(y + 1, 0, 1),
    period: "month",
    n: 12,
    index: (d) => d.getMonth(),
    label: String(y),
    tick: (i) => monthName(hass, i, "narrow"),
    tip: (i) => `${monthName(hass, i)} ${y}`,
  };
}

function shiftAnchor(level, anchor, step) {
  const a = new Date(anchor);
  if (level === "day") a.setDate(a.getDate() + step);
  else if (level === "month") {
    a.setDate(1);
    a.setMonth(a.getMonth() + step);
  } else a.setFullYear(a.getFullYear() + step);
  return a;
}

function bucketize(result, ids, frame) {
  const out = Array(frame.n).fill(null);
  for (const id of ids) {
    for (const row of result[id] || []) {
      const d = rowStart(row);
      if (d < frame.start || d >= frame.end) continue;
      const i = frame.index(d);
      if (i >= 0 && i < frame.n) out[i] = (out[i] || 0) + (row.change ?? 0);
    }
  }
  return out;
}

// Bar chart: per x one or more groups side by side, each group a stack of series.
function renderBarChart(hass, { n, groups, tick, axis }) {
  const height = 100;
  const left = 40;
  const width = 360;
  const col = (width - left) / n;
  const totals = [];
  for (let i = 0; i < n; i++) {
    for (const group of groups) totals.push(group.reduce((a, s) => a + (s.values[i] || 0), 0));
  }
  const ticks = niceTicks(Math.max(0, ...totals));
  const max = ticks[ticks.length - 1];
  const scale = (v) => Math.max(0, (v / max) * height);
  const groupWidth = (col * 0.78) / groups.length;
  const barWidth = Math.max(1.2, groupWidth - Math.min(1, groupWidth * 0.12));

  let svg = "";
  for (const value of ticks) {
    const ty = height - scale(value);
    svg += `<line class="grid" x1="${left}" x2="${width}" y1="${ty}" y2="${ty}"></line>`;
    svg += `<text class="axis" x="${left - 4}" y="${ty + 3}" text-anchor="end">${esc(axis(value, max))}</text>`;
  }
  let hits = "";
  for (let i = 0; i < n; i++) {
    const x0 = left + i * col;
    groups.forEach((group, g) => {
      const x = x0 + col * 0.11 + g * groupWidth;
      let base = height;
      for (const s of group) {
        const v = s.values[i];
        if (v === null || v === undefined || v <= 0) continue;
        const h = scale(v);
        svg += `<rect class="${s.cls}" x="${x}" y="${base - h}" width="${barWidth}" height="${h}" rx="1.2"></rect>`;
        base -= h;
      }
    });
    const text = tick(i);
    if (text) svg += `<text x="${x0 + col / 2}" y="${height + 14}" text-anchor="middle">${esc(text)}</text>`;
    hits += `<rect class="hit" data-i="${i}" x="${x0}" y="0" width="${col}" height="${height}"></rect>`;
  }
  return {
    html: `<div class="chart-wrap"><svg class="chart" viewBox="0 -8 ${width} ${height + 28}">${svg}${hits}</svg><div class="tip" hidden></div></div>`,
    layout: { n, left, width },
  };
}

// Line chart over a numeric x range; the first series drives the hover.
function renderLineChart(hass, { series, xMin, xMax, xTicks, axis, area = true }) {
  const height = 100;
  const left = 40;
  const width = 360;
  const all = series.flatMap((s) => s.points.map((p) => p.y)).filter((v) => v !== null && Number.isFinite(v));
  const ticks = niceTicks(Math.max(0, ...all));
  const max = ticks[ticks.length - 1];
  const sx = (x) => left + ((x - xMin) / Math.max(1e-9, xMax - xMin)) * (width - left);
  const sy = (v) => height - Math.max(0, (v / max) * height);
  let svg = "";
  for (const value of ticks) {
    svg += `<line class="grid" x1="${left}" x2="${width}" y1="${sy(value)}" y2="${sy(value)}"></line>`;
    svg += `<text class="axis" x="${left - 4}" y="${sy(value) + 3}" text-anchor="end">${esc(axis(value, max))}</text>`;
  }
  for (const tick of xTicks) {
    const anchor = tick.x <= xMin ? "start" : tick.x >= xMax ? "end" : "middle";
    svg += `<text x="${sx(tick.x)}" y="${height + 14}" text-anchor="${anchor}">${esc(tick.label)}</text>`;
  }
  series.forEach((s, k) => {
    const pts = s.points.filter((p) => p.y !== null && Number.isFinite(p.y));
    if (!pts.length) return;
    const path = pts.map((p, i) => `${i ? "L" : "M"}${sx(p.x).toFixed(2)},${sy(p.y).toFixed(2)}`).join("");
    if (area && k === 0) {
      svg += `<path class="line-area" d="${path}L${sx(pts[pts.length - 1].x).toFixed(2)},${height}L${sx(pts[0].x).toFixed(2)},${height}Z"></path>`;
    }
    svg += `<path class="line ${s.dashed ? "dashed" : ""}" d="${path}"></path>`;
  });
  svg += `<line class="hover-line" x1="0" x2="0" y1="0" y2="${height}" visibility="hidden"></line>`;
  svg += `<circle class="hover-dot" r="2.5" cx="0" cy="0" visibility="hidden"></circle>`;
  svg += `<rect class="line-hit" x="${left}" y="0" width="${width - left}" height="${height}"></rect>`;
  return {
    html: `<div class="chart-wrap"><svg class="chart" viewBox="0 -8 ${width} ${height + 28}">${svg}</svg><div class="tip" hidden></div></div>`,
    layout: { left, width, xMin, xMax, sx, sy, points: series[0]?.points.filter((p) => p.y !== null) || [] },
  };
}

function positionTip(wrap, tip, svgX, width) {
  const center = (svgX / width) * wrap.clientWidth;
  const tipWidth = tip.offsetWidth;
  tip.style.left = `${Math.min(Math.max(0, center - tipWidth / 2), wrap.clientWidth - tipWidth)}px`;
}

function bindBarTooltip(host, wrap, layout, tipFor, key = "_hover") {
  if (!wrap) return;
  const tip = wrap.querySelector(".tip");
  const hits = wrap.querySelectorAll(".hit");
  const hide = () => {
    host[key] = null;
    hits.forEach((el) => el.classList.remove("active"));
    tip.hidden = true;
  };
  const show = (i) => {
    if (i === null || i === undefined || i >= layout.n) return hide();
    host[key] = i;
    hits.forEach((el) => el.classList.toggle("active", Number(el.dataset.i) === i));
    tip.innerHTML = tipFor(i);
    tip.hidden = false;
    positionTip(wrap, tip, layout.left + ((layout.width - layout.left) / layout.n) * (i + 0.5), layout.width);
  };
  hits.forEach((el) => {
    const i = Number(el.dataset.i);
    el.addEventListener("pointerenter", (ev) => ev.pointerType === "mouse" && show(i));
    el.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (host[key] === i && ev.pointerType !== "mouse") hide();
      else show(i);
    });
  });
  wrap.addEventListener("pointerleave", (ev) => ev.pointerType === "mouse" && hide());
  if (host[key] !== null && host[key] !== undefined) show(host[key]);
}

function bindLineTooltip(wrap, layout, tipFor) {
  if (!wrap || !layout.points.length) return;
  const svg = wrap.querySelector("svg");
  const tip = wrap.querySelector(".tip");
  const line = svg.querySelector(".hover-line");
  const dot = svg.querySelector(".hover-dot");
  const hit = svg.querySelector(".line-hit");
  const nearest = (x) => {
    let best = 0;
    for (let i = 1; i < layout.points.length; i++) {
      if (Math.abs(layout.points[i].x - x) < Math.abs(layout.points[best].x - x)) best = i;
    }
    return best;
  };
  const show = (ev) => {
    const rect = svg.getBoundingClientRect();
    const svgX = ((ev.clientX - rect.left) / rect.width) * layout.width;
    const x = layout.xMin + ((svgX - layout.left) / (layout.width - layout.left)) * (layout.xMax - layout.xMin);
    const i = nearest(x);
    const p = layout.points[i];
    const px = layout.sx(p.x);
    line.setAttribute("x1", px);
    line.setAttribute("x2", px);
    dot.setAttribute("cx", px);
    dot.setAttribute("cy", layout.sy(p.y));
    line.setAttribute("visibility", "visible");
    dot.setAttribute("visibility", "visible");
    tip.innerHTML = tipFor(i, p);
    tip.hidden = false;
    positionTip(wrap, tip, px, layout.width);
  };
  const hide = () => {
    line.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    tip.hidden = true;
  };
  hit.addEventListener("pointermove", show);
  hit.addEventListener("pointerdown", show);
  hit.addEventListener("pointerleave", (ev) => ev.pointerType === "mouse" && hide());
}

function tipRows(rows) {
  return rows
    .map(
      ([label, value, cls]) =>
        `<div class="tip-row">${cls ? `<span class="dot ${cls}"></span>` : ""}<span class="tip-legend">${esc(label)}</span>${esc(value)}</div>`,
    )
    .join("");
}

class ContractCardBase extends HTMLElement {
  static defaults = {};

  static getStubConfig(hass) {
    return { entry: findContracts(hass)[0] || "", energy: "electricity" };
  }

  static getConfigElement() {
    const editor = document.createElement("energy-contract-simple-editor");
    editor.schemaFor = (hass, config) => [...this.editorSchema(hass, config || {}), ACCENT_SCHEMA, timeSchema(hass)];
    editor.defaults = { energy: "electricity", ...this.defaults };
    return editor;
  }

  static editorSchema(hass) {
    return [
      {
        name: "entry",
        selector: {
          select: { mode: "dropdown", options: findContracts(hass).map((p) => ({ value: p, label: contractLabel(hass, p) })) },
        },
      },
      {
        name: "energy",
        selector: {
          select: {
            mode: "dropdown",
            options: [
              { value: "electricity", label: t(hass, "energy_electricity") },
              { value: "gas", label: t(hass, "energy_gas") },
            ],
          },
        },
      },
      { name: "show_fixed", selector: { boolean: {} } },
    ];
  }

  _cardStyle() {
    const c = this._config;
    const extra = this.constructor.seriesColors ? { "--ec-one": c.color_one, "--ec-two": c.color_two } : {};
    return accentStyle(c, extra);
  }

  // Fixed costs of this card's energy type next to the usage costs, when enabled.
  get _showFixed() {
    return Boolean(this._config?.show_fixed);
  }

  // Share of the contract's fixed costs that belongs to this card's energy type, from the
  // per-day split on the fixed-costs sensor (the tax reduction counts for electricity).
  // Without that split (older integration) the cards show the whole amount.
  _fixedShare() {
    const state = this._hass?.states?.[this._eid("vaste_kosten_per_dag")];
    const total = Number(state?.state);
    const part = Number(state?.attributes?.[this._gas ? "gas" : "electricity"]);
    if (!Number.isFinite(total) || !Number.isFinite(part) || Math.abs(total) < 1e-9) return 1;
    return part / total;
  }

  _ownFixed(value) {
    return value === null || value === undefined ? value : value * this._fixedShare();
  }

  // "+ fixed € 15,00 = € 61,23"
  _fixedLine(cost, fixed) {
    const hass = this._hass;
    if (fixed === null || fixed === undefined) return "";
    return `+ ${t(hass, "fixed_short")} ${money(hass, fixed)} = ${money(hass, (cost || 0) + fixed)}`;
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._loadKey = null;
    this._signature = null;
  }

  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    this._config = { energy: "electricity", ...this.constructor.defaults, ...config };
    this._configChanged();
    this._loadKey = null;
    this._signature = null;
    if (this._hass) this._update();
  }

  _configChanged() {}

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  get _prefix() {
    return this._config?.entry || findContracts(this._hass)[0] || "";
  }

  get _gas() {
    return this._config.energy === "gas";
  }

  _eid(suffix, domain = "sensor") {
    return `${domain}.${this._prefix}_${suffix}`;
  }

  _meterIds(suffix) {
    const attributes = this._hass.states[this._eid(suffix)]?.attributes || {};
    return [attributes.source, attributes.history].filter(Boolean);
  }

  // Usage series (stacked for electricity: normal + low) and the cost statistic.
  _series() {
    const hass = this._hass;
    if (this._gas) {
      return {
        unit: "m³",
        usage: [{ key: "gas", ids: this._meterIds("prijs_gas"), label: t(hass, "gas"), cls: "s-main" }],
        cost: [this._eid("kosten_gas_vandaag")],
      };
    }
    return {
      unit: "kWh",
      usage: [
        { key: "normal", ids: this._meterIds("prijs_stroom_normaal"), label: t(hass, "normal"), cls: "s-main" },
        { key: "low", ids: this._meterIds("prijs_stroom_dal"), label: t(hass, "low"), cls: "s-low" },
      ],
      cost: [this._eid("kosten_stroom_vandaag")],
    };
  }

  _statistics(start, end, ids, period) {
    if (!ids.length) return Promise.resolve({});
    return this._hass.callWS({
      type: "recorder/statistics_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      statistic_ids: ids,
      period,
      types: ["change"],
    });
  }

  async _frameData(frame) {
    const series = this._series();
    const fixedIds = [this._eid("kosten_vast_vandaag")];
    const ids = [...series.usage.flatMap((s) => s.ids), ...series.cost, ...fixedIds];
    const result = await this._statistics(frame.start, frame.end, ids, frame.period);
    const usage = series.usage.map((s) => ({ ...s, values: bucketize(result, s.ids, frame) }));
    return {
      frame,
      unit: series.unit,
      usage,
      total: addArrays(usage.map((s) => s.values)),
      cost: bucketize(result, series.cost, frame),
      fixed: bucketize(result, fixedIds, frame).map((v) => this._ownFixed(v)),
    };
  }

  _update() {
    if (!this._config || !this._hass) return;
    if (!this._missing()) {
      const key = this._dataKey();
      if (key !== this._loadKey) {
        this._loadKey = key;
        const cached = this._cacheGet(key);
        if (cached) {
          this._data = cached;
          this._loading = false;
          this._dataVersion = (this._dataVersion || 0) + 1;
        } else {
          // Keep showing the previous data (dimmed) until the new period is loaded.
          this._loading = true;
          this._load(key);
        }
      }
    }
    const signature = [
      this._loadKey,
      this._data ? this._dataVersion || 1 : 0,
      this._loading ? 1 : 0,
      lang(this._hass),
      this._extraSignature(),
    ].join("|");
    if (signature === this._signature) return;
    this._signature = signature;
    this._paint();
  }

  _repaint() {
    this._signature = null;
    this._update();
  }

  // Loaded periods are kept for this page view: browsing back is instant.
  // A period that includes "now" is refreshed after a few minutes.
  _cacheGet(key) {
    if (!this.constructor.cacheable || !this._cache) return null;
    const hit = this._cache.get(key);
    if (!hit || (hit.live && Date.now() - hit.at > CACHE_LIVE_MS)) return null;
    return hit.data;
  }

  _cachePut(key, data) {
    if (!this.constructor.cacheable || !data || data.error) return;
    this._cache = this._cache || new Map();
    this._cache.set(key, { data, at: Date.now(), live: this._isLive(data) });
    if (this._cache.size > CACHE_SIZE) this._cache.delete(this._cache.keys().next().value);
  }

  _isLive(_data) {
    return true;
  }

  _prefetch() {}

  _extraSignature() {
    return "";
  }

  async _load(key) {
    try {
      const data = await this._fetch();
      this._cachePut(key, data);
      if (key !== this._loadKey) return;
      this._data = data;
    } catch (err) {
      console.warn(`${this.localName}: could not load data`, err);
      if (key !== this._loadKey) return;
      this._data = { error: true };
    }
    this._loading = false;
    this._dataVersion = (this._dataVersion || 0) + 1;
    this._update();
    this._prefetch();
  }

  _reload() {
    this._loadKey = null;
    this._update();
  }

  _missing() {
    const prefix = this._prefix;
    if (prefix && this._hass.states[this._eid("kosten_totaal_deze_maand")]) return null;
    return prefix ? t(this._hass, "not_found", { entry: esc(prefix) }) : t(this._hass, "no_contracts");
  }

  _paint() {
    const missing = this._missing();
    const body = missing ? `<div class="notice">${missing}</div>` : this._body();
    const loading = this._loading && this._data ? "is-loading" : "";
    this.shadowRoot.innerHTML = `${STYLE}${EXTRA_STYLE}<ha-card class="${this._gas ? "gas" : "electricity"}"${this._cardStyle()}><div class="content ${loading}">${body}</div></ha-card>`;
    if (missing) return;
    this._afterRender();
    this._bindPicker();
  }

  _afterRender() {}

  _header(title, controls = "") {
    const icon = this._gas ? "mdi:fire" : "mdi:lightning-bolt";
    return `<div class="header"><span class="name"><ha-icon icon="${icon}"></ha-icon>${esc(contractLabel(this._hass, this._prefix))} · ${esc(title)}</span>${controls}</div>`;
  }

  _tabs(options, active, attr) {
    return `<span class="tabs">${options
      .map(([value, label]) => `<button class="tab ${String(value) === String(active) ? "active" : ""}" data-${attr}="${value}">${esc(label)}</button>`)
      .join("")}</span>`;
  }

  _levelTabs(active) {
    const hass = this._hass;
    return this._tabs(
      [
        ["day", t(hass, "day")],
        ["month", t(hass, "month")],
        ["year", t(hass, "year")],
      ],
      active,
      "level",
    );
  }

  _nav(frame, name) {
    const next = frame.end > new Date() ? "disabled" : "";
    const open = this._picker?.nav === name;
    const spinner = this._loading && this._data ? `<span class="spinner" aria-hidden="true"></span>` : "";
    return `<div class="nav">
      <button class="nav-btn" data-nav="${name}" data-step="-1" aria-label="previous">‹</button>
      <button class="nav-label picker-toggle ${open ? "open" : ""}" data-picker="${name}">${esc(frame.label)}<ha-icon icon="mdi:calendar-month-outline"></ha-icon></button>
      <button class="nav-btn" data-nav="${name}" data-step="1" aria-label="next" ${next}>›</button>
      ${spinner}
      ${open ? this._pickerHtml() : ""}
    </div>`;
  }

  // Override in cards with a date navigation.
  _getAnchor(_name) {
    return new Date();
  }

  _setAnchor(_name, _date) {}

  // --- calendar picker (days → months → years, like DSMR Reader) -----------

  _openPicker(name) {
    const view = { day: "days", month: "months", year: "years" }[this._level] || "months";
    this._picker = { nav: name, view, cursor: new Date(this._getAnchor(name)) };
  }

  _pickerHtml() {
    const hass = this._hass;
    const { view, cursor, nav } = this._picker;
    const anchor = this._getAnchor(nav);
    const now = new Date();
    const today = startOfDay(now);
    const y = cursor.getFullYear();
    const m = cursor.getMonth();
    let title = "";
    let head = "";
    let cells = [];
    let cols = 3;
    if (view === "days") {
      title = `${monthName(hass, m)} ${y}`;
      cols = 7;
      const weekday = new Intl.DateTimeFormat(locale(hass), { weekday: "narrow" });
      head = Array.from({ length: 7 }, (_, i) => `<span class="wd">${esc(weekday.format(new Date(2024, 0, 1 + i)))}</span>`).join("");
      const offset = (new Date(y, m, 1).getDay() + 6) % 7;
      cells = Array(offset).fill(null);
      for (let d = 1; d <= daysInMonth(y, m); d++) {
        const date = new Date(y, m, d);
        cells.push({
          label: String(d),
          value: dayKey(date),
          disabled: date > today,
          selected: dayKey(date) === dayKey(anchor),
          today: dayKey(date) === dayKey(today),
        });
      }
    } else if (view === "months") {
      title = String(y);
      cells = Array.from({ length: 12 }, (_, i) => ({
        label: monthName(hass, i, "short"),
        value: `${y}-${i}`,
        disabled: new Date(y, i, 1) > now,
        selected: anchor.getFullYear() === y && anchor.getMonth() === i,
        today: now.getFullYear() === y && now.getMonth() === i,
      }));
    } else {
      const first = y - (y % 12);
      title = `${first} – ${first + 11}`;
      cells = Array.from({ length: 12 }, (_, i) => ({
        label: String(first + i),
        value: String(first + i),
        disabled: first + i > now.getFullYear(),
        selected: anchor.getFullYear() === first + i,
        today: now.getFullYear() === first + i,
      }));
    }
    const grid = cells
      .map((c) =>
        c
          ? `<button class="cell ${c.selected ? "selected" : ""} ${c.today ? "today" : ""}" data-pick="${c.value}" ${c.disabled ? "disabled" : ""}>${esc(c.label)}</button>`
          : "<span></span>",
      )
      .join("");
    const up = view === "years" ? "disabled" : "";
    return `<div class="picker">
      <div class="picker-head">
        <button class="nav-btn" data-pick-step="-1" aria-label="previous">‹</button>
        <button class="picker-title" data-pick-up ${up}>${esc(title)}</button>
        <button class="nav-btn" data-pick-step="1" aria-label="next">›</button>
      </div>
      <div class="picker-grid cols-${cols}">${head}${grid}</div>
    </div>`;
  }

  _bindPicker() {
    this._on(".picker-toggle", (el) => {
      if (this._picker?.nav === el.dataset.picker) this._picker = null;
      else this._openPicker(el.dataset.picker);
      this._repaint();
    });
    if (!this._picker) return;
    const card = this.shadowRoot.querySelector("ha-card");
    card.addEventListener("click", (ev) => {
      if (!ev.composedPath().some((el) => el.classList?.contains("picker"))) {
        this._picker = null;
        this._repaint();
      }
    });
    this._on("[data-pick-step]", (el) => {
      const step = Number(el.dataset.pickStep);
      const c = new Date(this._picker.cursor);
      if (this._picker.view === "days") c.setMonth(c.getMonth() + step, 1);
      else c.setFullYear(c.getFullYear() + (this._picker.view === "years" ? 12 * step : step));
      this._picker.cursor = c;
      this._repaint();
    });
    this._on("[data-pick-up]", () => {
      this._picker.view = this._picker.view === "days" ? "months" : "years";
      this._repaint();
    });
    this._on("[data-pick]", (el) => {
      const { view, nav } = this._picker;
      const value = el.dataset.pick;
      let date;
      if (view === "days") {
        const [yy, mm, dd] = value.split("-").map(Number);
        date = new Date(yy, mm - 1, dd);
      } else if (view === "months") {
        const [yy, mm] = value.split("-").map(Number);
        date = new Date(yy, mm, 1);
        if (this._level === "day") {
          this._picker = { nav, view: "days", cursor: date };
          return this._repaint();
        }
      } else {
        date = new Date(Number(value), 0, 1);
        if (this._level !== "year") {
          this._picker = { nav, view: "months", cursor: date };
          return this._repaint();
        }
      }
      this._picker = null;
      this._hover = null;
      this._setAnchor(nav, date);
      this._repaint();
    });
  }

  _on(selector, handler) {
    this.shadowRoot.querySelectorAll(selector).forEach((el) =>
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!el.disabled) handler(el);
      }),
    );
  }

  _status() {
    if (!this._data) return `<div class="notice"><span class="spinner"></span> ${t(this._hass, "loading")}</div>`;
    if (this._data.error) return `<div class="notice">${t(this._hass, "no_data")}</div>`;
    return null;
  }

  _usageAxis(unit) {
    return (value, max) => `${number(this._hass, value, max < 1 ? 2 : max < 10 ? 1 : 0)} ${unit}`;
  }
}

// --- Archive ---------------------------------------------------------------

class EnergyContractArchiveCard extends ContractCardBase {
  static defaults = { level: "month" };
  static cacheable = true;
  static seriesColors = true;

  static editorSchema(hass, config = {}) {
    // Normal and low only exist for electricity; gas has one series (the accent colour).
    const colors = config.energy === "gas" ? [] : seriesColorSchema("tariff");
    return [...super.editorSchema(hass), levelSchema(hass), ...colors];
  }

  _configChanged() {
    this._level = ["day", "month", "year"].includes(this._config.level) ? this._config.level : "month";
    this._anchor = new Date();
  }

  _frame() {
    return timeFrame(this._hass, this._level, this._anchor, this._config);
  }

  _keyFor(anchor) {
    return [this._prefix, this._config.energy, this._level, dayKey(timeFrame(this._hass, this._level, anchor, this._config).start)].join("|");
  }

  _dataKey() {
    return this._keyFor(this._anchor);
  }

  _fetch() {
    return this._frameData(this._frame());
  }

  _getAnchor() {
    return this._anchor;
  }

  _setAnchor(_name, date) {
    this._anchor = date;
  }

  _isLive(data) {
    return data.frame.end > new Date();
  }

  // Load the previous period in the background: the ‹ button is then instant.
  _prefetch() {
    const previous = shiftAnchor(this._level, this._anchor, -1);
    const key = this._keyFor(previous);
    if (this._cacheGet(key)) return;
    this._frameData(timeFrame(this._hass, this._level, previous, this._config))
      .then((data) => this._cachePut(key, data))
      .catch(() => {});
  }

  _body() {
    const hass = this._hass;
    const frame = this._frame();
    let html = this._header(t(hass, "archive_title"), this._levelTabs(this._level));
    html += `<div class="nav-row">${this._nav(frame, "a")}<button class="link" data-today>${t(hass, "back_to_today")}</button></div>`;
    const status = this._status();
    if (status) return html + status;

    const d = this._data;
    const shown = d.frame; // while loading this is still the previous period
    const totalUsage = sumOf(d.total);
    const totalCost = sumOf(d.cost);
    // Second line under the usage: normal · low for electricity, the average per slot for gas,
    // so electricity and gas cards have the same height.
    let parts = "";
    if (d.usage.length > 1) {
      parts = d.usage.map((s) => `${s.label} ${usageText(hass, sumOf(s.values), d.unit)}`).join(" · ");
    } else {
      const filled = d.total.filter((v) => v !== null && v !== undefined);
      const avgKey = { day: "avg_per_hour", month: "avg_per_day", year: "avg_per_month" }[shown.level] || "avg_per_day";
      parts = `${t(hass, avgKey)}: ${usageText(hass, filled.length ? sumOf(filled) / filled.length : null, d.unit)}`;
    }
    html += `<div class="summary">
      <div><div class="label">${t(hass, "usage")}</div><div class="big">${usageText(hass, totalUsage, d.unit)}</div><div class="sub">${esc(parts)}</div></div>
      <div><div class="label">${t(hass, "cost")}</div><div class="big">${money(hass, totalCost)}</div>${
        this._showFixed ? `<div class="sub">${this._fixedLine(totalCost, sumOf(d.fixed || []))}</div>` : ""
      }</div>
    </div>`;
    if (totalUsage === null && totalCost === null) return html + `<div class="notice">${t(hass, "no_data")}</div>`;

    const legend = d.usage.length > 1 ? d.usage.map((s) => `<span class="dot ${s.cls}"></span>${esc(s.label)}`).join("") : "";
    const chart = renderBarChart(hass, { n: shown.n, groups: [d.usage], tick: shown.tick, axis: this._usageAxis(d.unit) });
    this._chartLayout = chart.layout;
    html += `<div class="chart-head">${t(hass, "usage")}${legend}</div>${chart.html}`;
    return html;
  }

  _afterRender() {
    const hass = this._hass;
    this._on(".tab[data-level]", (el) => {
      this._level = el.dataset.level;
      this._hover = null;
      this._update();
    });
    this._on(".nav-btn[data-nav]", (el) => {
      this._anchor = shiftAnchor(this._level, this._anchor, Number(el.dataset.step));
      this._hover = null;
      this._update();
    });
    this._on("[data-today]", () => {
      this._anchor = new Date();
      this._update();
    });
    if (!this._data || this._data.error || !this._chartLayout) return;
    const d = this._data;
    bindBarTooltip(this, this.shadowRoot.querySelector(".chart-wrap"), this._chartLayout, (i) => {
      const rows = d.usage.length > 1 ? d.usage.map((s) => [s.label, usageText(hass, s.values[i], d.unit), s.cls]) : [];
      rows.push([t(hass, "total"), usageText(hass, d.total[i], d.unit), d.usage.length > 1 ? "" : "s-main"]);
      rows.push([t(hass, "cost"), d.cost[i] === null ? "–" : money(hass, d.cost[i]), ""]);
      if (this._showFixed && d.fixed && d.fixed[i] !== null) rows.push([t(hass, "fixed_costs"), money(hass, d.fixed[i]), ""]);
      return `<div class="tip-title">${esc(d.frame.tip(i))}</div>${tipRows(rows)}`;
    });
  }
}

// --- Compare ---------------------------------------------------------------

class EnergyContractCompareCard extends ContractCardBase {
  static defaults = { level: "month" };
  static cacheable = true;
  static seriesColors = true;

  static editorSchema(hass) {
    return [...super.editorSchema(hass), levelSchema(hass), ...seriesColorSchema("period")];
  }

  _configChanged() {
    this._level = ["day", "month", "year"].includes(this._config.level) ? this._config.level : "month";
    this._resetAnchors();
  }

  _resetAnchors() {
    const now = new Date();
    this._anchorA = now;
    this._anchorB = new Date(now.getFullYear() - 1, now.getMonth(), now.getDate());
  }

  _frames() {
    return [timeFrame(this._hass, this._level, this._anchorA, this._config), timeFrame(this._hass, this._level, this._anchorB, this._config)];
  }

  _dataKey() {
    const [a, b] = this._frames();
    return [this._prefix, this._config.energy, this._level, dayKey(a.start), dayKey(b.start)].join("|");
  }

  async _fetch() {
    const [a, b] = this._frames();
    const [da, db] = await Promise.all([this._frameData(a), this._frameData(b)]);
    return { a: da, b: db };
  }

  _getAnchor(name) {
    return name === "a" ? this._anchorA : this._anchorB;
  }

  _setAnchor(name, date) {
    if (name === "a") this._anchorA = date;
    else this._anchorB = date;
  }

  _isLive(data) {
    const now = new Date();
    return data.a.frame.end > now || data.b.frame.end > now;
  }

  _body() {
    const hass = this._hass;
    const [fa, fb] = this._frames();
    let html = this._header(t(hass, "compare_title"), this._levelTabs(this._level));
    html += `<div class="compare-navs">
      <div class="nav-row"><span class="nav-title"><span class="dot s-main"></span>${t(hass, "period_a")}</span>${this._nav(fa, "a")}</div>
      <div class="nav-row"><span class="nav-title"><span class="dot s-prev"></span>${t(hass, "period_b")}</span>${this._nav(fb, "b")}</div>
    </div>`;
    const status = this._status();
    if (status) return html + status;

    const { a, b } = this._data;
    const [sa, sb] = [a.frame, b.frame]; // while loading these are still the previous periods
    const ua = sumOf(a.total);
    const ub = sumOf(b.total);
    const ca = sumOf(a.cost);
    const cb = sumOf(b.cost);
    // Amount and percentage on two fixed lines, so every row has the same height.
    const diff = (x, y, fmt) =>
      x === null || y === null ? "–" : `${x - y > 0 ? "+" : ""}${fmt(x - y)}<br><span class="pct">${pctText(hass, x, y)}</span>`;
    const cls = (x, y) => (x === null || y === null ? "" : x <= y ? "down" : "up");
    html += `<table class="compare-table">
      <tr><th></th><th><span class="dot s-main"></span>${esc(sa.label)}</th><th><span class="dot s-prev"></span>${esc(sb.label)}</th><th>${t(hass, "difference")}</th></tr>
      <tr><td>${t(hass, "usage")}</td><td>${usageText(hass, ua, a.unit)}</td><td>${usageText(hass, ub, b.unit)}</td>
        <td class="${cls(ua, ub)}">${diff(ua, ub, (v) => usageText(hass, v, a.unit))}</td></tr>
      <tr><td>${t(hass, "cost")}</td><td>${money(hass, ca)}</td><td>${money(hass, cb)}</td>
        <td class="${cls(ca, cb)}">${diff(ca, cb, (v) => money(hass, v))}</td></tr>
      ${this._showFixed ? this._fixedRows(a, b, ca, cb, diff, cls) : ""}
    </table>`;

    const n = Math.max(sa.n, sb.n);
    const pad = (arr) => Array.from({ length: n }, (_, i) => (i < arr.length ? arr[i] : null));
    const chart = renderBarChart(hass, {
      n,
      groups: [[{ values: pad(a.total), cls: "s-main" }], [{ values: pad(b.total), cls: "s-prev" }]],
      tick: (i) => (i < sa.n ? sa.tick(i) : ""),
      axis: this._usageAxis(a.unit),
    });
    this._chartLayout = chart.layout;
    this._pad = pad;
    html += `<div class="chart-head">${t(hass, "usage")}</div>${chart.html}`;
    return html;
  }

  _afterRender() {
    const hass = this._hass;
    this._on(".tab[data-level]", (el) => {
      this._level = el.dataset.level;
      this._resetAnchors();
      this._hover = null;
      this._update();
    });
    this._on(".nav-btn[data-nav]", (el) => {
      const key = el.dataset.nav === "a" ? "_anchorA" : "_anchorB";
      this[key] = shiftAnchor(this._level, this[key], Number(el.dataset.step));
      this._hover = null;
      this._update();
    });
    if (!this._data || this._data.error || !this._chartLayout) return;
    const { a, b } = this._data;
    const level = a.frame.level;
    const title = (i) => (level === "day" ? a.frame.tip(i) : level === "month" ? t(hass, "day_n", { n: i + 1 }) : monthName(hass, i));
    bindBarTooltip(this, this.shadowRoot.querySelector(".chart-wrap"), this._chartLayout, (i) => {
      const value = (d) => (i < d.frame.n ? `${usageText(hass, d.total[i], d.unit)} · ${d.cost[i] === null ? "–" : money(hass, d.cost[i])}` : "–");
      return `<div class="tip-title">${esc(title(i))}</div>${tipRows([
        [a.frame.label, value(a), "s-main"],
        [b.frame.label, value(b), "s-prev"],
      ])}`;
    });
  }
}

// Fixed costs and total (usage + fixed) rows for the compare table.
EnergyContractCompareCard.prototype._fixedRows = function (a, b, ca, cb, diff, cls) {
  const hass = this._hass;
  const fa = sumOf(a.fixed || []);
  const fb = sumOf(b.fixed || []);
  const total = (c, f) => (c === null && f === null ? null : (c || 0) + (f || 0));
  const [ta, tb] = [total(ca, fa), total(cb, fb)];
  return `<tr><td>${t(hass, "fixed_costs")}</td><td>${money(hass, fa)}</td><td>${money(hass, fb)}</td>
      <td class="${cls(fa, fb)}">${diff(fa, fb, (v) => money(hass, v))}</td></tr>
    <tr class="sum-row"><td>${t(hass, "total")}</td><td>${money(hass, ta)}</td><td>${money(hass, tb)}</td>
      <td class="${cls(ta, tb)}">${diff(ta, tb, (v) => money(hass, v))}</td></tr>`;
};

// --- Trend -----------------------------------------------------------------

const TREND_RANGES = [7, 30, 365];

class EnergyContractTrendCard extends ContractCardBase {
  static defaults = { range: 30 };
  static seriesColors = true;

  static editorSchema(hass) {
    return [
      ...super.editorSchema(hass),
      {
        name: "range",
        selector: { select: { mode: "dropdown", options: TREND_RANGES.map((r) => ({ value: String(r), label: t(hass, `range_${r}`) })) } },
      },
      ...seriesColorSchema("period"),
    ];
  }

  _configChanged() {
    const range = Number(this._config.range);
    this._range = TREND_RANGES.includes(range) ? range : 30;
  }

  _dataKey() {
    return [this._prefix, this._config.energy, this._range, dayKey(new Date()), this._showFixed].join("|");
  }

  async _fetch() {
    const end = startOfDay(new Date());
    const start = addDays(end, -this._range);
    const lastYear = (d) => new Date(d.getFullYear() - 1, d.getMonth(), d.getDate());
    const series = this._series();
    const ids = series.usage.flatMap((s) => s.ids);
    const [now, before] = await Promise.all([
      this._statistics(start, end, ids, "hour"),
      this._statistics(lastYear(start), lastYear(end), ids, "hour"),
    ]);
    const profile = (result) => {
      const perHour = Array(24).fill(0);
      const perWeekday = Array(7).fill(0);
      const days = new Set();
      const weekdayDays = Array.from({ length: 7 }, () => new Set());
      for (const id of ids) {
        for (const row of result[id] || []) {
          const d = rowStart(row);
          const v = row.change ?? 0;
          const key = dayKey(d);
          const weekday = (d.getDay() + 6) % 7; // Monday first
          perHour[d.getHours()] += v;
          perWeekday[weekday] += v;
          days.add(key);
          weekdayDays[weekday].add(key);
        }
      }
      if (!days.size) return null;
      return {
        days: days.size,
        hour: perHour.map((v) => v / days.size),
        weekday: perWeekday.map((v, i) => (weekdayDays[i].size ? v / weekdayDays[i].size : null)),
        perDay: perHour.reduce((a, v) => a + v, 0) / days.size,
      };
    };
    let costs = null;
    if (this._showFixed) {
      const fixedId = this._eid("kosten_vast_vandaag");
      const result = await this._statistics(start, end, [...series.cost, fixedId], "day");
      const days = new Set((result[series.cost[0]] || []).map((row) => dayKey(rowStart(row))));
      const total = (ids) => sumOf(ids.flatMap((id) => (result[id] || []).map((row) => row.change ?? 0)));
      if (days.size) costs = { cost: (total(series.cost) || 0) / days.size, fixed: this._ownFixed((total([fixedId]) || 0) / days.size) };
    }
    return { unit: series.unit, now: profile(now), before: profile(before), costs };
  }

  _body() {
    const hass = this._hass;
    const ranges = TREND_RANGES.map((r) => [r, t(hass, `range_${r}`)]);
    let html = this._header(t(hass, "trend_title"), this._tabs(ranges, this._range, "range"));
    const status = this._status();
    if (status) return html + status;
    const { now, before, unit } = this._data;
    if (!now) return html + `<div class="notice">${t(hass, "no_data")}</div>`;

    const peak = now.hour.indexOf(Math.max(...now.hour));
    html += `<div class="summary">
      <div><div class="label">${t(hass, "avg_per_day")}</div><div class="big">${usageText(hass, now.perDay, unit)}</div>
        ${before ? `<div class="sub">${t(hass, "last_year_period")}: ${usageText(hass, before.perDay, unit)} (${pctText(hass, now.perDay, before.perDay)})</div>` : ""}</div>
      <div><div class="label">${t(hass, "peak_hour")}</div><div class="big">${hourText(hass, this._config, peak)}</div>
        <div class="sub">${usageText(hass, now.hour[peak], unit)}</div></div>
      ${
        this._showFixed && this._data.costs
          ? `<div class="wide sub">${t(hass, "cost_per_day")}: ${money(hass, this._data.costs.cost)} ${this._fixedLine(this._data.costs.cost, this._data.costs.fixed)}</div>`
          : ""
      }
    </div>`;

    const hourSeries = [{ points: now.hour.map((y, x) => ({ x, y })) }];
    if (before) hourSeries.push({ points: before.hour.map((y, x) => ({ x, y })), dashed: true });
    const line = renderLineChart(hass, {
      series: hourSeries,
      xMin: 0,
      xMax: 23,
      xTicks: [0, 3, 6, 9, 12, 15, 18, 21].map((x) => ({ x, label: hourText(hass, this._config, x) })),
      axis: this._usageAxis(unit),
    });
    this._line = line.layout;
    const legend = `<span class="dot s-main"></span>${t(hass, "this_period")}${before ? `<span class="dot s-prev"></span>${t(hass, "last_year_period")}` : ""}`;
    html += `<div class="chart-head">${t(hass, "avg_per_hour")}${legend}</div><div class="line-chart">${line.html}</div>`;

    const weekdayNames = Array.from({ length: 7 }, (_, i) =>
      new Intl.DateTimeFormat(locale(hass), { weekday: "short" }).format(new Date(2024, 0, 1 + i)),
    );
    const groups = [[{ values: now.weekday, cls: "s-main" }]];
    if (before) groups.push([{ values: before.weekday, cls: "s-prev" }]);
    const bars = renderBarChart(hass, { n: 7, groups, tick: (i) => weekdayNames[i], axis: this._usageAxis(unit) });
    this._bars = bars.layout;
    this._weekdayNames = weekdayNames;
    html += `<div class="chart-head">${t(hass, "avg_per_weekday")}</div><div class="bar-chart">${bars.html}</div>`;
    return html;
  }

  _afterRender() {
    const hass = this._hass;
    this._on(".tab[data-range]", (el) => {
      this._range = Number(el.dataset.range);
      this._hover = null;
      this._update();
    });
    if (!this._data || this._data.error || !this._data.now) return;
    const { now, before, unit } = this._data;
    bindLineTooltip(this.shadowRoot.querySelector(".line-chart .chart-wrap"), this._line, (i) => {
      const rows = [[t(hass, "this_period"), usageText(hass, now.hour[i], unit), "s-main"]];
      if (before) rows.push([t(hass, "last_year_period"), usageText(hass, before.hour[i], unit), "s-prev"]);
      return `<div class="tip-title">${hourRange(hass, this._config, i)}</div>${tipRows(rows)}`;
    });
    bindBarTooltip(this, this.shadowRoot.querySelector(".bar-chart .chart-wrap"), this._bars, (i) => {
      const rows = [[t(hass, "this_period"), usageText(hass, now.weekday[i], unit), "s-main"]];
      if (before) rows.push([t(hass, "last_year_period"), usageText(hass, before.weekday[i], unit), "s-prev"]);
      return `<div class="tip-title">${esc(this._weekdayNames[i])}</div>${tipRows(rows)}`;
    });
  }
}

// --- Live ------------------------------------------------------------------

const LIVE_RANGES = [1, 6, 24];
const LIVE_RENDER_MS = 5000;
const LIVE_MAX_POINTS = 720;
const LIVE_GAS_REFRESH_MS = 5 * 60 * 1000;

function findPowerSensor(hass) {
  const ids = Object.keys(hass?.states || {}).filter((id) => {
    const state = hass.states[id];
    return id.startsWith("sensor.") && state.attributes?.device_class === "power" && !/phase|_l[123]\b/.test(id);
  });
  return (
    ids.find((id) => id.includes("currently_delivered")) ||
    ids.find((id) => id.includes("power_consumption")) ||
    ""
  );
}

class EnergyContractLiveCard extends ContractCardBase {
  static defaults = { range: 1 };

  static editorSchema(hass, config = {}) {
    // The power sensor only applies to electricity.
    const power = config.energy === "gas" ? [] : [{ name: "power_entity", selector: { entity: { domain: "sensor", device_class: "power" } } }];
    return [
      ...super.editorSchema(hass),
      ...power,
      {
        name: "range",
        selector: {
          select: { mode: "dropdown", options: LIVE_RANGES.map((r) => ({ value: String(r), label: t(hass, "hours_n", { n: r }) })) },
        },
      },
    ];
  }

  _configChanged() {
    const range = Number(this._config.range);
    this._range = LIVE_RANGES.includes(range) ? range : 1;
  }

  connectedCallback() {
    this._timer = setInterval(() => {
      if (this._gas) this._reload();
      else this._update();
    }, this._gas ? LIVE_GAS_REFRESH_MS : LIVE_RENDER_MS);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  get _powerEntity() {
    // A configured sensor that no longer exists (e.g. after a meter change) falls back to detection.
    const configured = this._config.power_entity;
    return configured && this._hass?.states[configured] ? configured : findPowerSensor(this._hass);
  }

  _dataKey() {
    return [this._prefix, this._config.energy, this._range, this._gas ? "" : this._powerEntity].join("|");
  }

  async _fetch() {
    const end = new Date();
    const start = new Date(end.getTime() - this._range * 3600000);
    if (this._gas) {
      const ids = this._meterIds("prijs_gas");
      const period = this._range <= 6 ? "5minute" : "hour";
      const result = await this._statistics(start, end, ids, period);
      const step = period === "hour" ? 3600000 : 300000;
      const buckets = new Map();
      for (const id of ids) {
        for (const row of result[id] || []) {
          const time = Math.floor(rowStart(row).getTime() / step) * step;
          buckets.set(time, (buckets.get(time) || 0) + (row.change ?? 0));
        }
      }
      const first = Math.ceil(start.getTime() / step) * step;
      const slots = [];
      for (let time = first; time < end.getTime(); time += step) slots.push({ time, value: buckets.has(time) ? buckets.get(time) : null });
      return { gas: true, start, end, step, slots };
    }
    const entity = this._powerEntity;
    if (!entity) return { power: null };
    const result = await this._hass.callWS({
      type: "history/history_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      entity_ids: [entity],
      minimal_response: true,
      no_attributes: true,
      significant_changes_only: false,
    });
    const points = (result[entity] || [])
      .map((s) => ({ x: ((s.lu ?? s.lc) || 0) * 1000, y: parseFloat(s.s) }))
      .filter((p) => p.x && Number.isFinite(p.y));
    return { power: entity, points };
  }

  _extraSignature() {
    if (this._gas) return this._hass.states[this._eid("kosten_gas_vandaag")]?.state;
    // Live points are appended on every state change; repaint at most every few seconds.
    const entity = this._powerEntity;
    const state = entity ? this._hass.states[entity] : undefined;
    if (state && this._data?.points) {
      const x = Date.parse(state.last_updated);
      const y = parseFloat(state.state);
      const points = this._data.points;
      if (Number.isFinite(y) && (!points.length || x > points[points.length - 1].x)) points.push({ x, y });
    }
    return Math.floor(Date.now() / LIVE_RENDER_MS);
  }

  _body() {
    const hass = this._hass;
    const ranges = LIVE_RANGES.map((r) => [r, t(hass, "hours_n", { n: r })]);
    let html = this._header(t(hass, "live_title"), this._tabs(ranges, this._range, "range"));
    const costId = this._eid(this._gas ? "kosten_gas_vandaag" : "kosten_stroom_vandaag");
    const costToday = stateNumber(hass, costId);
    const fixedSub = this._showFixed
      ? `<div class="sub">${this._fixedLine(costToday, this._ownFixed(stateNumber(hass, this._eid("kosten_vast_vandaag"))))}</div>`
      : "";
    const status = this._status();

    if (this._gas) {
      const total = this._data && !this._data.error ? sumOf(this._data.slots.map((s) => s.value)) : null;
      html += `<div class="summary">
        <div><div class="label">${esc(t(hass, "in_range", { range: t(hass, "hours_n", { n: this._range }) }))}</div><div class="big">${usageText(hass, total, "m³")}</div></div>
        <div class="clickable" data-entity="${costId}"><div class="label">${t(hass, "today_cost")}</div><div class="big">${money(hass, costToday)}</div>${fixedSub}</div>
      </div>`;
      if (status) return html + status;
      const { slots, step } = this._data;
      if (slots.every((s) => s.value === null)) {
        const source = hass.states[this._eid("prijs_gas")]?.attributes?.source || "";
        return html + `<div class="notice">${t(hass, "no_gas_stats", { entity: esc(source) })}</div>`;
      }
      const fmt = timeFormat(hass, this._config, { hour: "2-digit", minute: "2-digit" });
      const every = Math.max(1, Math.round(slots.length / 6));
      const chart = renderBarChart(hass, {
        n: Math.max(1, slots.length),
        groups: [[{ values: slots.map((s) => s.value), cls: "s-main" }]],
        tick: (i) => (slots[i] && i % every === 0 ? fmt.format(new Date(slots[i].time)) : ""),
        axis: this._usageAxis("m³"),
      });
      this._chartLayout = chart.layout;
      this._slotTitle = (i) => `${fmt.format(new Date(slots[i].time))} – ${fmt.format(new Date(slots[i].time + step))}`;
      return html + `<div class="chart-head">${t(hass, "gas")}</div>${chart.html}`;
    }

    const entity = this._powerEntity;
    if (!entity) return html + `<div class="notice">${t(hass, "no_power")}</div>`;
    const state = hass.states[entity];
    const unit = state?.attributes?.unit_of_measurement || "W";
    const current = stateNumber(hass, entity);
    html += `<div class="summary">
      <div class="clickable" data-entity="${entity}"><div class="label">${t(hass, "now")}</div><div class="big">${current === null ? "–" : `${number(hass, current, unit === "W" ? 0 : 2)} ${esc(unit)}`}</div></div>
      <div class="clickable" data-entity="${costId}"><div class="label">${t(hass, "today_cost")}</div><div class="big">${money(hass, costToday)}</div>${fixedSub}</div>
    </div>`;
    if (status) return html + status;
    const end = Date.now();
    const start = end - this._range * 3600000;
    const points = this._data.points.filter((p) => p.x >= start - 600000);
    if (!points.length) return html + `<div class="notice">${t(hass, "no_history", { entity: esc(entity) })}</div>`;
    let stepped = [];
    if (points.length > LIVE_MAX_POINTS) {
      // Many updates (DSMR sends every second): keep the peak per time slot so spikes stay visible.
      const slot = (end - start) / LIVE_MAX_POINTS;
      const peaks = new Map();
      for (const p of points) {
        const k = Math.floor((Math.max(p.x, start) - start) / slot);
        if (!peaks.has(k) || p.y > peaks.get(k)) peaks.set(k, p.y);
      }
      stepped = [...peaks].sort((a, b) => a[0] - b[0]).map(([k, y]) => ({ x: start + k * slot, y }));
    } else {
      // Step line: a value holds until the next state change.
      points.forEach((p, i) => {
        const x = Math.max(p.x, start);
        if (i) stepped.push({ x, y: points[i - 1].y });
        stepped.push({ x, y: p.y });
      });
    }
    stepped.push({ x: end, y: points[points.length - 1].y });
    const fmt = timeFormat(hass, this._config, { hour: "2-digit", minute: "2-digit" });
    const xTicks = [0, 1, 2, 3, 4].map((k) => {
      const x = start + ((end - start) * k) / 4;
      return { x, label: fmt.format(new Date(x)) };
    });
    const line = renderLineChart(hass, {
      series: [{ points: stepped }],
      xMin: start,
      xMax: end,
      xTicks,
      axis: (v, max) =>
        unit === "W" && max >= 1000 ? `${number(hass, v / 1000, max >= 10000 ? 0 : 1)} kW` : `${number(hass, v, unit === "W" ? 0 : 2)} ${unit}`,
    });
    this._line = line.layout;
    this._lineUnit = unit;
    this._timeFmt = timeFormat(hass, this._config, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    // Same heading as the gas chart, so both live cards have the same height.
    return html + `<div class="chart-head">${t(hass, "power")}</div><div class="line-chart">${line.html}</div>`;
  }

  _afterRender() {
    const hass = this._hass;
    this._on(".tab[data-range]", (el) => {
      this._range = Number(el.dataset.range);
      this._hover = null;
      this._update();
    });
    this.shadowRoot.querySelectorAll(".clickable").forEach((el) =>
      el.addEventListener("click", () => {
        const event = new Event("hass-more-info", { bubbles: true, composed: true });
        event.detail = { entityId: el.dataset.entity };
        this.dispatchEvent(event);
      }),
    );
    if (!this._data || this._data.error) return;
    if (this._gas && this._chartLayout && this._data.slots?.length) {
      const slots = this._data.slots;
      bindBarTooltip(this, this.shadowRoot.querySelector(".chart-wrap"), this._chartLayout, (i) =>
        `<div class="tip-title">${esc(this._slotTitle(i))}</div>${tipRows([[t(hass, "gas"), usageText(hass, slots[i].value, "m³"), "s-main"]])}`,
      );
    } else if (!this._gas && this._line) {
      bindLineTooltip(this.shadowRoot.querySelector(".line-chart .chart-wrap"), this._line, (_i, p) =>
        `<div class="tip-title">${esc(this._timeFmt.format(new Date(p.x)))}</div>${tipRows([
          [t(hass, "power"), `${number(hass, p.y, this._lineUnit === "W" ? 0 : 2)} ${this._lineUnit}`, "s-main"],
        ])}`,
      );
    }
  }
}

// --- Flow (Sankey) ----------------------------------------------------------

const FLOW_WIDTH = 400;
const FLOW_SLOT = 15; // minimum vertical room per node, so labels never overlap
const FLOW_GAP = 4;
const FLOW_NODE = 6;
const FLOW_MIN = 0.005; // "Unknown" below this (kWh or €) is left out

// Area ids or objects ({ area, name, color, exclude }) from the config.
function flowList(value) {
  return Array.isArray(value) ? value : value ? [value] : [];
}

// Energy meters in an area (directly or via their device) that count up and have statistics.
function areaEnergySensors(hass, areaId, statIds) {
  const devices = hass.devices || {};
  return Object.values(hass.entities || {})
    .filter((e) => e.entity_id.startsWith("sensor.") && !e.hidden && !e.entity_category)
    .filter((e) => (e.area_id || devices[e.device_id]?.area_id) === areaId)
    .map((e) => e.entity_id)
    .filter((id) => {
      const a = hass.states[id]?.attributes || {};
      return a.device_class === "energy" && ["total_increasing", "total"].includes(a.state_class) && statIds.has(id);
    })
    .sort();
}

// An area by id or by name ("Kitchen"), as HA shows it.
function findArea(hass, value) {
  if (!value) return null;
  const areas = hass.areas || {};
  if (areas[value]) return value;
  const wanted = String(value).trim().toLowerCase();
  return Object.values(areas).find((a) => a.name?.trim().toLowerCase() === wanted)?.area_id || value;
}

function flowEntityName(hass, id, names) {
  if (names?.[id]) return String(names[id]);
  const entry = hass.entities?.[id];
  const device = entry?.device_id ? hass.devices?.[entry.device_id] : null;
  // The device name ("Switch Fridge"); the entity name alone is often generic ("Consumption [kWh]").
  const name = device?.name_by_user || device?.name || hass.states[id]?.attributes?.friendly_name || entry?.name || id;
  return String(name).replace(/\s+/g, " ").trim();
}

// "Switch Fridge", "Switch Washer" → "Fridge", "Washer": drop a first word every name shares.
function dropCommonWord(leaves) {
  const auto = leaves.filter((l) => l.auto);
  if (auto.length < 2) return;
  const first = auto[0].name.split(" ")[0];
  if (auto.every((l) => l.name.split(" ")[0] === first && l.name.length > first.length + 1)) {
    for (const l of auto) l.name = l.name.slice(first.length + 1);
  }
}

// kWh in the flow card: always at least one decimal (2 below 10), so totals never look rounded.
function flowUsage(hass, value) {
  if (value === null || value === undefined) return "–";
  return `${number(hass, value, Math.abs(value) < 10 ? 2 : 1)} kWh`;
}

function shortLabel(text, max = 22) {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

class EnergyContractFlowCard extends ContractCardBase {
  static defaults = { level: "day", layout: "horizontal", display: "usage", popup_opacity: 100 };
  static cacheable = true;
  static seriesColors = true;

  static getStubConfig(hass) {
    return { entry: findContracts(hass)[0] || "", areas: [] };
  }

  static editorSchema(hass, config = {}) {
    const plain = (value) => flowList(value).every((v) => typeof v === "string");
    // The area picker only takes area ids; names (YAML) would show as errors.
    const areaIds = (value) => plain(value) && flowList(value).every((v) => hass.areas?.[v]);
    const schema = [
      {
        name: "entry",
        selector: {
          select: { mode: "dropdown", options: findContracts(hass).map((p) => ({ value: p, label: contractLabel(hass, p) })) },
        },
      },
      levelSchema(hass),
      {
        name: "layout",
        selector: {
          select: { mode: "dropdown", options: [["horizontal", t(hass, "layout_horizontal")], ["vertical", t(hass, "layout_vertical")]].map(([value, label]) => ({ value, label })) },
        },
      },
      {
        name: "display",
        selector: {
          select: { mode: "dropdown", options: [["usage", t(hass, "usage")], ["cost", t(hass, "cost")]].map(([value, label]) => ({ value, label })) },
        },
      },
    ];
    // Objects (own names, groups) can only be edited in YAML; the pickers take plain ids.
    if (areaIds(config.areas)) schema.push({ name: "areas", selector: { area: { multiple: true } } });
    if (plain(config.entities)) {
      schema.push({ name: "entities", selector: { entity: { multiple: true, filter: { domain: "sensor", device_class: "energy" } } } });
    }
    schema.push(
      { name: "exclude", selector: { entity: { multiple: true, filter: { domain: "sensor", device_class: "energy" } } } },
      { name: "total_entity", selector: { entity: { filter: { domain: "sensor", device_class: "energy" } } } },
      { name: "max_devices", selector: { number: { min: 0, max: 30, step: 1, mode: "box" } } },
      ...seriesColorSchema("flow"),
      { name: "popup_opacity", selector: { number: { min: 0, max: 100, step: 5, mode: "slider", unit_of_measurement: "%" } } },
    );
    return schema;
  }

  _configChanged() {
    this._level = ["day", "month", "year"].includes(this._config.level) ? this._config.level : "day";
    this._display = this._config.display === "cost" ? "cost" : "usage";
    this._anchor = new Date();
  }

  _frame() {
    return timeFrame(this._hass, this._level, this._anchor, this._config);
  }

  _dataKey() {
    const c = this._config;
    const nodes = JSON.stringify([c.areas, c.entities, c.exclude, c.names, c.colors, c.total_entity]);
    return [this._prefix, this._level, dayKey(this._frame().start), nodes].join("|");
  }

  _extraSignature() {
    return `${this._display}|${this._expanded ? 1 : 0}|${this._showZero ? 1 : 0}|${this._expandAll ? 1 : 0}`;
  }

  _getAnchor() {
    return this._anchor;
  }

  _setAnchor(_name, date) {
    this._anchor = date;
  }

  _isLive(data) {
    return data.frame.end > new Date();
  }

  async _statIds() {
    if (!this._statIdsPromise) {
      this._statIdsPromise = this._hass
        .callWS({ type: "recorder/list_statistic_ids", statistic_type: "sum" })
        .then((rows) => new Set(rows.map((r) => r.statistic_id)))
        .catch(() => new Set());
    }
    return this._statIdsPromise;
  }

  // Groups (areas, configured groups, single sensors) with their sensors; every sensor once.
  _groups(statIds) {
    const hass = this._hass;
    const c = this._config;
    const names = c.names || {};
    // colors: { area id or name, group name or entity id: any CSS colour }
    const colors = c.colors && typeof c.colors === "object" ? c.colors : {};
    const colorOf = (...keys) => keys.map((k) => (k ? cssColor(colors[k]) : null)).find(Boolean) || null;
    const exclude = new Set(flowList(c.exclude));
    const seen = new Set();
    const leaf = (item) => {
      const id = typeof item === "string" ? item : item?.entity;
      if (!id || exclude.has(id) || seen.has(id)) return null;
      seen.add(id);
      const own = (typeof item === "object" && item.name) || names[id];
      return { id, name: own ? String(own) : flowEntityName(hass, id, names), auto: !own, color: cssColor(item?.color) || colorOf(id) };
    };
    const groups = [];
    for (const item of flowList(c.areas)) {
      const areaId = findArea(hass, typeof item === "string" ? item : item?.area);
      if (!areaId) continue;
      const skip = new Set(flowList(item?.exclude));
      const children = areaEnergySensors(hass, areaId, statIds)
        .filter((id) => !skip.has(id))
        .map(leaf)
        .filter(Boolean);
      const name = item?.name || hass.areas?.[areaId]?.name || areaId;
      const color = cssColor(item?.color) || colorOf(areaId, hass.areas?.[areaId]?.name, item?.name, typeof item === "string" ? item : item?.area);
      if (children.length) groups.push({ key: `area:${areaId}`, name: String(name), color, children });
    }
    for (const item of flowList(c.entities)) {
      const members = typeof item === "object" && item ? item.children || item.entities : null;
      if (members) {
        const children = flowList(members).map(leaf).filter(Boolean);
        if (children.length) groups.push({ key: `group:${item.name}`, name: String(item.name || "–"), color: cssColor(item.color) || colorOf(item.name), children });
      } else {
        const node = leaf(item);
        if (node) groups.push({ ...node, key: node.id, children: [] });
      }
    }
    dropCommonWord(groups.flatMap((g) => (g.id ? [g] : g.children)));
    return groups;
  }

  async _fetch() {
    const frame = this._frame();
    const statIds = await this._statIds();
    const groups = this._groups(statIds);
    const usageIds = this._series().usage.flatMap((s) => s.ids);
    const costId = this._eid("kosten_stroom_vandaag");
    const totalIds = this._config.total_entity ? [this._config.total_entity] : usageIds;
    const leaves = groups.flatMap((g) => (g.id ? [g] : g.children));
    const leafIds = leaves.map((l) => l.id);
    // Hours for a day or month (exact price per hour), days for a year.
    const period = frame.level === "year" ? "day" : "hour";
    const ids = [...new Set([...usageIds, ...totalIds, costId, ...leafIds])];
    const result = await this._statistics(frame.start, frame.end, ids, period);
    const maxStep = period === "hour" ? 100 : 2400; // kWh; larger steps are meter glitches

    const perSlot = (list, clean = false) => {
      const out = new Map();
      for (const id of list) {
        for (const row of result[id] || []) {
          let v = row.change ?? 0;
          if (clean && (v < 0 || v > maxStep)) v = 0;
          const key = +rowStart(row);
          out.set(key, (out.get(key) || 0) + v);
        }
      }
      return out;
    };
    const contractUsage = perSlot(usageIds);
    const contractCost = perSlot([costId]);
    const usageSum = sumOf([...contractUsage.values()]) || 0;
    const costSum = sumOf([...contractCost.values()]) || 0;
    const avgPrice = usageSum > 0 ? costSum / usageSum : 0;
    const price = (key) => {
      const u = contractUsage.get(key);
      return u > 0 ? (contractCost.get(key) || 0) / u : avgPrice;
    };
    const measure = (slots) => {
      let usage = 0;
      let cost = 0;
      for (const [key, v] of slots) {
        usage += v;
        cost += v * price(key);
      }
      return { usage, cost };
    };

    const value = new Map(leaves.map((l) => [l.id, measure(perSlot([l.id], true))]));
    const total = this._config.total_entity ? measure(perSlot(totalIds, true)) : { usage: usageSum, cost: costSum };
    const nodes = groups.map((g) => {
      const children = g.children.map((ch) => ({ ...ch, ...value.get(ch.id) }));
      const own = g.id ? value.get(g.id) : { usage: sumOf(children.map((ch) => ch.usage)) || 0, cost: sumOf(children.map((ch) => ch.cost)) || 0 };
      return { ...g, ...own, children };
    });
    const measured = {
      usage: sumOf(nodes.map((n) => n.usage)) || 0,
      cost: sumOf(nodes.map((n) => n.cost)) || 0,
    };
    const unknown = { usage: Math.max(0, total.usage - measured.usage), cost: Math.max(0, total.cost - measured.cost) };
    return { frame, nodes, total, measured, unknown, empty: !groups.length };
  }

  _prefetch() {}

  // Groups and devices with usage, sorted; devices without usage are left out and listed
  // under the diagram ("hidden").
  _visible(d) {
    const key = this._display;
    const pick = (n) => n[key] || 0;
    const used = (n) => (n.usage || 0) >= FLOW_MIN;
    const hidden = [];
    const groups = [];
    for (const g of d.nodes) {
      const zero = g.id ? (used(g) ? [] : [g]) : g.children.filter((ch) => !used(ch));
      if (zero.length) hidden.push({ name: g.name, names: zero.map((ch) => ch.name) });
      if (g.id ? !used(g) : zero.length === g.children.length) continue;
      groups.push({ ...g, children: g.children.filter(used).sort((a, b) => pick(b) - pick(a)) });
    }
    groups.sort((a, b) => pick(b) - pick(a));
    // max_devices: per area the largest devices; the rest together as "Other (n)".
    const limit = Math.max(0, Math.floor(Number(this._config.max_devices) || 0));
    let combined = 0;
    if (limit && !this._expandAll) {
      for (const g of groups) {
        if (g.children.length <= limit + 1) continue;
        const rest = g.children.slice(limit);
        g.children = [
          ...g.children.slice(0, limit),
          {
            key: `other:${g.key}`,
            name: t(this._hass, "flow_other", { count: rest.length }),
            other: true,
            names: rest.map((ch) => ch.name),
            usage: rest.reduce((a, ch) => a + (ch.usage || 0), 0),
            cost: rest.reduce((a, ch) => a + (ch.cost || 0), 0),
            color: g.color,
          },
        ];
        combined++;
      }
    }
    const unknown = d.unknown[key] >= FLOW_MIN || !groups.length
      ? { key: "unknown", name: t(this._hass, "unknown"), unknown: true, ...d.unknown, children: [] }
      : null;
    const expandable = limit > 0 && groups.some((g) => g.children.length > limit + 1 || g.children.some((ch) => ch.other));
    return { groups, unknown, hidden, hiddenCount: hidden.reduce((a, h) => a + h.names.length, 0), combined, expandable };
  }

  // Horizontal: columns (total → areas → devices) from left to right.
  _layout(d, { width, height: barHeight, slot }) {
    const key = this._display;
    const pick = (n) => n[key] || 0;
    const { groups, unknown } = this._visible(d);
    const middle = unknown ? [...groups, unknown] : groups;
    const deep = middle.some((n) => n.children.length);
    const total = Math.max(d.total[key] || 0, d.measured[key] || 0);

    const x = deep ? [0, Math.round(width * 0.295), Math.round(width * 0.59)] : [0, Math.round(width * 0.425)];
    const k = total > 0 ? barHeight / total : 0;
    const nodes = [];
    const bands = [];
    const place = (list, column, start = 0) => {
      let cursor = 0;
      for (const n of list) {
        cursor = Math.max(cursor, start ? n.minY ?? 0 : 0);
        const h = Math.max(pick(n) * k, 1.5);
        nodes.push({ ...n, x: x[column], y: cursor, h, column });
        n._node = nodes[nodes.length - 1];
        cursor += Math.max(h, slot) + FLOW_GAP;
      }
      return cursor;
    };
    let height = Math.max(barHeight, place(middle, 1));
    let offset = 0;
    for (const n of middle) {
      const h = pick(n) * k;
      bands.push({ from: [x[0] + FLOW_NODE, offset], to: [n._node.x, n._node.y], h, node: n._node, unknown: n.unknown });
      offset += h;
    }
    nodes.unshift({ key: "total", name: t(this._hass, "total"), x: 0, y: 0, h: Math.max(offset, 1.5), column: 0, total: true, ...d.total });
    if (deep) {
      const children = [];
      for (const g of middle) for (const ch of g.children) children.push(Object.assign(ch, { minY: g._node.y, parent: g._node }));
      height = Math.max(height, place(children, 2, 1));
      const used = new Map();
      for (const ch of children) {
        const h = pick(ch) * k;
        const parentOffset = used.get(ch.parent) || 0;
        used.set(ch.parent, parentOffset + h);
        bands.push({ from: [ch.parent.x + FLOW_NODE, ch.parent.y + parentOffset], to: [ch._node.x, ch._node.y], h, node: ch._node });
      }
    }
    return { nodes, bands, height, width, key };
  }

  _value(n) {
    const hass = this._hass;
    return this._display === "cost" ? money(hass, n.cost) : flowUsage(hass, n.usage);
  }

  // Vertical: total on top, areas in a row below it, then per area its devices as bars to
  // the right ("down, then right").
  _layoutVertical(d, { width, big }) {
    const key = this._display;
    const pick = (n) => n[key] || 0;
    const { groups, unknown } = this._visible(d);
    const middle = unknown ? [...groups, unknown] : groups;
    const gap = 6;
    const rowY = big ? 70 : 56;
    const sum = middle.reduce((a, n) => a + pick(n), 0);
    const k = sum > 0 ? (width - gap * Math.max(0, middle.length - 1)) / sum : 0;
    const ks = sum > 0 ? width / sum : 0; // the total bar spans the full width
    const nodes = [{ key: "total", name: t(this._hass, "total"), total: true, ...d.total, x: 0, y: 0, w: width, h: 6 }];
    const bands = [];
    const labels = [];
    let src = 0;
    let x = 0;
    for (const n of middle) {
      const w = Math.max(pick(n) * k, 2);
      const node = { ...n, x, y: rowY, w, h: 6 };
      nodes.push(node);
      n._node = node;
      const sw = pick(n) * ks;
      bands.push({ node, unknown: n.unknown, d: `M${src},6 C${src},${(6 + rowY) / 2} ${x},${(6 + rowY) / 2} ${x},${rowY} L${x + w},${rowY} C${x + w},${(6 + rowY) / 2} ${src + sw},${(6 + rowY) / 2} ${src + sw},6 Z` });
      // Areas get a heading below; only "Unknown" is named here, under its own bar.
      if (n.unknown) labels.push({ x: x + w, y: rowY + (big ? 22 : 18), node, text: n.name, value: this._value(n), end: true });
      src += sw;
      x += w + gap;
    }
    // Sections: per group a heading, then its devices as bars.
    const indent = big ? 22 : 16;
    const rowH = big ? 20 : 16;
    const leaves = groups.flatMap((g) => g.children);
    const maxLeaf = Math.max(0, ...leaves.map(pick));
    const kd = maxLeaf > 0 ? (width * 0.55 - indent) / maxLeaf : 0;
    const spines = [];
    let y = rowY + (big ? 46 : 38);
    for (const g of groups) {
      const head = g._node;
      labels.push({ x: 0, y: y + (big ? 13 : 11), node: head, text: g.name, value: this._value(g), heading: true });
      const top = y + (big ? 18 : 15);
      y = top;
      for (const ch of g.children) {
        const w = Math.max(pick(ch) * kd, 1.5);
        const node = { ...ch, parent: head, x: indent, y: y + (rowH - 10) / 2, w, h: 10 };
        nodes.push(node);
        labels.push({ x: indent + w + 6, y: y + rowH / 2 + (big ? 4.5 : 3.5), node, text: ch.name, value: this._value(ch) });
        spines.push({ node: head, d: `M5,${top - 2} V${y + rowH / 2 - 4} Q5,${y + rowH / 2} 9,${y + rowH / 2} H${indent}` });
        y += rowH;
      }
      y += big ? 14 : 10;
    }
    return { vertical: true, nodes, bands, labels, spines, height: y, width, key };
  }

  // The diagram; "card" is compact, "popup" is wide with full names.
  _sankey(d, view = "card") {
    const big = view === "popup";
    if (this._config.layout === "vertical") return this._sankeyVertical(d, view, big);
    const opts = big ? { width: 720, height: 300, slot: 18, max: 40 } : { width: FLOW_WIDTH, height: 200, slot: FLOW_SLOT, max: 22 };
    const layout = this._layout(d, opts);
    this._flows = { ...(this._flows || {}), [view]: layout };
    const band = (b) => {
      const [x1, y1] = b.from;
      const [x2, y2] = b.to;
      const mx = (x1 + x2) / 2;
      const h = Math.max(b.h, 0.8);
      const color = b.unknown ? "" : b.node.color || b.node.parent?.color || "";
      return `<path class="band ${b.unknown ? "unknown" : ""}" data-n="${nodesIndex(layout, b.node)}" ${color ? `style="fill:${color}"` : ""}
        d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2} L${x2},${y2 + h} C${mx},${y2 + h} ${mx},${y1 + h} ${x1},${y1 + h} Z"></path>`;
    };
    const node = (n, i) => {
      const color = n.unknown ? "" : n.color || n.parent?.color || "";
      const label = n.total
        ? ""
        : `<text class="flow-label" x="${n.x + FLOW_NODE + 4}" y="${n.y + Math.max(n.h, opts.slot - 4) / 2 + (big ? 4.5 : 3.5)}">${esc(shortLabel(n.name, opts.max))} <tspan class="flow-value">${esc(this._value(n))}</tspan></text>`;
      const clickable = big && n.id ? "clickable" : "";
      return `<g class="flow-node ${clickable}" data-n="${i}" ${clickable ? `data-entity="${esc(n.id)}"` : ""}>
        <rect class="node ${n.unknown ? "unknown" : ""}" x="${n.x}" y="${n.y}" width="${FLOW_NODE}" height="${n.h}" rx="1.5" ${color ? `style="fill:${color}"` : ""}></rect>${label}</g>`;
    };
    const svg = layout.bands.map(band).join("") + layout.nodes.map(node).join("");
    return `<div class="chart-wrap flow ${view}" data-view="${view}"${big ? "" : ` title="${esc(t(this._hass, "flow_expand"))}"`}>
      <svg class="flow-chart ${big ? "big" : ""}" viewBox="-2 -4 ${opts.width + 4} ${layout.height + 8}">${svg}</svg><div class="tip" hidden></div></div>`;
  }

  _sankeyVertical(d, view, big) {
    const width = big ? 720 : FLOW_WIDTH;
    const layout = this._layoutVertical(d, { width, big });
    this._flows = { ...(this._flows || {}), [view]: layout };
    const index = (node) => layout.nodes.indexOf(node);
    const colorOf = (n) => (n.unknown ? "" : n.color || n.parent?.color || "");
    const fill = (c) => (c ? `style="fill:${c}"` : "");
    const max = big ? 48 : 30;
    let svg = layout.bands
      .map((b) => `<path class="band ${b.unknown ? "unknown" : ""}" data-n="${index(b.node)}" ${fill(colorOf(b.node))} d="${b.d}"></path>`)
      .join("");
    svg += layout.spines
      .map((sp) => `<path class="spine" d="${sp.d}" ${colorOf(sp.node) ? `style="stroke:${colorOf(sp.node)}"` : ""}></path>`)
      .join("");
    svg += layout.nodes
      .map((n, i) => {
        const clickable = big && n.id ? "clickable" : "";
        return `<g class="flow-node ${clickable}" data-n="${i}" ${clickable ? `data-entity="${esc(n.id)}"` : ""}>
          <rect class="node ${n.unknown ? "unknown" : ""}" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="1.5" ${fill(colorOf(n))}></rect></g>`;
      })
      .join("");
    svg += layout.labels
      .map((l) => {
        const clickable = big && l.node.id ? "clickable" : "";
        return `<g class="flow-node ${clickable}" data-n="${index(l.node)}" ${clickable ? `data-entity="${esc(l.node.id)}"` : ""}>
          <text class="flow-label ${l.heading ? "flow-heading" : ""}" x="${l.x}" y="${l.y}"${l.end ? ` text-anchor="end"` : ""}>${esc(shortLabel(l.text, max))} <tspan class="flow-value">${esc(l.value)}</tspan></text></g>`;
      })
      .join("");
    return `<div class="chart-wrap flow ${view}" data-view="${view}"${big ? "" : ` title="${esc(t(this._hass, "flow_expand"))}"`}>
      <svg class="flow-chart vertical ${big ? "big" : ""}" viewBox="-2 -4 ${width + 4} ${layout.height + 8}">${svg}</svg><div class="tip" hidden></div></div>`;
  }

  // "Devices of 3 areas combined · Expand all" and "12 entities with no usage left out · Show".
  _hiddenNote(d) {
    const hass = this._hass;
    const { hidden, hiddenCount, combined, expandable } = this._visible(d);
    let html = "";
    if (expandable && (combined || this._expandAll)) {
      html += `<div class="flow-zero">${
        this._expandAll ? esc(t(hass, "flow_all_shown")) : esc(t(hass, "flow_combined", { count: combined }))
      } · <button class="link" data-expand>${t(hass, this._expandAll ? "flow_collapse" : "flow_expand_all")}</button></div>`;
    }
    if (!hiddenCount) return html;
    html += `<div class="flow-zero">${esc(t(hass, "flow_zero", { count: hiddenCount }))} · <button class="link" data-zero>${t(hass, this._showZero ? "flow_zero_hide" : "flow_zero_show")}</button></div>`;
    if (this._showZero) {
      html += `<div class="flow-zero-list">${hidden
        .map((h) => `<div><span class="flow-zero-area">${esc(h.name)}:</span> ${esc(h.names.join(", "))}</div>`)
        .join("")}</div>`;
    }
    return html;
  }

  _displayTabs() {
    const hass = this._hass;
    return `<span class="tabs small">${[["usage", t(hass, "usage")], ["cost", t(hass, "cost")]]
      .map(([value, label]) => `<button class="tab ${value === this._display ? "active" : ""}" data-display="${value}">${esc(label)}</button>`)
      .join("")}</span>`;
  }

  _summary(d) {
    const hass = this._hass;
    const key = this._display;
    const share = d.total[key] ? ` (${number(hass, (d.unknown[key] / d.total[key]) * 100, 0)}%)` : "";
    return `<div class="summary">
      <div><div class="label">${t(hass, "total")}</div><div class="big">${this._value(d.total)}</div><div class="sub">${
        key === "usage" ? money(hass, d.total.cost) : flowUsage(hass, d.total.usage)
      }</div></div>
      <div><div class="label">${t(hass, "measured")}</div><div class="big">${this._value(d.measured)}</div><div class="sub">${t(hass, "unknown")} ${this._value(d.unknown)}${share}</div></div>
    </div>`;
  }

  _popup(d) {
    const hass = this._hass;
    const opacity = Number(this._config.popup_opacity);
    const style = Number.isFinite(opacity) && this._config.popup_opacity !== "" && this._config.popup_opacity !== undefined
      ? ` style="--ec-popup-opacity: ${Math.min(100, Math.max(0, opacity))}%"`
      : "";
    return `<div class="flow-popup" data-close${style}>
      <div class="flow-dialog" role="dialog" aria-modal="true" aria-label="${esc(t(hass, "flow_title"))}">
        <div class="flow-dialog-head">
          <span class="name">${esc(contractLabel(hass, this._prefix))} · ${esc(t(hass, "flow_title"))} · ${esc(d.frame.label)}</span>
          ${this._displayTabs()}
          <button class="flow-close" data-close aria-label="${esc(t(hass, "close"))}"><ha-icon icon="mdi:close"></ha-icon></button>
        </div>
        ${this._summary(d)}
        ${this._sankey(d, "popup")}
        ${this._hiddenNote(d)}
      </div>
    </div>`;
  }

  _body() {
    const hass = this._hass;
    const frame = this._frame();
    let html = this._header(t(hass, "flow_title"), this._levelTabs(this._level));
    html += `<div class="nav-row">${this._nav(frame, "a")}<button class="link" data-today>${t(hass, "back_to_today")}</button></div>`;
    const status = this._status();
    if (status) return html + status;
    const d = this._data;
    if (d.empty) return html + `<div class="notice">${t(hass, "flow_empty")}</div>`;
    html += this._summary(d);
    html += `<div class="chart-head">${t(hass, "flow_head")}${this._displayTabs()}</div>`;
    html += this._sankey(d, "card");
    html += this._hiddenNote(d);
    if (this._expanded) html += this._popup(d);
    return html;
  }

  _setExpanded(open) {
    this._expanded = open;
    if (open && !this._onKey) {
      this._onKey = (ev) => ev.key === "Escape" && this._setExpanded(false);
      window.addEventListener("keydown", this._onKey);
    } else if (!open && this._onKey) {
      window.removeEventListener("keydown", this._onKey);
      this._onKey = null;
    }
    this._update();
  }

  disconnectedCallback() {
    if (this._onKey) window.removeEventListener("keydown", this._onKey);
    this._onKey = null;
    this._expanded = false;
  }

  _afterRender() {
    this._on(".tab[data-level]", (el) => {
      this._level = el.dataset.level;
      this._update();
    });
    this._on(".tab[data-display]", (el) => {
      this._display = el.dataset.display;
      this._update();
    });
    this._on("[data-zero]", () => {
      this._showZero = !this._showZero;
      this._update();
    });
    this._on("[data-expand]", () => {
      this._expandAll = !this._expandAll;
      this._update();
    });
    this._on(".nav-btn[data-nav]", (el) => {
      this._anchor = shiftAnchor(this._level, this._anchor, Number(el.dataset.step));
      this._update();
    });
    this._on("[data-today]", () => {
      this._anchor = new Date();
      this._update();
    });
    // The compact diagram opens the large view; there a device opens its details.
    this.shadowRoot.querySelector(".chart-wrap.flow.card")?.addEventListener("click", () => this._setExpanded(true));
    this.shadowRoot.querySelectorAll("[data-close]").forEach((el) =>
      el.addEventListener("click", (ev) => {
        if (ev.target === el || el.classList.contains("flow-close")) this._setExpanded(false);
      }),
    );
    this.shadowRoot.querySelectorAll(".flow-node.clickable").forEach((el) =>
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        const event = new Event("hass-more-info", { bubbles: true, composed: true });
        event.detail = { entityId: el.dataset.entity };
        this.dispatchEvent(event);
      }),
    );
    this.shadowRoot.querySelectorAll(".chart-wrap.flow").forEach((wrap) => this._bindFlowTips(wrap));
  }

  _bindFlowTips(wrap) {
    const hass = this._hass;
    const layout = this._flows?.[wrap.dataset.view];
    if (!layout) return;
    const d = this._data;
    const tip = wrap.querySelector(".tip");
    const svg = wrap.querySelector("svg");
    const show = (i, ev) => {
      const n = layout.nodes[i];
      if (!n) return;
      const rows = [
        [t(hass, "usage"), flowUsage(hass, n.usage), ""],
        [t(hass, "cost"), money(hass, n.cost), ""],
      ];
      if (!n.total && d.total.usage) rows.push([t(hass, "share"), `${number(hass, (n.usage / d.total.usage) * 100, 0)}%`, ""]);
      const names = n.other ? `<div class="tip-muted">${esc(shortLabel(n.names.join(", "), 120))}</div>` : "";
      tip.innerHTML = `<div class="tip-title">${esc(n.name)}</div>${tipRows(rows)}${names}`;
      tip.hidden = false;
      const rect = svg.getBoundingClientRect();
      positionTip(wrap, tip, ((ev.clientX - rect.left) / rect.width) * layout.width, layout.width);
      // Next to the pointer (the chart is tall): above it, or below near the top.
      const y = ev.clientY - wrap.getBoundingClientRect().top;
      tip.style.bottom = "auto";
      tip.style.top = `${y > tip.offsetHeight + 12 ? y - tip.offsetHeight - 10 : y + 14}px`;
    };
    wrap.querySelectorAll("[data-n]").forEach((el) => {
      const i = Number(el.dataset.n);
      el.addEventListener("pointerenter", (ev) => ev.pointerType === "mouse" && show(i, ev));
      el.addEventListener("pointermove", (ev) => ev.pointerType === "mouse" && show(i, ev));
    });
    wrap.addEventListener("pointerleave", () => (tip.hidden = true));
  }
}

function nodesIndex(layout, node) {
  return layout.nodes.indexOf(node);
}

function levelSchema(hass) {
  return {
    name: "level",
    selector: {
      select: {
        mode: "dropdown",
        options: ["day", "month", "year"].map((level) => ({ value: level, label: t(hass, level) })),
      },
    },
  };
}

// Editor for the extra cards: the schema comes from the card class.
class EnergyContractSimpleEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config || !this.schemaFor) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (schema) => t(this._hass, schema.labelKey || `editor_${schema.name}`);
      this._form.addEventListener("value-changed", (ev) => {
        const event = new Event("config-changed", { bubbles: true, composed: true });
        event.detail = { config: { ...this._config, ...ev.detail.value } };
        this.dispatchEvent(event);
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = this.schemaFor(this._hass, this._config);
    const data = { ...(this.defaults || {}), ...this._config };
    for (const key of ["range"]) if (data[key] !== undefined) data[key] = String(data[key]);
    this._form.data = data;
  }
}

const EXTRA_STYLE = `<style>
  ha-card { --series: var(--ec-accent, var(--energy-grid-consumption-color, #488fc2)); }
  ha-card.gas { --series: var(--ec-accent, var(--energy-gas-color, #8e021b)); }
  .s-main { fill: var(--series); background: var(--series); }
  .s-low { fill: var(--series); fill-opacity: 0.5; background: color-mix(in srgb, var(--series) 50%, transparent); }
  .s-prev { fill: var(--series); fill-opacity: 0.45; background: color-mix(in srgb, var(--series) 45%, transparent); }
  .nav-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 10px; }
  .nav { display: flex; align-items: center; gap: 6px; }
  .nav-row { position: relative; }
  .nav-label { font: inherit; font-size: 14px; font-weight: 500; min-width: 120px; text-align: center; border: none;
    background: none; color: var(--primary-text-color); cursor: pointer; padding: 4px 8px; border-radius: 12px;
    display: inline-flex; align-items: center; justify-content: center; gap: 4px; }
  .nav-label ha-icon { --mdc-icon-size: 16px; color: var(--secondary-text-color); }
  .nav-label:hover, .nav-label.open { background: var(--secondary-background-color); }
  .picker { position: absolute; top: calc(100% + 4px); left: 50%; transform: translateX(-50%); z-index: 3; width: 252px;
    background: var(--card-background-color, var(--ha-card-background, #fff)); border: 1px solid var(--divider-color);
    border-radius: 12px; padding: 8px; box-shadow: 0 4px 16px rgba(0, 0, 0, 0.2); }
  .picker-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }
  .picker-title { font: inherit; font-size: 14px; font-weight: 500; border: none; background: none; color: var(--primary-text-color);
    cursor: pointer; padding: 4px 10px; border-radius: 12px; }
  .picker-title:not(:disabled):hover { background: var(--secondary-background-color); }
  .picker-title:disabled { cursor: default; }
  .picker-grid { display: grid; gap: 2px; }
  .picker-grid.cols-7 { grid-template-columns: repeat(7, 1fr); }
  .picker-grid.cols-3 { grid-template-columns: repeat(3, 1fr); }
  .picker-grid .wd { font-size: 11px; color: var(--secondary-text-color); text-align: center; padding: 2px 0; }
  .cell { font: inherit; font-size: 13px; border: none; background: none; color: var(--primary-text-color); cursor: pointer;
    padding: 7px 0; border-radius: 8px; }
  .cell:not(:disabled):hover { background: var(--secondary-background-color); }
  .cell.today { box-shadow: inset 0 0 0 1px var(--divider-color); }
  .cell.selected { background: var(--accent); color: var(--text-primary-color, #fff); }
  .cell:disabled { color: var(--disabled-text-color, #bdbdbd); cursor: default; }
  .is-loading .summary, .is-loading .compare-table, .is-loading .chart-wrap, .is-loading .chart-head { opacity: 0.45; transition: opacity 0.2s; }
  .chart-head .tabs.small { margin-left: auto; }
  .flow-chart { display: block; width: 100%; height: auto; overflow: visible; }
  .flow-chart .band { fill: var(--series); fill-opacity: 0.3; transition: fill-opacity 0.15s; }
  .flow-chart .band:hover { fill-opacity: 0.5; }
  .flow-chart .band.unknown { fill: var(--secondary-text-color); fill-opacity: 0.18; }
  .flow-chart .node { fill: var(--series); }
  .flow-chart .node.unknown { fill: var(--secondary-text-color); }
  .flow-chart .flow-node.clickable { cursor: pointer; }
  .flow-chart .flow-label { font-size: 10.5px; fill: var(--primary-text-color); paint-order: stroke;
    stroke: var(--card-background-color, var(--ha-card-background, #1c1c1c)); stroke-width: 3px; stroke-linejoin: round; }
  .flow-chart .flow-value { fill: var(--secondary-text-color); }
  ha-card[style*="--ec-one"] .flow-chart .node:not(.unknown), ha-card[style*="--ec-one"] .flow-chart .band:not(.unknown) { fill: var(--ec-one); }
  ha-card[style*="--ec-two"] .flow-chart .node.unknown { fill: var(--ec-two); }
  ha-card[style*="--ec-two"] .flow-chart .band.unknown { fill: var(--ec-two); fill-opacity: 0.35; }
  .flow-chart .spine { fill: none; stroke: var(--series); stroke-opacity: 0.45; stroke-width: 2; }
  ha-card[style*="--ec-one"] .flow-chart .spine { stroke: var(--ec-one); }
  .flow-chart.vertical .flow-label { stroke-width: 0; }
  .flow-chart .flow-heading { font-weight: 500; }
  .flow-zero { font-size: 12px; color: var(--secondary-text-color); margin-top: 8px; }
  .flow-zero .link { font-size: 12px; padding: 0; }
  .flow-zero-list { font-size: 12px; color: var(--secondary-text-color); margin-top: 4px; line-height: 1.5; }
  .flow-zero-area { color: var(--primary-text-color); }
  .flow-chart.big .flow-label { font-size: 13px; stroke-width: 3.5px; }
  .chart-wrap.flow.card { cursor: zoom-in; }
  .flow-popup { position: fixed; inset: 0; z-index: 10; background: rgba(0, 0, 0, 0.55); display: flex;
    align-items: center; justify-content: center; padding: 16px; }
  .flow-dialog { width: min(960px, 100%); max-height: calc(100vh - 32px); overflow: auto; box-sizing: border-box;
    /* The page colour (solid; card backgrounds can be see-through), with optional popup_opacity. */
    background: color-mix(in srgb, var(--primary-background-color, var(--card-background-color, #1c1c1c)) var(--ec-popup-opacity, 100%), transparent);
    color: var(--primary-text-color);
    border-radius: var(--ha-card-border-radius, 12px); padding: 16px 20px 20px; box-shadow: 0 8px 32px rgba(0, 0, 0, 0.4);
  }
  .flow-dialog-head { display: flex; align-items: center; gap: 12px; }
  .flow-dialog-head .name { flex: 1; font-size: 16px; }
  .flow-close { border: none; background: none; color: var(--secondary-text-color); cursor: pointer; padding: 4px;
    border-radius: 50%; display: inline-flex; }
  .flow-close:hover { background: var(--secondary-background-color); }
  .flow-dialog .chart-wrap.flow { margin-top: 12px; }
  .spinner { display: inline-block; width: 12px; height: 12px; border: 2px solid var(--divider-color);
    border-top-color: var(--accent); border-radius: 50%; animation: spin 0.8s linear infinite; vertical-align: -2px; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .nav-btn { font: inherit; font-size: 18px; line-height: 1; border: none; background: none; color: var(--primary-text-color);
    cursor: pointer; padding: 2px 10px; border-radius: 12px; }
  .nav-btn:disabled { color: var(--disabled-text-color, #bdbdbd); cursor: default; }
  .nav-btn:not(:disabled):hover, .link:hover { background: var(--secondary-background-color); }
  .nav-title { display: inline-flex; align-items: center; font-size: 13px; color: var(--secondary-text-color); min-width: 80px; }
  .nav-title .dot { margin: 0 6px 0 0; }
  .link { font: inherit; font-size: 12px; border: none; background: none; color: var(--accent); cursor: pointer;
    padding: 4px 8px; border-radius: 12px; }
  .summary { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin: 12px 0 4px; }
  .summary .label { margin-top: 0; }
  .big { font-size: 24px; font-weight: 500; line-height: 1.3; }
  .sub { font-size: 12px; color: var(--secondary-text-color); }
  .summary .wide { grid-column: 1 / -1; }
  .compare-table .sum-row td { font-weight: 500; }
  .compare-table td { white-space: nowrap; }
  .compare-table .pct { font-size: 11px; }
  .compare-table { width: 100%; border-collapse: collapse; margin: 12px 0 4px; font-size: 13px; }
  .compare-table th { font-weight: 400; color: var(--secondary-text-color); text-align: right; padding: 4px; font-size: 12px; }
  .compare-table th:first-child, .compare-table td:first-child { text-align: left; }
  .compare-table td { text-align: right; padding: 4px; border-top: 1px solid var(--divider-color); }
  .compare-table th .dot { margin: 0 4px 0 0; }
  .compare-table .down { color: var(--success-color, #43a047); }
  .compare-table .up { color: var(--error-color, #db4437); }
  .chart .line { fill: none; stroke: var(--series); stroke-width: 1.5; stroke-linejoin: round; }
  .chart .line.dashed { stroke-dasharray: 4 3; stroke-opacity: 0.6; }
  .chart .line-area { fill: var(--series); fill-opacity: 0.15; stroke: none; }
  .chart .line-hit { fill: transparent; cursor: crosshair; }
  .chart .hover-line { stroke: var(--secondary-text-color); stroke-width: 0.5; stroke-dasharray: 2 2; }
  .chart .hover-dot { fill: var(--series); stroke: var(--card-background-color, #fff); stroke-width: 1; }
  ha-card[style*="--ec-one"] .s-main { fill: var(--ec-one); background: var(--ec-one); }
  ha-card[style*="--ec-one"] .chart .line:not(.dashed) { stroke: var(--ec-one); }
  ha-card[style*="--ec-one"] .chart .line-area, ha-card[style*="--ec-one"] .chart .hover-dot { fill: var(--ec-one); }
  ha-card[style*="--ec-two"] .s-prev, ha-card[style*="--ec-two"] .s-low { fill: var(--ec-two); fill-opacity: 1; background: var(--ec-two); }
  ha-card[style*="--ec-two"] .chart .line.dashed { stroke: var(--ec-two); stroke-opacity: 1; }
</style>`;

// ---------------------------------------------------------------------------
// Registration
// ---------------------------------------------------------------------------

const EXTRA_CARDS = [
  ["energy-contract-archive-card", EnergyContractArchiveCard, "archive_title", "archive_description"],
  ["energy-contract-compare-card", EnergyContractCompareCard, "compare_title", "compare_description"],
  ["energy-contract-trend-card", EnergyContractTrendCard, "trend_title", "trend_description"],
  ["energy-contract-live-card", EnergyContractLiveCard, "live_title", "live_description"],
  ["energy-contract-flow-card", EnergyContractFlowCard, "flow_title", "flow_description"],
];

if (!customElements.get("energy-contract-card")) {
  customElements.define("energy-contract-card", EnergyContractCard);
  customElements.define("energy-contract-card-editor", EnergyContractCardEditor);
  customElements.define("energy-contract-simple-editor", EnergyContractSimpleEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "energy-contract-card",
    name: "DSMR Energy/Gas Costs",
    description: STRINGS.nl.card_description,
    preview: true,
    documentationURL: "https://github.com/poudenes/DSMR-Integration-HA",
  });
  for (const [tag, cls, title, description] of EXTRA_CARDS) {
    customElements.define(tag, cls);
    window.customCards.push({
      type: tag,
      name: `DSMR Energy/Gas Costs – ${STRINGS.nl[title]}`,
      description: STRINGS.nl[description],
      preview: true,
      documentationURL: "https://github.com/poudenes/DSMR-Integration-HA",
    });
  }
  console.info(`%c ENERGY-CONTRACT-CARD %c ${CARD_VERSION} `, "background:#488fc2;color:#fff", "");
}
