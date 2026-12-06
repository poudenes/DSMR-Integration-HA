"""Constants for the Energy Contract integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "energy_contract"

# --- Step 1: source sensors (cumulative meter readings) ---
CONF_SOURCE_ELEC_NORMAL: Final = "source_elec_normal"
CONF_SOURCE_ELEC_LOW: Final = "source_elec_low"
CONF_SOURCE_GAS: Final = "source_gas"

# --- Step 2: electricity tariffs (incl. VAT) ---
CONF_ELEC_DELIVERY_NORMAL: Final = "elec_delivery_normal"  # EUR/kWh
CONF_ELEC_DELIVERY_LOW: Final = "elec_delivery_low"  # EUR/kWh
CONF_ELEC_TAX: Final = "elec_tax"  # EUR/kWh
CONF_ELEC_ODE: Final = "elec_ode"  # EUR/kWh
CONF_ELEC_FIXED_MONTH: Final = "elec_fixed_month"  # EUR/month
CONF_ELEC_GRID_DAY: Final = "elec_grid_day"  # EUR/day
CONF_ELEC_TAX_REDUCTION_DAY: Final = "elec_tax_reduction_day"  # EUR/day, negative

# --- Step 3: gas tariffs (incl. VAT) ---
CONF_GAS_DELIVERY: Final = "gas_delivery"  # EUR/m3
CONF_GAS_TAX: Final = "gas_tax"  # EUR/m3
CONF_GAS_ODE: Final = "gas_ode"  # EUR/m3
CONF_GAS_FIXED_MONTH: Final = "gas_fixed_month"  # EUR/month
CONF_GAS_GRID_DAY: Final = "gas_grid_day"  # EUR/day

# --- Step 4: contract ---
CONF_NAME: Final = "name"
CONF_SUPPLIER: Final = "supplier"
CONF_START_DATE: Final = "start_date"
CONF_END_DATE: Final = "end_date"

# --- Options ---
CONF_TARIFF_HISTORY: Final = "tariff_history"
# Last time the tariffs were saved (changed or not); clears the 1 January repair.
CONF_TARIFFS_CONFIRMED: Final = "tariffs_confirmed"

SOURCE_KEYS: Final = (
    CONF_SOURCE_ELEC_NORMAL,
    CONF_SOURCE_ELEC_LOW,
    CONF_SOURCE_GAS,
)

ELEC_TARIFF_KEYS: Final = (
    CONF_ELEC_DELIVERY_NORMAL,
    CONF_ELEC_DELIVERY_LOW,
    CONF_ELEC_TAX,
    CONF_ELEC_ODE,
    CONF_ELEC_FIXED_MONTH,
    CONF_ELEC_GRID_DAY,
    CONF_ELEC_TAX_REDUCTION_DAY,
)

GAS_TARIFF_KEYS: Final = (
    CONF_GAS_DELIVERY,
    CONF_GAS_TAX,
    CONF_GAS_ODE,
    CONF_GAS_FIXED_MONTH,
    CONF_GAS_GRID_DAY,
)

TARIFF_KEYS: Final = ELEC_TARIFF_KEYS + GAS_TARIFF_KEYS

# Tariff input precision. HA's NumberSelector rejects steps below 0.001, so
# the input accepts any value and is rounded to TARIFF_DECIMALS on save.
TARIFF_DECIMALS: Final = 6
TARIFF_STEP: Final = "any"

# Sanity limits for a single meter update (protects against bogus first values)
MAX_DELTA_KWH: Final = 50.0
MAX_DELTA_M3: Final = 20.0

# Contract expiry warning threshold
EXPIRY_WARNING_DAYS: Final = 60
