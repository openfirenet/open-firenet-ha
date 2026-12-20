from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UnitOfMass,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, get_model_name
from .coordinator import OpenFirenetCoordinator
from .extensions import OpenFirenetExtensionEntity, register_extension_platform

_EXTENSION_DEVICE_CLASSES: dict[str, SensorDeviceClass] = {
    "distance": SensorDeviceClass.DISTANCE,
    "mass": SensorDeviceClass.WEIGHT,
    "temperature": SensorDeviceClass.TEMPERATURE,
    "humidity": SensorDeviceClass.HUMIDITY,
}


@dataclass(frozen=True, kw_only=True)
class OpenFirenetSensorEntityDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    # Only create the entity when the bridge reports a value for it (e.g. air flaps, which not every stove has).
    optional: bool = False
    # Extra state attributes, if any.
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None


# Without a RIKA room sensor the stove reports its "no sensor" constant (raw 1024 -> 102.4 degC). Newer bridge
# firmware publishes null and room_sensor_connected=false; 102.4 is also filtered for older firmware.
NO_ROOM_SENSOR_VALUE = 102.4


def room_temperature(data: dict[str, Any]) -> float | None:
    sensors = data.get("sensors", {})
    if sensors.get("room_sensor_connected") is False:
        return None
    value = sensors.get("room_temperature")
    if value is None or abs(float(value) - NO_ROOM_SENSOR_VALUE) < 0.05:
        return None
    return float(value)


# The states of the stove, as the bridge names them in `stove.state`. The sensor gives the key and Home Assistant
# shows its translation (issue openfirenet/open-firenet#105: it used to give the bridge's English label, in every
# language).
STOVE_STATES = [
    "off",
    "standby",
    "ignition",
    "flame_start",
    "heating",
    "cleaning",
    "burn_off",
    "splitlog",
    "splitlog_check",
    "splitlog_refuel",
    "splitlog_no_refuel",
    "unknown",
]


def _stove_state(data: dict[str, Any]) -> str | None:
    """The state key; a state a newer bridge firmware would add is given as "unknown", not as an error."""
    state = data.get("stove", {}).get("state")
    if state is None:
        return None
    return state if state in STOVE_STATES else "unknown"


# The stove's error code is a set of bits, one per fault (issue #88). Each table lists them from the highest bit down,
# the order in which the stove itself names them; the sensor shows the first one set and lists all of them in an
# attribute. Home Assistant translates the keys, so the text does not depend on the language of the bridge.
# Firmware 2.26 and later (read in the 2.27 code, same bits in the 2.28; on a stove only bit 0x1 was seen so far).
STOVE_ERRORS: tuple[tuple[int, str], ...] = (
    (0x40000, "display_communication"),
    (0x20000, "overheated"),
    (0x10000, "not_in_position"),
    (0x8000, "flue_fan"),
    (0x4000, "low_pressure"),
    (0x2000, "pressure_sensor"),
    (0x1000, "air_flaps"),
    (0x800, "insertion_motor"),
    (0x400, "discharge_motor"),
    (0x200, "flaps"),
    (0x100, "flame_sensor"),
    (0x80, "grate"),
    (0x40, "lid_or_door_open"),
    (0x20, "door_open"),
    (0x10, "lid_open"),
    (0x8, "not_ignited"),
    (0x4, "combustion_sensor"),
    (0x2, "room_sensor"),
    (0x1, "no_pellets"),
)
# Firmware 2.25 and older (the bridge reports `numeric_link`): another layout, the same as on the bridge's own page.
STOVE_ERRORS_225: tuple[tuple[int, str], ...] = (
    (0x100000, "display_communication"),
    (0x40000, "not_in_position"),
    (0x20000, "air_flaps_communication"),
    (0x10000, "insertion_motor_communication"),
    (0x8000, "discharge_motor_communication"),
    (0x4000, "overheated"),
    (0x2000, "low_pressure"),
    (0x1000, "flue_fan"),
    (0x800, "flaps"),
    (0x400, "air_flaps"),
    (0x200, "insertion_motor_blocked"),
    (0x100, "discharge_motor_blocked"),
    (0x80, "insertion_motor"),
    (0x40, "discharge_motor"),
    (0x20, "flame_sensor"),
    (0x10, "grate"),
    (0x8, "not_ignited"),
    (0x4, "door_open"),
    (0x2, "lid_open"),
    (0x1, "no_pellets"),
)
STOVE_ERROR_STATES = ["none", *dict.fromkeys(key for _, key in STOVE_ERRORS + STOVE_ERRORS_225), "other"]


