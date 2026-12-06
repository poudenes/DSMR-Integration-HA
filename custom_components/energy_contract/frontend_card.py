"""Serve and register the bundled Lovelace card (energy-contract-card)."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_FILENAME = "energy-contract-card.js"
CARD_URL_BASE = f"/{DOMAIN}_static"
CARD_PATH = Path(__file__).parent / "frontend"

DATA_CARD_REGISTERED = f"{DOMAIN}_card_registered"


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card file and load it in every dashboard.

    Skipped when the http or frontend component is not running (tests, safe mode).
    The version query string busts the browser cache after each update.
    """
    if hass.data.get(DATA_CARD_REGISTERED):
        return
    if hass.http is None or "frontend" not in hass.config.components:
        _LOGGER.debug("Frontend not available; card not registered")
        return

    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415
    from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415

    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL_BASE, str(CARD_PATH), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{CARD_URL_BASE}/{CARD_FILENAME}?v={integration.version}")
    hass.data[DATA_CARD_REGISTERED] = True
