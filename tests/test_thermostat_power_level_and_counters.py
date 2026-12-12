"""Thermostat power level (firmware #175) and the ignition / on-off cycle counters (firmware #179)."""
from homeassistant.helpers import entity_registry as er


def _entity_id(hass, entry, platform, suffix):
    return er.async_get(hass).async_get_entity_id(platform, "open_firenet", f"{entry.entry_id}_{suffix}")


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_power_level_absent_when_the_bridge_does_not_send_it(hass, bridge, setup_integration):
    assert _entity_id(hass, setup_integration, "number", "number_thermostat_power_level") is None


async def test_power_level_read_and_set(hass, bridge, setup_integration):
    bridge.state["controls"]["thermostat_power_level"] = 3
    await _reload(hass, setup_integration)
    entity_id = _entity_id(hass, setup_integration, "number", "number_thermostat_power_level")
    assert float(hass.states.get(entity_id).state) == 3

    await hass.services.async_call("number", "set_value", {"entity_id": entity_id, "value": 2}, blocking=True)

    assert bridge.posts[-1] == {"thermostat_power_level": 2}
    assert float(hass.states.get(entity_id).state) == 2


async def test_counters_from_the_sensors_section(hass, bridge, setup_integration):
    bridge.state["sensors"]["ignition_count"] = 1755
    bridge.state["sensors"]["on_off_cycles"] = 122
    await _reload(hass, setup_integration)
    assert hass.states.get(_entity_id(hass, setup_integration, "sensor", "sensor_ignition_count")).state == "1755"
    assert hass.states.get(_entity_id(hass, setup_integration, "sensor", "sensor_on_off_cycles")).state == "122"


async def test_counters_from_the_raw_values_of_an_older_bridge(hass, bridge, setup_integration):
    bridge.state["sensors"].pop("ignition_count", None)
    bridge.state["sensors"].pop("on_off_cycles", None)
    bridge.state.setdefault("raw_sensors", {}).update({"ignitionCount": 1671, "onOffCycles": 120})
    await _reload(hass, setup_integration)
    assert hass.states.get(_entity_id(hass, setup_integration, "sensor", "sensor_ignition_count")).state == "1671"
    assert hass.states.get(_entity_id(hass, setup_integration, "sensor", "sensor_on_off_cycles")).state == "120"
