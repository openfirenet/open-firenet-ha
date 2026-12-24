# Open Firenet — Home Assistant Integration

<p align="center">
  <img src="https://raw.githubusercontent.com/openfirenet/open-firenet-ha/main/custom_components/open_firenet/brand/logo.png" alt="Open Firenet Logo" width="400">
</p>

[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration)

Custom Home Assistant integration for RIKA pellet stoves controlled via the [open-firenet](https://github.com/openfirenet/open-firenet) WiFi bridge.

## Features

- **Thermostat Control**: Power on/off, target room temperature, operating mode presets (*Manual*, *Auto*, *Comfort*), and heating power (30%–100%).
- **Power Switch**: a switch that turns the stove on or off, as the thermostat does, for custom cards and automations.
- **MultiAir 1 & 2 Fan Controls**: Dedicated fan entities for MultiAir convection fans with on/off, Auto regulation, and manual speeds 1 to 5 (created for the models sold with MultiAir, or on your choice in the options).
- **MultiAir Convection Trim**: Number sliders for -30% to +30% fine tuning of convection output.
- **Weekly Heating Schedule**: Enable or disable the stove's internal weekly heating schedule via a switch, and adjust the setback temperature (10°C–25°C).
- **Heating Schedule From Home Assistant**: Draw the week as a Home Assistant schedule and copy it to the stove with one button; time entities per slot are available for automations.
- **Eco Mode**: a switch for the stove's eco mode, offered only when the stove says the mode is possible (it can always be switched off), and a diagnostic sensor *Eco Mode Possible*.
- **Stoves on firmware 2.25** (e.g. SUMO, needs bridge firmware 4.9 or later, and 5.3 or later for the stove model and the counters): they take one heating time range a day, so the integration creates 14 time entities instead of 28 and refuses to copy a Home Assistant schedule that has more than one range a day.
- **Hopper Lid Sensor**: Real-time detection when the pellet hopper lid is opened.
- **Full Sensor Telemetry**: Room temperature, target temperature, combustion chamber temperature, board temperature, pellet consumption counters, service countdown, draft and auger RPMs, operating state, error and warning codes, and WiFi signal strength.
- **Lifetime Counters**: ignitions and on/off cycles, as in the stove's Info menu.
- **Thermostat Power Level**: one of the stove's thermostat settings (1 to 4), on firmware 2.25, 2.28 and 2.29 with bridge firmware 5.4.0 or later.
- **Bridge Firmware Updates**: a new bridge firmware shows in Home Assistant's updates and is installed over Wi-Fi from there.
  Home Assistant checks GitHub every six hours. To defer the available release, enable **Install this firmware update when the stove is off** on the bridge device. Turn it off to cancel while waiting. The switch never stops the stove. If the stove is already off, installation can start at the next status refresh. Standby does not qualify.
  The switch resets when installation starts. If the available version changes, the new release needs a separate request. A failed installation raises a notification and does not retry automatically.
- **36 RIKA and ANIMO Stove Models**: Automatic model detection and naming in device registry (DOMO, PARO, SUMO, FILO, COMO, ANIMO PURE, etc.).
- **Five languages**: English, French, German, Italian and Spanish, for the entity names and the stove states.

---

## Requirements

- An ESP32 running [Open Firenet firmware](https://github.com/openfirenet/open-firenet), connected to your RIKA stove and WiFi network. With bridge firmware 4.0 or later, use version 2.6.0 or later of this integration.
- Home Assistant 2024.1 or later.
- HACS (recommended) or manual installation.

---

## Installation

### Via HACS (recommended)

1. In HACS, search for **Open Firenet** and click **Download**.
2. Restart Home Assistant.

If it does not show up yet, add `https://github.com/openfirenet/open-firenet-ha` first: in HACS, open the ⋮ (overflow menu) → **Custom repositories**, and choose the category **Integration**.

### Manual Installation

Copy the `custom_components/open_firenet/` directory into your Home Assistant `<config>/custom_components/` folder and restart Home Assistant.

---

## Configuration

1. In Home Assistant, go to **Settings** → **Devices & Services** → **Add Integration**.
2. Search for **Open Firenet**.
3. Enter the IP address or hostname of your Open Firenet bridge (e.g. `192.168.1.93` or `open-firenet.local`) and the desired poll interval (default: 30 seconds).
4. If the bridge asks for a password (bridge firmware 6.0, set on its page or with the installer), enter it. If you set, change or remove the password later, Home Assistant asks for it again (**Reauthenticate**).

---

## Entities

### Climate
| Entity ID | Name | Description |
|---|---|---|
| `climate.open_firenet` | Open Firenet | Main thermostat: target temperature (14–28°C), HVAC mode (`heat`/`off`), preset mode (`manual`, `auto`, `comfort`), heating power (30–100%) |

### Fan *(MultiAir models: DOMO, DOMO BACK, PARO, SONO, CONNECT, PRIMO MULTIAIR, SUMO MULTIAIR, ROCO MULTIAIR; ANIMO AVITO, PURE, ADUO)*

The MultiAir entities are created for these models only. If your stove has MultiAir and is another model, tick **My stove has MultiAir** in the options of the integration (Configure).
| Entity ID | Name | Description |
|---|---|---|
| `fan.open_firenet_multiair_1` | MultiAir 1 | Convection fan 1: On/Off, Preset modes (`auto`, `1`..`5`), Speed percentage (20%–100%) |
| `fan.open_firenet_multiair_2` | MultiAir 2 | Convection fan 2: On/Off, Preset modes (`auto`, `1`..`5`), Speed percentage (20%–100%) |

### Switch
| Entity ID | Name | Description |
|---|---|---|
| `switch.open_firenet_power` | Power | Switch the stove on or off, as the thermostat does; handy in custom cards and automations |
| `switch.open_firenet_heating_schedule` | Heating Schedule | Toggle the stove's internal weekly heating schedule on or off |
| `switch.open_firenet_frost_protection` | Frost Protection | Toggle stove frost protection mode on or off |
| `switch.open_firenet_eco_mode` | Eco Mode | Eco mode of the stove. Available only when the stove says the mode is possible, or when it is on, so it can always be switched off *(stoves that have an eco mode)* |

### Heating schedule

The stove has two time slots per day (one on firmware 2.25). To set them from Home Assistant:

1. Create a schedule: Settings > Devices & services > Helpers > Create helper > Schedule. Draw your week on the grid, with at most two time ranges per day (one on a stove with firmware 2.25).
2. Open the options of the Open Firenet integration (Configure) and choose it under "Schedule to copy to the stove".
3. On the device page, press **Copy schedule to the stove**. The whole week is sent in one command. Press it again after each change of the schedule.

A day with more ranges than the stove takes (two, or one on firmware 2.25) is refused with a message, and nothing is sent. A range that ends at midnight is sent as ending at 23:59. The switch "Heating Schedule" still decides whether the stove follows its schedule.

| Entity | Name | Description |
|---|---|---|
| `button.open_firenet_copy_schedule_to_the_stove` | Copy schedule to the stove | Sends the chosen Home Assistant schedule to the stove |

For automations, each slot also exists as two time entities. They are **disabled by default**; enable the ones you need on the device page. A changed time is kept in Home Assistant until the send button is pressed.

| Entity | Name | Description |
|---|---|---|
| `time.open_firenet_<day>_slot_<1 or 2>_start` / `_end` | e.g. Monday slot 1 start | Start and end of each slot (28 entities, 14 on firmware 2.25, which has no second slot). A start equal to its end switches the slot off |
| `button.open_firenet_send_schedule_to_the_stove` | Send schedule to the stove | Sends the changed slots. Refused, with nothing sent, if a slot ends before it starts |
| `button.open_firenet_discard_schedule_changes` | Discard schedule changes | Drops the changes that were not sent |
| `binary_sensor.open_firenet_schedule_changes_pending` | Schedule changes pending | On while changes are waiting to be sent |

### Firmware update

The **Firmware** entity (`update.open_firenet_firmware`) shows the firmware installed on the bridge and the latest published release, and appears in **Settings, Updates** when a newer one exists.

The **Install** button downloads the release, checks its signature and checksum, and sends it to the bridge over Wi-Fi. Things to know:

- The bridge must be able to open a TCP connection back to Home Assistant (check the firewall if your bridge is on another network).
- If you set an update password with the installer, enter it in the options of the integration. The password of the bridge (firmware 6.0), entered when adding it, is used when the option is empty.
- The installation is refused until the stove is switched off (standby is not enough), because the bridge restarts.
- A bridge whose update slot is too small for the new firmware needs one USB installation with the [installer](https://github.com/openfirenet/open-firenet-installer) first; the error message says so.

### Extensions

Optional hardware extensions on the bridge (such as the pellet hopper level sensor) are discovered automatically from `/api/extensions` and updated from `/api/state`, without the integration needing to know each sensor ahead of time. This requires bridge firmware with extension support; older bridge firmware continues to work normally.

If you also enable MQTT discovery on the bridge, the bridge publishes the same extension values over MQTT as well — use either this integration or MQTT discovery, not both, to avoid duplicate entities.

### Number
| Entity ID | Name | Description | Range |
|---|---|---|---|
| `number.open_firenet_heating_power` | Heating Power | Power setting, used by the stove in manual and automatic modes | 30% – 100% (step 5) |
| `number.open_firenet_setback_temperature` | Setback Temperature | Maintenance temperature when heating times are inactive | 10.0°C – 25.0°C (step 0.5) |
| `number.open_firenet_frost_protection_temperature` | Frost Protection Temperature | Target temperature maintained when frost protection is active | 4.0°C – 10.0°C (step 1.0) |
| `number.open_firenet_bake_target_temperature` | Bake Target Temperature | Baking oven chamber target temperature *(DOMO BACK model 23)* | 130°C – 340°C (step 5) |
| `number.open_firenet_room_temperature_offset` | Room Temperature Offset | Room temperature sensor calibration offset | -4.0°C – +4.0°C (step 0.1) |
| `number.open_firenet_thermostat_power_level` | Thermostat Power Level | One of the stove's thermostat settings; its effect on the regulation is not known *(firmware 2.25, 2.28 and 2.29, bridge firmware 5.4.0 or later)* | 1 – 4 (step 1) |
| `number.open_firenet_multiair_1_convection_trim` | MultiAir 1 Convection Trim | Fan 1 convection speed trim *(MultiAir models)* | -30% to +30% (step 5) |
| `number.open_firenet_multiair_2_convection_trim` | MultiAir 2 Convection Trim | Fan 2 convection speed trim *(MultiAir models)* | -30% to +30% (step 5) |

### Binary Sensors
| Entity ID | Name | Device Class | Description |
|---|---|---|---|
| `binary_sensor.open_firenet_connected` | Connected | `connectivity` | Serial communication active between bridge and stove |
| `binary_sensor.open_firenet_combustion_active` | Combustion Active | — | Stove is actively burning pellets / flame present |
| `binary_sensor.open_firenet_stove_error` | Stove Error | `problem` | Stove reports an error state |
| `binary_sensor.open_firenet_pellet_hopper_lid` | Pellet Hopper Lid | `door` | Open (`on`) when pellet hopper lid is raised |
| `binary_sensor.open_firenet_external_request` | External Request | — | State of the stove's external request input, the contact a room thermostat or an interlock is wired to *(Diagnostic)* |
| `binary_sensor.open_firenet_eco_mode_possible` | Eco Mode Possible | — | `on` when the stove says its eco mode is possible *(Diagnostic; stoves that have an eco mode)* |

### Sensors
| Entity ID | Name | Unit | Description |
|---|---|---|---|
| `sensor.open_firenet_room_temperature` | Room Temperature | °C | Current ambient room temperature |
| `sensor.open_firenet_target_temperature` | Target Temperature | °C | Target room temperature of the comfort mode, as the thermostat shows it; can be graphed |
| `sensor.open_firenet_combustion_chamber_temperature` | Combustion Chamber Temperature | °C | Flame / combustion chamber temperature |
| `sensor.open_firenet_board_temperature` | Board Temperature | °C | Stove mainboard temperature |
| `sensor.open_firenet_pellets_consumed` | Pellets Consumed | kg | Total cumulative pellets burned |
| `sensor.open_firenet_pellet_operating_hours` | Pellet Operating Hours | h | Total runtime in pellet mode |
| `sensor.open_firenet_split_log_operating_time` | Split Log Operating Time | h | Total runtime in split log mode *(stoves that burn split logs; created when the stove reports a value above 0)* |
| `sensor.open_firenet_service_countdown` | Service Countdown | kg | Remaining kg before scheduled maintenance |
| `sensor.open_firenet_ignitions` | Ignitions | — | Ignitions in the stove's life, as in its Info menu (diagnostic) |
| `sensor.open_firenet_on_off_cycles` | On/Off Cycles | — | On / off cycles of the stove, as in its Info menu (diagnostic) |
| `sensor.open_firenet_flue_draft_fan_speed` | Flue Draft Fan Speed | RPM | Exhaust draft fan speed |
| `sensor.open_firenet_pellet_auger_speed` | Pellet Auger Speed | RPM | Auger feeder motor speed |
| `sensor.open_firenet_insertion_motor` | Insertion Motor | ‰ | Insertion motor, as the stove's display shows it *(stoves that report it)* |
| `sensor.open_firenet_insertion_motor_current` | Insertion Motor Current | — | Current of the insertion motor, without a unit as on the stove's display *(stoves that report it)* |
| `sensor.open_firenet_error_message` | Error Message | — | The stove's error, shown in your language, for example "Pellet tank empty". Its value is a key to use in automations: `none` without an error, `no_pellets`, `lid_open`, `door_open`, `not_ignited`, `other` for an error the integration does not know, and so on. When the stove reports several errors at once, the value is the first one and the `errors` attribute lists them all |
| `sensor.open_firenet_error_code` | Error Code | — | Error code reported by the stove (diagnostic) |
| `sensor.open_firenet_error_sub_code` | Error Sub-code | — | Error sub-code reported by the stove (diagnostic) |
| `sensor.open_firenet_warning_message` | Warning Message | — | The stove's warning, shown in your language, for example "Door open" or "Flue gas flap open". Its value is a key to use in automations: `none` without a warning, `door_open`, `lid_open`, `flue_gas_flap`, `low_pressure`, `other` for a warning the integration does not know, and so on; the `warnings` attribute lists them all *(when the bridge reports warnings)* |
| `sensor.open_firenet_warning_code` | Warning Code | — | Active warning reported by the stove (diagnostic, when the bridge reports it) |
| `sensor.open_firenet_stove_state` | Stove State | — | State of the stove, shown in your language. Its value is a key to use in automations: `off`, `standby`, `ignition`, `flame_start`, `heating`, `cleaning`, `burn_off`, `splitlog`, `splitlog_check`, `splitlog_refuel`, `splitlog_no_refuel`, `unknown` |
| `sensor.open_firenet_actual_heating_power` | Actual Heating Power | % | Power the stove really runs at; in comfort mode the stove sets it itself *(bridge firmware 4.2.0 or later)* |
| `sensor.open_firenet_air_flaps` / `_air_flaps_target` | Air Flaps / Air Flaps Target | % | Position of the air flaps and the position asked for *(stoves that report them)* |
| `sensor.open_firenet_wifi_signal_strength` | WiFi Signal Strength | dBm | Open Firenet bridge RSSI |
| `sensor.open_firenet_uptime` | Uptime | s | ESP32 uptime in seconds |

---

## Supported Stove Models

Open Firenet automatically identifies the stove model via mainboard query and displays the commercial model in Home Assistant device information:

- **RIKA, sold with MultiAir**: ROCO MULTIAIR (4), DOMO (13), PARO (17), SONO (22), DOMO BACK (23), SUMO MULTIAIR (25), CONNECT (26), PRIMO MULTIAIR (29)
- **RIKA, without MultiAir**: INDUO (1), TOPO (2), ROCO (3), ROCO RAO (5), KAPO (6), MIRO (7), COMO (8), REVO (9), INTERNO (10), FILO (11), SUMO (12), CORSO (14), INDUO II (15), REVIVO (16), LIVO (18), COMO II (19), REVO II (20), COSMO (21), PK E (24)
- **ANIMO, MultiAir as an option**: AVITO (1), PURE (5), ADUO (6)
- **ANIMO, without MultiAir**: AVITO SLIM (2), AVITO RAO (3), ADEVO (4), AMITO (7), ARONDO (8), ADUO 2 (9)

ANIMO numbers its models on its own; the ANIMO model names come from the bridge (bridge firmware 5.1 or later).

---

## Dashboard card

[Open Firenet Card](https://github.com/homeassistant-fr-ecosystem/open-firenet-card) is a Lovelace card made by Sylvain Guernion ([@sguernion](https://github.com/sguernion)), not by the Open Firenet project. It shows the state of the stove, the temperatures and the consumption in one card, and can also send commands to the stove. To install it, add the repository to HACS as a custom repository with the category **Dashboard**.

---

## License

MIT License. See [LICENSE](LICENSE) for details.