def stove_errors(data: dict[str, Any]) -> list[str] | None:
    """The keys of the errors the stove reports, highest bit first; "other" for bits no table names."""
    code = data.get("stove", {}).get("error_code")
    if code is None:
        return None
    numeric_link = data.get("numeric_link")
    if numeric_link is None:
        # A bridge older than 5.4.0 does not say which layout the stove uses: only the bit both share is named.
        table: tuple[tuple[int, str], ...] = ((0x1, "no_pellets"),)
    else:
        table = STOVE_ERRORS_225 if numeric_link else STOVE_ERRORS
    keys = [key for bit, key in table if code & bit]
    known = sum(bit for bit, _ in table)
    if code & ~known:
        keys.append("other")
    return keys


def _stove_error(data: dict[str, Any]) -> str | None:
    keys = stove_errors(data)
    if keys is None:
        return None
    return keys[0] if keys else "none"


def _stove_error_attributes(data: dict[str, Any]) -> dict[str, Any] | None:
    keys = stove_errors(data)
    if keys is None:
        return None
    return {"errors": keys, "error_code": data["stove"]["error_code"]}


# The stove's warnings, a set of bits like the error code (issue openfirenet/open-firenet#189), named with the same
# tables as the bridge's page. Firmware 2.26 and later: the stove's own list, except 0x80, which a 2.29 stove sets
# while its flue gas flap is open (seen on a PARO); on 2.26 / 2.27 (`version_frame` V1) the list names it "stove not in
# position". Firmware 2.25: its own two bits, which are also the two the layouts share.
def _warning_table(data: dict[str, Any]) -> tuple[tuple[int, str], ...]:
    numeric_link = data.get("numeric_link")
    if numeric_link or numeric_link is None:
        return ((0x2, "lid_open"), (0x1, "room_sensor_lost"))
    return (
        (0x80, "not_in_position" if data.get("version_frame") == "V1" else "flue_gas_flap"),
        (0x40, "flaps_open"),
        (0x20, "air_flaps_calibrating"),
        (0x10, "low_pressure"),
        (0x8, "lid_or_door_open"),
        (0x4, "door_open"),
        (0x2, "lid_open"),
        (0x1, "room_sensor_lost"),
    )


STOVE_WARNING_STATES = [
    "none", "flue_gas_flap", "not_in_position", "flaps_open", "air_flaps_calibrating", "low_pressure",
    "lid_or_door_open", "door_open", "lid_open", "room_sensor_lost", "other",
]


def stove_warnings(data: dict[str, Any]) -> list[str] | None:
    """The keys of the warnings the stove reports, highest bit first; "other" for bits no table names."""
    code = data.get("stove", {}).get("warning_code")
    if code is None:
        return None
    table = _warning_table(data)
    keys = [key for bit, key in table if code & bit]
    # The lid input, for a stove that reports it without the warning.
    if data.get("raw_sensors", {}).get("hopperLidClosed") == 0 and not {"lid_open", "lid_or_door_open"} & set(keys):
        keys.append("lid_open")
    if code & ~sum(bit for bit, _ in table):
        keys.append("other")
    return keys


def _stove_warning(data: dict[str, Any]) -> str | None:
    keys = stove_warnings(data)
    if keys is None:
        return None
    return keys[0] if keys else "none"


def _stove_warning_attributes(data: dict[str, Any]) -> dict[str, Any] | None:
    keys = stove_warnings(data)
    if keys is None:
        return None
    return {"warnings": keys, "warning_code": data["stove"]["warning_code"]}


