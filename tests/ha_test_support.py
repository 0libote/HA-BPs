"""Bootstrap the HA internals required by container validation/regressions."""
from __future__ import annotations

import asyncio
import tempfile

from homeassistant import loader
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry
from homeassistant.helpers import trigger as trigger_helper
from homeassistant.setup import async_setup_component


async def create_hass() -> HomeAssistant:
    def log(step: str) -> None:
        print(f"ha_test_support: {step}", flush=True)

    log("constructing HomeAssistant")
    hass = HomeAssistant(tempfile.mkdtemp(prefix="ha-blueprint-test-"))
    hass.config_entries = ConfigEntries(hass, {})
    # Newer HA blocks entity_registry.async_load on config entries being
    # initialized; the real bootstrap does this during startup.
    log("starting config_entries.async_initialize")
    try:
        await asyncio.wait_for(hass.config_entries.async_initialize(), timeout=60)
    except (asyncio.TimeoutError, TimeoutError) as err:
        log("TIMEOUT config_entries.async_initialize after 60s")
        raise
    except Exception:
        # Fall back to unblocking the waiters directly on versions where
        # initialize needs more of hass to be set up.
        if hasattr(hass.config_entries, "_initialized"):
            try:
                hass.config_entries._initialized.set()
            except Exception:
                pass
        else:
            raise
    else:
        # async_initialize sets the event when it loads any stored entries;
        # ensure waiters are released even if it returned early.
        if hasattr(hass.config_entries, "_initialized"):
            try:
                hass.config_entries._initialized.set()
            except Exception:
                pass
    log("finished config_entries.async_initialize")
    loader.async_setup(hass)
    # Device registry setup became explicit after the 2025.7 baseline.
    if hasattr(device_registry, "async_setup"):
        device_registry.async_setup(hass)
    for name, factory in [
        ("device_registry.async_load", lambda: device_registry.async_load(hass)),
        ("area_registry.async_load", lambda: area_registry.async_load(hass)),
        ("entity_registry.async_load", lambda: entity_registry.async_load(hass)),
        ("setup homeassistant", lambda: async_setup_component(hass, "homeassistant", {})),
    ]:
        log(f"starting {name}")
        try:
            await asyncio.wait_for(factory(), timeout=60)
        except (asyncio.TimeoutError, TimeoutError):
            log(f"TIMEOUT {name} after 60s")
            raise
        log(f"finished {name}")
    # Current HA maintains a registry for integration-owned trigger platforms.
    # Newer HA waits for every trigger platform here; core platforms
    # (state/event/homeassistant) register first, so bound the wait instead
    # of hanging CI when a platform never resolves.
    if hasattr(trigger_helper, "async_setup"):
        log("starting trigger_helper.async_setup")
        try:
            await asyncio.wait_for(trigger_helper.async_setup(hass), timeout=60)
        except (asyncio.TimeoutError, TimeoutError):
            log("TIMEOUT trigger_helper.async_setup after 60s, continuing")
            pass
        log("finished trigger_helper.async_setup")
    return hass
