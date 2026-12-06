"""Tests for the config flow."""

from __future__ import annotations

from typing import Any

import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.energy_contract.const import (
    CONF_NAME,
    CONF_TARIFF_HISTORY,
    CONF_TARIFFS_CONFIRMED,
    DOMAIN,
)

from .conftest import (
    CONTRACT,
    ELEC_TARIFFS,
    ENTITY_GAS,
    ENTITY_LOW,
    ENTITY_NORMAL,
    GAS_TARIFFS,
    SOURCES,
    TARIFFS,
    make_entry,
    set_meters,
)


async def _start(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def _to_contract_step(hass: HomeAssistant) -> dict[str, Any]:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], SOURCES)
    assert result["step_id"] == "electricity"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], ELEC_TARIFFS)
    assert result["step_id"] == "gas"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], GAS_TARIFFS)
    assert result["step_id"] == "contract"
    return result


async def test_full_flow(hass: HomeAssistant) -> None:
    """All four steps create an entry with name in data and the rest in options."""
    set_meters(hass)
    result = await _to_contract_step(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "  3 jaar Zeker ", **CONTRACT}
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "3 jaar Zeker"
    assert result["data"] == {CONF_NAME: "3 jaar Zeker"}
    entry = result["result"]
    assert entry.unique_id == "3_jaar_zeker"

    options = entry.options
    for key, value in {**SOURCES, **TARIFFS, **CONTRACT}.items():
        assert options[key] == value
    # Negative tax reduction is allowed and kept as entered.
    assert options["elec_tax_reduction_day"] == -1.740245
    assert options[CONF_TARIFF_HISTORY] == [{"valid_from": "2025-05-24", "values": TARIFFS}]
    assert CONF_TARIFFS_CONFIRMED in options


async def test_tariffs_rounded_to_six_decimals(hass: HomeAssistant) -> None:
    """Extra decimals are rounded on save."""
    set_meters(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], SOURCES)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**ELEC_TARIFFS, "elec_tax": 0.12286349}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], GAS_TARIFFS)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Test", "start_date": "2026-01-01"}
    )
    await hass.async_block_till_done()
    assert result["result"].options["elec_tax"] == 0.122863


async def test_negative_value_rejected_for_normal_tariff(hass: HomeAssistant) -> None:
    """Only the tax reduction may be negative (selector min=0 elsewhere)."""
    set_meters(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], SOURCES)
    with pytest.raises(Exception):  # noqa: B017 - schema validation error
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {**ELEC_TARIFFS, "elec_tax": -0.1}
        )


@pytest.mark.parametrize(
    ("setup", "user_input", "errors"),
    [
        (
            lambda hass: hass.states.async_set(ENTITY_GAS, "200", {"unit_of_measurement": "L"}),
            SOURCES,
            {"source_gas": "wrong_unit_gas"},
        ),
        (
            lambda hass: hass.states.async_set(ENTITY_NORMAL, "1", {"unit_of_measurement": "Wh"}),
            SOURCES,
            {"source_elec_normal": "wrong_unit_energy"},
        ),
        (
            lambda hass: hass.states.async_set(ENTITY_LOW, "unavailable", {"unit_of_measurement": "kWh"}),
            SOURCES,
            {"source_elec_low": "not_numeric"},
        ),
        (
            lambda hass: hass.states.async_set(ENTITY_LOW, "abc", {"unit_of_measurement": "kWh"}),
            SOURCES,
            {"source_elec_low": "not_numeric"},
        ),
        (
            lambda hass: hass.states.async_remove(ENTITY_GAS),
            SOURCES,
            {"source_gas": "entity_not_found"},
        ),
        (
            lambda hass: None,
            {**SOURCES, "source_elec_low": ENTITY_NORMAL},
            {"source_elec_low": "same_source"},
        ),
    ],
)
async def test_source_validation(hass: HomeAssistant, setup, user_input, errors) -> None:
    """Unit, numeric state, existence and distinct sources are validated."""
    set_meters(hass)
    setup(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == errors


@pytest.mark.parametrize(
    ("user_input", "errors"),
    [
        ({CONF_NAME: "Test", "start_date": "2026-01-01", "end_date": "2025-12-31"}, {"end_date": "end_before_start"}),
        ({CONF_NAME: "Test", "start_date": "2026-01-01", "end_date": "2026-01-01"}, {"end_date": "end_before_start"}),
        ({CONF_NAME: "!!!", "start_date": "2026-01-01"}, {CONF_NAME: "invalid_name"}),
    ],
)
async def test_contract_validation(hass: HomeAssistant, user_input, errors) -> None:
    """Dates and name are validated."""
    set_meters(hass)
    result = await _to_contract_step(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors


async def test_duplicate_name(hass: HomeAssistant) -> None:
    """A second contract with the same name is refused; another name is fine."""
    set_meters(hass)
    make_entry().add_to_hass(hass)
    result = await _to_contract_step(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "3 Jaar zeker", "start_date": "2026-01-01"}
    )
    assert result["errors"] == {CONF_NAME: "already_configured"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Nieuw contract", "start_date": "2028-05-25"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2
