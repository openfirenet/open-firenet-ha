"""The "Warning Message" sensor names the stove's warning bits, in the user's language (openfirenet/open-firenet#189)."""
import json
from pathlib import Path

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.open_firenet.sensor import STOVE_WARNING_STATES, stove_warnings

COMPONENT = Path(__file__).parent.parent / "custom_components" / "open_firenet"


def _state(hass, entry):
    registry = er.async_get(hass)
    entity = next(e for e in er.async_entries_for_config_entry(registry, entry.entry_id) if e.unique_id == f"{entry.entry_id}_sensor_stove_warning")
    return hass.states.get(entity.entity_id)


async def test_door_and_flue_gas_flap_on_firmware_2_29(hass, bridge, setup_integration):
    bridge.state.update({"numeric_link": False, "version_frame": "V3"})
    bridge.state["stove"]["warning_code"] = 0x80 | 0x10 | 0x4
    await hass.config_entries.async_reload(setup_integration.entry_id)
    await hass.async_block_till_done()
    state = _state(hass, setup_integration)
    assert state.state == "flue_gas_flap"
    assert state.attributes["warnings"] == ["flue_gas_flap", "low_pressure", "door_open"]
    assert state.attributes["warning_code"] == 0x94
    assert state.attributes["options"] == STOVE_WARNING_STATES


@pytest.mark.parametrize(
    ("data", "keys"),
    [
        ({"numeric_link": False, "version_frame": "V3", "stove": {"warning_code": 0}}, []),
        ({"numeric_link": False, "version_frame": "V1", "stove": {"warning_code": 0x80}}, ["not_in_position"]),
        ({"numeric_link": True, "stove": {"warning_code": 0x2}}, ["lid_open"]),
        ({"numeric_link": True, "stove": {"warning_code": 0x4}}, ["other"]),
        ({"stove": {"warning_code": 0x4 | 0x1}}, ["room_sensor_lost", "other"]),
        ({"numeric_link": False, "stove": {"warning_code": 0}, "raw_sensors": {"hopperLidClosed": 0}}, ["lid_open"]),
        ({"numeric_link": False, "stove": {"warning_code": 0x8}, "raw_sensors": {"hopperLidClosed": 0}}, ["lid_or_door_open"]),
    ],
)
def test_warning_tables(data, keys):
    assert stove_warnings(data) == keys


def test_no_value_without_warning_code():
    assert stove_warnings({"stove": {}}) is None


def test_every_warning_is_named_in_every_language():
    for name in ("strings.json", "translations/en.json", "translations/fr.json", "translations/de.json", "translations/it.json", "translations/es.json"):
        names = json.loads((COMPONENT / name).read_text())["entity"]["sensor"]["stove_warning"]["state"]
        assert sorted(names) == sorted(STOVE_WARNING_STATES), name
        assert all(names.values()), name
