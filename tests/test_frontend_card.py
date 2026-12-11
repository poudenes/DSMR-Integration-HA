"""Tests for serving and registering the bundled Lovelace card."""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.energy_contract.frontend_card import (
    CARD_FILENAME,
    CARD_PATH,
    CARD_URL_BASE,
    DATA_CARD_REGISTERED,
    async_register_card,
)

from .conftest import set_meters, setup_entry

COMPONENT = Path(__file__).parent.parent / "custom_components" / "energy_contract"


def test_card_file_present_and_version_matches_manifest() -> None:
    """The card ships with the integration and reports the same version."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    match = re.search(r'const CARD_VERSION = "([^"]+)"', card)
    assert match is not None
    assert match.group(1) == manifest["version"]
    assert 'customElements.define("energy-contract-card"' in card
    for tag in ("archive", "compare", "trend", "live"):
        assert f'"energy-contract-{tag}-card"' in card



def test_cards_support_accent_color() -> None:
    """Every card offers accent_color in its editor and applies it to ha-card."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    assert 'name: "accent_color"' in card
    assert card.count("${accentStyle(") == 2
    assert "${this._cardStyle()}" in card
    assert "editor_accent_color" in card


def test_cards_show_own_fixed_costs() -> None:
    """Extra cards scale the contract's fixed costs to their own energy type."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    assert 'attributes?.[this._gas ? "gas" : "electricity"]' in card
    assert card.count("this._ownFixed(") == 3


def test_series_colours() -> None:
    """Compare and trend (periods) and archive (normal / low) offer their own series colours."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    assert card.count("static seriesColors = true") == 4
    assert card.count('seriesColorSchema("period")') == 2
    assert card.count('seriesColorSchema("tariff")') == 1
    assert card.count('seriesColorSchema("flow")') == 1
    for kind in ("period", "tariff", "flow"):
        for n in ("one", "two"):
            assert card.count(f"editor_color_{n}_{kind}:") == 2
    assert card.count("schema.labelKey ||") == 2


def test_flow_card() -> None:
    """The flow (Sankey) card is registered and finds energy sensors per area with statistics."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    assert '["energy-contract-flow-card", EnergyContractFlowCard, "flow_title", "flow_description"]' in card
    assert '"recorder/list_statistic_ids"' in card
    assert "statIds.has(id)" in card  # sensors without statistics (duplicates, helpers) are skipped
    assert "v < 0 || v > maxStep" in card  # meter glitches are ignored
    assert 'this._sankey(d, "popup")' in card  # large view on click
    assert 'this._config.layout === "vertical"' in card  # vertical layout
    assert "_hiddenNote(d)" in card  # devices without usage are listed, not drawn
    assert "this._config.max_devices" in card and "data-expand" in card  # combine and expand all
    assert "colorOf(areaId, hass.areas?.[areaId]?.name" in card  # colours per area id or name
    assert "device?.name_by_user || device?.name" in card  # device name, not "Consumption [kWh]"
    for key in ("flow_title", "flow_empty", "unknown", "measured", "editor_areas", "editor_exclude"):
        assert card.count(f"  {key}:") == 2


def test_time_format_option() -> None:
    """Every card offers time_format (auto / 24 / 12) and formats hours with it."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    assert card.count("timeSchema(hass)") == 3  # definition, main card editor, extra cards editor
    assert "pad2(" not in card.split("function timeFrame")[1]  # no hard-coded 24h hours left
    for key in ("editor_time_format", "time_auto", "time_24", "time_12"):
        assert card.count(f"{key}:") == 2


def test_main_card_breakdown_colours() -> None:
    """The main card lets the user colour electricity, gas and fixed costs."""
    card = (CARD_PATH / CARD_FILENAME).read_text(encoding="utf-8")
    for key in ("elec_color", "gas_color", "fixed_color"):
        assert f'name: "{key}"' in card
        assert f"cssColor(c.{key})" in card
        assert card.count(f"editor_{key}:") == 2


async def test_card_registered_once(hass: HomeAssistant) -> None:
    """With http and frontend running the card is served and added to dashboards."""
    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await async_register_card(hass)
        await async_register_card(hass)

    hass.http.async_register_static_paths.assert_awaited_once()
    (config,) = hass.http.async_register_static_paths.await_args.args[0]
    assert config.url_path == CARD_URL_BASE
    assert Path(config.path) == CARD_PATH
    add_js.assert_called_once()
    url = add_js.call_args.args[1]
    assert url.startswith(f"{CARD_URL_BASE}/{CARD_FILENAME}?v=")
    assert hass.data[DATA_CARD_REGISTERED] is True


async def test_card_skipped_without_frontend(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Setup still works when the frontend is not available (tests, safe mode)."""
    set_meters(hass)
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await setup_entry(hass, entry)
    add_js.assert_not_called()
    assert not hass.data.get(DATA_CARD_REGISTERED)
    assert hass.states.get("sensor.3_jaar_zeker_kosten_totaal_deze_maand") is not None
