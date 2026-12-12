"""The external request input of the stove (issue #163)."""
from homeassistant.helpers import entity_registry as er


def _entity_id(hass, entry):
    registry = er.async_get(hass)
    return registry.async_get_entity_id("binary_sensor", "open_firenet", f"{entry.entry_id}_external_request")


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_read_from_the_sensors_section(hass, bridge, setup_integration):
    bridge.state["sensors"]["external_request"] = True
    await _reload(hass, setup_integration)
    assert hass.states.get(_entity_id(hass, setup_integration)).state == "on"


async def test_read_from_the_raw_sensors_of_an_older_bridge(hass, bridge, setup_integration):
    bridge.state["sensors"].pop("external_request", None)
    bridge.state.setdefault("raw_sensors", {})["externalRequest"] = 0
    await _reload(hass, setup_integration)
    assert hass.states.get(_entity_id(hass, setup_integration)).state == "off"


async def test_unknown_when_the_stove_does_not_send_it(hass, bridge, setup_integration):
    bridge.state["sensors"]["external_request"] = None
    bridge.state.get("raw_sensors", {}).pop("externalRequest", None)
    await _reload(hass, setup_integration)
    assert hass.states.get(_entity_id(hass, setup_integration)).state == "unknown"