SENSOR_TYPES: tuple[OpenFirenetSensorEntityDescription, ...] = (
    OpenFirenetSensorEntityDescription(
        key="room_temperature",
        name="Room Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=room_temperature,
    ),
    # The target of the comfort mode, as the thermostat shows it; a sensor so that it can be graphed (issue #81).
    OpenFirenetSensorEntityDescription(
        key="target_temperature",
        name="Target Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: (
            float(data["controls"]["target_temperature"])
            if data.get("controls", {}).get("target_temperature") is not None else None
        ),
    ),
    OpenFirenetSensorEntityDescription(
        key="combustion_temperature",
        name="Combustion Chamber Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("sensors", {}).get("combustion_temperature"),
    ),
    OpenFirenetSensorEntityDescription(
        key="board_temperature",
        name="Mainboard Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("sensors", {}).get("board_temperature"),
    ),
    OpenFirenetSensorEntityDescription(
        key="pellets_total_kg",
        name="Pellets Consumed",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda data: data.get("sensors", {}).get("pellets_total_kg"),
    ),
    OpenFirenetSensorEntityDescription(
        key="pellet_hours",
        name="Pellet Operating Hours",
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda data: data.get("sensors", {}).get("pellet_hours"),
    ),
    OpenFirenetSensorEntityDescription(
        key="log_runtime",
        name="Split Log Operating Time",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        # Bridge firmware after 4.7.0. The stove counts this one in minutes. A stove that burns pellets alone reports 0: no
        # entity for it, and one that burns split logs gets it when the value is above 0 at the start of the integration.
        optional=True,
        value_fn=lambda data: data.get("sensors", {}).get("log_runtime") or None,
    ),
    OpenFirenetSensorEntityDescription(
        key="service_countdown_kg",
        name="Service Countdown",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        value_fn=lambda data: data.get("sensors", {}).get("service_countdown_kg"),
    ),
    OpenFirenetSensorEntityDescription(
        key="fan_speed_rpm",
        name="Flue Draft Fan Speed",
        native_unit_of_measurement="RPM",
        value_fn=lambda data: data.get("sensors", {}).get("fan_speed_rpm"),
    ),
    OpenFirenetSensorEntityDescription(
        key="auger_speed_rpm",
        name="Pellet Auger Speed",
        native_unit_of_measurement="RPM",
        value_fn=lambda data: data.get("sensors", {}).get("auger_speed_rpm"),
    ),
    OpenFirenetSensorEntityDescription(
        key="power_actual_percent",
        name="Actual Heating Power",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fire",
        optional=True,  # bridge firmware after 4.1.1
        value_fn=lambda data: data.get("sensors", {}).get("power_actual_percent"),
    ),
    OpenFirenetSensorEntityDescription(
        key="air_flaps_percent",
        name="Air Flaps",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        optional=True,
        value_fn=lambda data: data.get("sensors", {}).get("air_flaps_percent"),
    ),
    OpenFirenetSensorEntityDescription(
        key="air_flaps_target_percent",
        name="Air Flaps Target",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        optional=True,
        value_fn=lambda data: data.get("sensors", {}).get("air_flaps_target_percent"),
    ),
    # The bridge gives these two only in its list of raw values. The stove's display shows the motor in per mille
    # and its current without a unit, so only the motor has a unit.
    OpenFirenetSensorEntityDescription(
        key="insertion_motor",
        name="Insertion Motor",
        native_unit_of_measurement="‰",
        state_class=SensorStateClass.MEASUREMENT,
        optional=True,
        value_fn=lambda data: data.get("raw_sensors", {}).get("insertionMotor"),
    ),
    OpenFirenetSensorEntityDescription(
        key="insertion_motor_current",
        name="Insertion Motor Current",
        state_class=SensorStateClass.MEASUREMENT,
        optional=True,
        value_fn=lambda data: data.get("raw_sensors", {}).get("insertionCurrent"),
    ),
    # Lifetime counters of the stove's Info menu. A bridge after 5.3.0 names them in "sensors"; an older one gives them
    # in its raw values only.
    OpenFirenetSensorEntityDescription(
        key="ignition_count",
        name="Ignitions",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        optional=True,
        value_fn=lambda data: (
            data.get("sensors", {}).get("ignition_count")
            if data.get("sensors", {}).get("ignition_count") is not None
            else data.get("raw_sensors", {}).get("ignitionCount")
        ),
    ),
    OpenFirenetSensorEntityDescription(
        key="on_off_cycles",
        name="On/Off Cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        optional=True,
        value_fn=lambda data: (
            data.get("sensors", {}).get("on_off_cycles")
            if data.get("sensors", {}).get("on_off_cycles") is not None
            else data.get("raw_sensors", {}).get("onOffCycles")
        ),
    ),
    OpenFirenetSensorEntityDescription(
        key="stove_error",
        name="Error Message",
        device_class=SensorDeviceClass.ENUM,
        options=STOVE_ERROR_STATES,
        value_fn=_stove_error,
        attrs_fn=_stove_error_attributes,
    ),
    OpenFirenetSensorEntityDescription(
        key="error_code",
        name="Error Code",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.get("stove", {}).get("error_code"),
    ),
    OpenFirenetSensorEntityDescription(
        key="error_sub",
        name="Error Sub-code",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.get("stove", {}).get("error_sub"),
    ),
    OpenFirenetSensorEntityDescription(
        key="stove_warning",
        name="Warning Message",
        device_class=SensorDeviceClass.ENUM,
        options=STOVE_WARNING_STATES,
        optional=True,
        value_fn=_stove_warning,
        attrs_fn=_stove_warning_attributes,
    ),
    OpenFirenetSensorEntityDescription(
        key="warning_code",
        name="Warning Code",
        entity_category=EntityCategory.DIAGNOSTIC,
        optional=True,
        value_fn=lambda data: data.get("stove", {}).get("warning_code"),
    ),
    OpenFirenetSensorEntityDescription(
        key="stove_state",
        name="Stove State",
        device_class=SensorDeviceClass.ENUM,
        options=STOVE_STATES,
        value_fn=_stove_state,
    ),
    OpenFirenetSensorEntityDescription(
        key="wifi_rssi",
        name="WiFi RSSI",
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.get("device", {}).get(
            "rssi", data.get("device", {}).get("wifi_rssi")
        ),
    ),
    OpenFirenetSensorEntityDescription(
        key="uptime_seconds",
        name="Uptime",
        native_unit_of_measurement=UnitOfTime.SECONDS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda data: data.get("device", {}).get("uptime_seconds"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: OpenFirenetCoordinator = hass.data[DOMAIN][entry.entry_id]
    registry = er.async_get(hass)

    def _offered(description: OpenFirenetSensorEntityDescription) -> bool:
        if not description.optional or description.value_fn(coordinator.data) is not None:
            return True
        # An optional sensor that already exists stays: the bridge may just not have read its value yet after a restart,
        # and a sensor that is dropped for that reason shows as "no longer provided by the integration" (issue #65).
        unique_id = f"{entry.entry_id}_sensor_{description.key}"
        return registry.async_get_entity_id("sensor", DOMAIN, unique_id) is not None

    async_add_entities([OpenFirenetSensor(coordinator, entry, description) for description in SENSOR_TYPES if _offered(description)])
    register_extension_platform(
        coordinator,
        entry,
        async_add_entities,
        binary=False,
        factory=lambda ext_s, val_s: OpenFirenetExtensionSensor(coordinator, entry, ext_s, val_s),
    )


class OpenFirenetExtensionSensor(OpenFirenetExtensionEntity, SensorEntity):
    """Numeric sensor backed by a bridge extension value."""

    def __init__(
        self,
        coordinator: OpenFirenetCoordinator,
        entry: ConfigEntry,
        ext_schema: dict[str, Any],
        val_schema: dict[str, Any],
    ) -> None:
        super().__init__(coordinator, entry, ext_schema, val_schema)
        self._attr_unique_id = f"{entry.entry_id}_ext_{self._ext_id}_{self._val_key}"
        self._attr_device_class = _EXTENSION_DEVICE_CLASSES.get(val_schema.get("kind", ""))
        self._attr_native_unit_of_measurement = val_schema.get("unit") or None
        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self) -> Any:
        return self._raw_value()


class OpenFirenetSensor(CoordinatorEntity[OpenFirenetCoordinator], SensorEntity):
    entity_description: OpenFirenetSensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OpenFirenetCoordinator,
        entry: ConfigEntry,
        description: OpenFirenetSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._entry = entry
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{entry.entry_id}_sensor_{description.key}"

    @property
    def device_info(self) -> dict:
        device = self.coordinator.data.get("device", {})
        stove = self.coordinator.data.get("stove", {})
        model_name = stove.get("model_name") or get_model_name(stove.get("model"))
        return {
            "identifiers": {(DOMAIN, self._entry.entry_id)},
            "name": device.get("name", "Open Firenet"),
            "manufacturer": "Open Firenet",
            "model": f"RIKA {model_name}",
            "sw_version": f"Firmware v{device.get('version', '2.0.0')} (MB {stove.get('mainboard_version') or '?'})",
            "configuration_url": f"http://{self.coordinator.host}",
        }

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)
