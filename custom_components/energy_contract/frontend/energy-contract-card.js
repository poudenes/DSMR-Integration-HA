/*
 * energy-contract-card — bundled with the "DSMR Energy/Gas Costs" integration.
 *
 * Overview of one contract: total for today / this month / this year, split into
 * electricity, gas and fixed costs, comparison with the same period last year,
 * a forecast for this month and this year, and monthly bars (this year vs last year).
 * Plain web component, no build step; colours come from the HA theme.
 */

const CARD_VERSION = "0.3.1";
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
      ws(new Date(year - 1, 0, 1), now, [total], "month"),
      ws(addDays(sameDayLastYear, -32), now, [total, elec, gas], "day"),
      ws(sameDayLastYear, addDays(sameDayLastYear, 1), [total, elec, gas], "hour"),
      ws(startOfDay(now), now, [elec, gas], "hour"),
    ]);

    const monthly = { [year - 1]: Array(12).fill(null), [year]: Array(12).fill(null) };
    for (const row of months[total] || []) {
      const start = rowStart(row);
      if (monthly[start.getFullYear()]) monthly[start.getFullYear()][start.getMonth()] = row.change ?? 0;
    }
    const daily = (id) => {
      const map = new Map();
      for (const row of days[id] || []) map.set(dayKey(rowStart(row)), row.change ?? 0);
      return map;
    };
    const byHour = (...series) =>
      series.flat().map((row) => ({ hour: rowStart(row).getHours(), change: row.change ?? 0 }));
    return {
      year,
      monthly,
      total: daily(total),
      elec: daily(elec),
      gas: daily(gas),
      hourly: byHour(hours[total] || []),
      // Electricity + gas only: fixed costs are booked at 00:00 and would dwarf the other hours.
      hourlyVariable: byHour(hours[elec] || [], hours[gas] || []),
      hourlyVariableToday: byHour(hoursToday[elec] || [], hoursToday[gas] || []),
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
      this.shadowRoot.innerHTML = `${STYLE}<ha-card><div class="content"><div class="notice">${message}</div></div></ha-card>`;
      return;
    }

    const now = new Date();
    const total = stateNumber(hass, totalId);
    const parts = [
      { key: "elec", id: this._eid(`kosten_stroom_${p}`), color: "var(--energy-grid-consumption-color, #488fc2)" },
      { key: "gas", id: this._eid(`kosten_gas_${p}`), color: "var(--energy-gas-color, #8e021b)" },
      { key: "fixed", id: this._eid(`kosten_vast_${p}`), color: "var(--secondary-text-color, #727272)" },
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

    let html = `${STYLE}<ha-card><div class="content">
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
        this._update();
      }),
    );
    this.shadowRoot.querySelectorAll(".clickable").forEach((el) =>
      el.addEventListener("click", () => this._moreInfo(el.dataset.entity)),
    );
  }

  _periodChart(forecast) {
    const hass = this._hass;
    const s = this._stats;
    const now = new Date();
    const y = now.getFullYear();
    const m = now.getMonth();
    const d = now.getDate();
    const shortDate = (year, month, day) => `${day} ${monthName(hass, month, "short")} ${year}`;

    if (this._period === "day") {
      const current = Array(24).fill(null);
      let counted = 0;
      for (const h of s.hourlyVariableToday) {
        current[h.hour] = (current[h.hour] || 0) + h.change;
        counted += h.change;
      }
      const elecNow = stateNumber(hass, this._eid("kosten_stroom_vandaag"));
      const gasNow = stateNumber(hass, this._eid("kosten_gas_vandaag"));
      if (elecNow !== null || gasNow !== null) {
        current[now.getHours()] = Math.max(0, (elecNow || 0) + (gasNow || 0) - counted);
      }
      const previous = Array(24).fill(null);
      for (const h of s.hourlyVariable) previous[h.hour] = (previous[h.hour] || 0) + h.change;
      return this._chart({
        head: t(hass, "per_hour_variable"),
        legendCur: t(hass, "today"),
        legendPrev: shortDate(y - 1, m, d),
        current,
        previous,
        label: (i) => (i % 3 === 0 ? String(i) : ""),
        title: (i, year) => `${String(i).padStart(2, "0")}:00 ${year === y ? t(hass, "today") : shortDate(y - 1, m, d)}`,
      });
    }

    if (this._period === "month") {
      const n = daysInMonth(y, m);
      const current = Array(n).fill(null);
      const previous = Array(n).fill(null);
      for (let day = 1; day <= n; day++) {
        if (day < d && s.total.has(dayKey(new Date(y, m, day)))) current[day - 1] = s.total.get(dayKey(new Date(y, m, day)));
        const key = dayKey(new Date(y - 1, m, day));
        if (day <= daysInMonth(y - 1, m) && s.total.has(key)) previous[day - 1] = s.total.get(key);
      }
      const dayNow = stateNumber(hass, this._eid("kosten_totaal_vandaag"));
      if (dayNow !== null) current[d - 1] = dayNow;
      return this._chart({
        head: t(hass, "per_day"),
        legendCur: `${monthName(hass, m, "short")} ${y}`,
        legendPrev: `${monthName(hass, m, "short")} ${y - 1}`,
        current,
        previous,
        projectedIndex: d - 1,
        projected: forecast ? forecast.day : null,
        label: (i) => ([0, 4, 9, 14, 19, 24, 29].includes(i) ? String(i + 1) : ""),
        title: (i, year) => shortDate(year, m, i + 1),
      });
    }

    const current = s.monthly[y] ? s.monthly[y].slice() : Array(12).fill(null);
    const monthNow = stateNumber(hass, this._eid("kosten_totaal_deze_maand"));
    if (monthNow !== null) current[m] = monthNow;
    return this._chart({
      head: t(hass, "per_month"),
      legendCur: String(y),
      legendPrev: String(y - 1),
      current,
      previous: s.monthly[y - 1] || Array(12).fill(null),
      projectedIndex: m,
      projected: forecast ? forecast.month : null,
      label: (i) => monthName(hass, i, "narrow"),
      title: (i, year) => `${monthName(hass, i)} ${year}`,
    });
  }

  _chart({ head, legendCur, legendPrev, current, previous, projectedIndex = null, projected = null, label, title }) {
    const hass = this._hass;
    const y = new Date().getFullYear();
    const n = current.length;
    const values = [...current, ...previous, projected].filter((v) => v !== null && v !== undefined);
    const max = Math.max(0.01, ...values);
    const height = 100;
    const width = 360;
    const scale = (v) => Math.max(0, (v / max) * height);
    const col = width / n;
    const bar = Math.max(1.5, col * 0.38);
    const gap = Math.max(0.5, col * 0.04);
    const fmt = (v) => money(hass, v, 2);
    let bars = "";
    for (let i = 0; i < n; i++) {
      const x = i * col + (col - 2 * bar - gap) / 2;
      const prev = previous[i];
      const cur = current[i];
      if (prev !== null && prev !== undefined) {
        bars += `<rect class="bar-prev" x="${x}" y="${height - scale(prev)}" width="${bar}" height="${scale(prev)}" rx="1.5"><title>${esc(title(i, y - 1))}: ${fmt(prev)}</title></rect>`;
      }
      const xc = x + bar + gap;
      if (i === projectedIndex && projected !== null && cur !== null && projected > cur) {
        bars += `<rect class="bar-forecast" x="${xc + 0.5}" y="${height - scale(projected)}" width="${Math.max(0.5, bar - 1)}" height="${scale(projected) - scale(cur)}" rx="1.5"><title>≈ ${fmt(projected)}</title></rect>`;
      }
      if (cur !== null && cur !== undefined) {
        bars += `<rect class="bar-cur" x="${xc}" y="${height - scale(cur)}" width="${bar}" height="${scale(cur)}" rx="1.5"><title>${esc(title(i, y))}: ${fmt(cur)}</title></rect>`;
      }
      const text = label(i);
      if (text) bars += `<text x="${i * col + col / 2}" y="${height + 14}" text-anchor="middle">${esc(text)}</text>`;
    }
    return `<div class="chart-head">${esc(head)}
        <span class="dot cur"></span>${esc(legendCur)}<span class="dot prev"></span>${esc(legendPrev)}</div>
      <svg class="chart" viewBox="0 0 ${width} ${height + 20}" role="img" aria-label="${esc(head)}">${bars}</svg>`;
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
  ha-card { overflow: hidden; }
  .content { padding: 16px; color: var(--primary-text-color); }
  .notice { color: var(--secondary-text-color); font-size: 14px; }
  .header { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .name { display: flex; align-items: center; gap: 6px; font-size: 14px; color: var(--secondary-text-color); min-width: 0; }
  .name ha-icon { --mdc-icon-size: 18px; }
  .tabs { display: flex; gap: 2px; flex-shrink: 0; }
  .tab { font: inherit; font-size: 12px; border: none; background: none; color: var(--secondary-text-color);
    padding: 4px 10px; border-radius: 12px; cursor: pointer; }
  .tab.active { background: rgba(var(--rgb-primary-color, 3, 169, 244), 0.15); color: var(--primary-color); }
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
  .dot.cur { background: var(--energy-grid-consumption-color, #488fc2); }
  .dot.prev { background: var(--energy-grid-consumption-color, #488fc2); opacity: 0.35; }
  .tile { background: var(--secondary-background-color); border-radius: 8px; padding: 10px 12px; margin: 14px 0; }
  .tile-label { font-size: 12px; color: var(--secondary-text-color); }
  .tile-value { font-size: 20px; font-weight: 500; }
  .tile-sub { font-size: 11px; color: var(--secondary-text-color); }
  .chart-head { font-size: 12px; color: var(--secondary-text-color); margin: 14px 0 4px; display: flex; align-items: center; }
  .chart { width: 100%; height: auto; display: block; }
  .chart text { font-size: 10px; fill: var(--secondary-text-color); }
  .bar-cur { fill: var(--energy-grid-consumption-color, #488fc2); }
  .bar-prev { fill: var(--energy-grid-consumption-color, #488fc2); fill-opacity: 0.35; }
  .bar-forecast { fill: none; stroke: var(--energy-grid-consumption-color, #488fc2); stroke-dasharray: 3 2; stroke-width: 1; }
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
      this._form.computeLabel = (schema) => t(this._hass, `editor_${schema.name}`);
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

if (!customElements.get("energy-contract-card")) {
  customElements.define("energy-contract-card", EnergyContractCard);
  customElements.define("energy-contract-card-editor", EnergyContractCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "energy-contract-card",
    name: "DSMR Energy/Gas Costs",
    description: STRINGS.nl.card_description,
    preview: true,
    documentationURL: "https://github.com/poudenes/DSMR-Integration-HA",
  });
  console.info(`%c ENERGY-CONTRACT-CARD %c ${CARD_VERSION} `, "background:#488fc2;color:#fff", "");
}
