"""The "Error Message" sensor names the stove's error bits, in the user's language (issue #88)."""
import json
from pathlib import Path

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.open_firenet.sensor import STOVE_ERROR_STATES, stove_errors

COMPONENT = Path(__file__).parent.parent / "custom_components" / "open_firenet"


def _state(hass, entry):
    registry = er.async_get(hass)
    entity = next(e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.unique_id == f"{entry.entry_id}_sensor_stove_error")
    return hass.states.get(entity.entity_id)


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()


async def test_no_error(hass, bridge, setup_integration):
    state = _state(hass, setup_integration)
    assert state.state == "none"
    assert state.attributes["errors"] == []
    assert state.attributes["options"] == STOVE_ERROR_STATES


async def test_empty_pellet_tank(hass, bridge, setup_integration):
    bridge.state["stove"].update({"error_code": 1, "has_error": True})
    await _reload(hass, setup_integration)
    state = _state(hass, setup_integration)
    assert state.state == "no_pellets"
    assert state.attributes["error_code"] == 1


async def test_several_errors_on_firmware_2_25(hass, bridge, setup_integration):
    bridge.state["numeric_link"] = True
    bridge.state["stove"].update({"error_code": 0x1 | 0x2, "has_error": True})
    await _reload(hass, setup_integration)
    state = _state(hass, setup_integration)
    assert state.state == "lid_open"
    assert state.attributes["errors"] == ["lid_open", "no_pellets"]


@pytest.mark.parametrize(
    ("numeric_link", "code", "keys"),
    [
        (False, 0x10, ["lid_open"]),
        (True, 0x10, ["grate"]),
        (False, 0x8000, ["flue_fan"]),
        (True, 0x8000, ["discharge_motor_communication"]),
        (False, 0x100000 | 0x1, ["no_pellets", "other"]),
        (True, 0x80000, ["other"]),
    ],
)
def test_each_firmware_has_its_own_layout(numeric_link, code, keys):
    assert stove_errors({"numeric_link": numeric_link, "stove": {"error_code": code}}) == keys


def test_a_bridge_that_does_not_give_the_layout_names_only_the_shared_bit():
    assert stove_errors({"stove": {"error_code": 0x2 | 0x1}}) == ["no_pellets", "other"]


def test_no_value_before_the_stove_reports_one():
    assert stove_errors({"stove": {}}) is None


def test_every_error_is_named_in_every_language():
    for name in ("strings.json", "translations/en.json", "translations/fr.json", "translations/de.json", "translations/it.json", "translations/es.json"):
        names = json.loads((COMPONENT / name).read_text())["entity"]["sensor"]["stove_error"]["state"]
        assert sorted(names) == sorted(STOVE_ERROR_STATES), name
        assert all(names.values()), name
