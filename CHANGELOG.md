# Changelog

## Unreleased

### New
- An optional switch lets you schedule the offered bridge firmware update once the stove has shut down. You can cancel it before installation starts. (#95)

## v2.24.1 (2026-12-23)

### Fixes
- Bridge firmware updates: Home Assistant now looks for a new bridge firmware every six hours. It only did so when the integration loaded, so a new version did not show until Home Assistant was restarted or the integration reloaded. Contributed by @Nounours-82. (#94)

## v2.24.0 (2026-12-21)

### New
- Bridge password: a bridge that asks for a password (bridge firmware 6.0) can be added with it, and Home Assistant asks for it again when it changes (Reauthenticate). The password never crosses the network (HTTP Digest); it is also used for firmware updates when the update password option is empty. (#183 of the firmware repository)
- "Warning Message" sensor: the stove's warnings in words and in your language, for example "Door open", "Flue gas flap open" or "Pellet hopper lid open"; its `warnings` attribute lists all those reported at once. (#189 of the firmware repository)
- Bridge extensions (such as the pellet hopper level sensor): entities are created automatically from the bridge's `/api/extensions` schema and updated from `/api/state`. Requires bridge firmware 6.0. Contributed by @eisi484. (#90; #156 of the firmware repository)

## v2.23.0 (2026-12-18)

### New
- "Error Message" sensor: the stove's error in words and in your language, for example "Pellet tank empty" or "Pellet lid open", instead of a bare "Problem". When the stove reports several errors at once, its `errors` attribute lists them all. With a bridge on firmware older than 5.4.0, only an empty pellet tank is named and the other errors show as "Other error". (#88)

## v2.22.0 (2026-12-10)

### New
- "Thermostat Power Level" setting (1 to 4), one of the stove's thermostat settings, for stoves on firmware 2.25, 2.28 and 2.29. It needs a bridge on firmware later than 5.3.0 and appears only when the bridge sends it. (#175 of the firmware repository)
- "Ignitions" and "On/Off Cycles" diagnostic sensors: the stove's lifetime counters, as in its Info menu. (#179 of the firmware repository)

## v2.21.0 (2026-12-02)

### New
- "External Request" diagnostic sensor: the stove's external request input, the contact a room thermostat or an interlock is wired to. (#163 of the firmware repository)

## v2.20.0 (2026-11-16)

### New
- A **Power** switch turns the stove on or off, as the thermostat does, so that custom cards and automations can use it directly. By @openfirenet, suggested by @LarrxX. (#81)
- A **Target Temperature** sensor gives the target room temperature of the comfort mode, so that it can be graphed with the room temperature. By @openfirenet, suggested by @LarrxX. (#81)

## v2.19.1 (2026-11-15)

### Fixes
- MultiAir on ANIMO stoves: the MultiAir fans and settings are created for the ANIMO AVITO, PURE and ADUO, which ANIMO sells with MultiAir as an option, and no longer for the other ANIMO models whose number matched a RIKA MultiAir model (the ADEVO was taken for a ROCO MULTIAIR). The MultiAir option of the integration still works for any other stove. By @openfirenet.

## v2.19.0 (2026-11-15)

### New
- Bridge updates install the firmware matching the bridge: the PSRAM version on a bridge with octal PSRAM (8 or 16 MB), also when it still runs the standard one, and the standard version otherwise. Bridges with quad PSRAM (2 MB) are not supported by the PSRAM version and keep the standard one. When a release has no PSRAM files, the standard version is installed. The bridge needs firmware 5.0 to tell its PSRAM. By @openfirenet.

## v2.18.0 (2026-11-05)

### New
- The bridge's **MAC address** is recorded in its device information, next to its identifiers, as other integrations do for their devices.

## v2.17.0 (2026-11-02)

### New
- Support for stoves with a single heating schedule slot per day (firmware 2.25): only 14 time entities are created instead of 28, and copying a Home Assistant schedule refuses plans with more than one slot per day. (openfirenet/open-firenet#110)
- Spanish translation.

### Fixes
- The Air Flaps, Air Flaps Target, Insertion Motor and Insertion Motor Current sensors (and the other optional ones) no longer turn into "no longer provided by the integration" after a restart of the bridge, when the stove has not sent their value yet. A sensor that exists now stays. Disable a sensor your stove does not have: it stays disabled. (open-firenet-ha#65)
- The eco mode switch can now always be switched off. Before, the switch was greyed out once the stove reported the mode as no longer possible, so a stove stuck in eco mode kept asking for a log. (openfirenet/open-firenet#131)

## v2.16.0 (2026-10-29)

### New
- **Eco Mode** switch, and an **Eco Mode Possible** sensor (Diagnostic), for the stoves that have an eco mode. The switch is unavailable while the stove says the mode is not possible. It needs a bridge firmware 3.0.0 or newer. (#68)

### Fixes
- Installing a bridge firmware update from Home Assistant is now refused unless the stove is off, like on the bridge's own page. It used to be allowed while the stove was in standby, where it can ignite at any time. (#66)

## v2.15.0 (2026-10-26)

### New
- **Split Log Operating Time** sensor for combined (pellet and split log) stoves, shown in hours. It needs a bridge firmware newer than 4.7.0, and exists only for a stove that reports some split log time: one that burns pellets alone does not get it. (#61)

## v2.14.0 (2026-10-22)

### Changes
- **Insertion Motor** and **Insertion Motor Current** now appear with the other sensors instead of under Diagnostic, and are no longer off by default (they still only exist on stoves that report them). The motor is shown in ‰ like on the stove's display, and both have an icon. If you had them disabled, enable them again in the entity list. (#57)

## v2.13.0 (2026-10-18)

### New
- Two diagnostic sensors, **Insertion Motor** and **Insertion Motor Current**, show the values the bridge reports for the insertion motor. They are off by default (enable them in the entity list) and only exist on stoves that report them. (#53)

## v2.12.0 (2026-10-15)

### New
- A **Firmware** entity tells you when a newer firmware of the bridge is published, with a link to its release notes. (#50)
- **Install the new firmware from Home Assistant**: the Install button of the Firmware entity downloads the release, checks its signature and checksum, and sends it to the bridge over Wi-Fi. If the bridge asks for an update password, enter it in the options of the integration. The bridge must be able to open a TCP connection back to Home Assistant, and the update is refused while the stove is burning. A bridge whose update slot is too small still needs one USB installation with the installer. (#50)

## v2.11.1 (2026-10-13)

### Fixes
- The logo at the top of the description shown in HACS was a broken image. (#46)

## v2.11.0 (2026-10-13)

### Breaking changes
- The **"Stove State" sensor** now gives a state key and Home Assistant shows it in your language. It used to give the English text in every language. **An automation or a template that compares its state with a text must be updated**: `Off` → `off`, `Standby` → `standby`, `Ignition` → `ignition`, `Flame Start` → `flame_start`, `Heating` → `heating`, `Grate Cleaning` → `cleaning`, `Burn Off` → `burn_off`, `Split Log` → `splitlog`, `Split Log Check` → `splitlog_check`, `Put On Split Logs` → `splitlog_refuel`, `Do Not Put Logs` → `splitlog_no_refuel`, `Unknown` → `unknown`. (openfirenet/open-firenet#105)

### New
- The states of the stove are translated in French, German and Italian.

## v2.10.0 (2026-10-13)

### New
- **Heating power** as a slider (30 to 100 %), next to the other settings of the stove. It was only reachable as the "fan mode" of the thermostat. (#43)

### Changes
- The **air flaps** sensors (position and target) are ordinary sensors and no longer filed under "Diagnostic". (#42)

## v2.9.0 (2026-10-12)

### New
- **Actual heating power**: a sensor with the power the stove really runs at. In comfort mode the stove sets it itself from the room temperature, so it differs from the power setting. It needs a bridge firmware later than 4.1.1.

## v2.8.0 (2026-10-11)

### Changes
- The MultiAir fans and their settings are now only created for a stove that has them: the models RIKA sells with MultiAir (DOMO, DOMO BACK, PARO, SONO, CONNECT, PRIMO MULTIAIR, SUMO MULTIAIR, ROCO MULTIAIR). They used to be created for every stove. **If your stove has MultiAir and is not one of these models, tick "My stove has MultiAir" in the options of the integration (Configure) to get them back.** On the other stoves they disappear at the update. (#33)

### Fixes
- The entities of the heating schedule (its times, its buttons and its pending indicator) were removed and created again each time Home Assistant started. They are now kept. (#33)

## v2.7.1 (2026-10-11)

### Fixes
- The integration could not be added, and showed "Unexpected error", with a stove on firmware 2.28: the bridge's answer carried a character that is not valid text. Such a character is now replaced by "�" and the state is read normally. The bridge itself is fixed in its next firmware. (#38)

## v2.7.0 (2026-10-09)

### Features
- The address of a bridge already added can be changed: menu ⋮ of the entry, "Reconfigure". Useful when your router gave the bridge another IP address: its entities, their history and your automations are kept. It used to require deleting the entry and adding it again.

### Fixes
- The bridge can be reached by its name `open-firenet.local` where Home Assistant runs in a container (Docker): the integration now uses Home Assistant's own connections, which resolve `.local` names. It used to answer "Cannot connect" there, and only the IP address worked.

## v2.6.0 (2026-10-08)

### Features
- Heating schedule: set the stove's weekly schedule from Home Assistant. Draw it as a Home Assistant schedule (Settings, Devices & services, Helpers, Schedule: a weekly grid), choose that schedule in the options of the integration, then press "Copy schedule to the stove" on the device page. The stove takes two time ranges per day; a day with more is refused with a message, and nothing is sent. (#31)
- Heating schedule, for automations: a start and an end time entity for each of the stove's slots, with "Send schedule to the stove" and "Discard schedule changes" buttons. These entities are disabled by default. (#31)

### Changes
- Ready for bridge firmware 4.0. A command sent while the stove is not ready yet (in the seconds after the bridge starts) is sent again once, and if it still cannot go through you get a clear message instead of a raw error. If the bridge refuses the name it is called by, the message says what to do and gives its IP address, when adding the integration as well as later. (openfirenet/open-firenet#77)

## v2.5.0 (2026-10-07)

### Features
- Italian translation (contributed by @lupin28).

## v2.4.2 (2026-10-05)

### Fixes
- The version shown by Home Assistant for the integration matches the installed release (v2.4.1 still reported 2.4.0).

## v2.4.1 (2026-10-04)

### Fixes
- The name is written "Open Firenet" everywhere, as on the logo, without the hyphen: device manufacturer and default device name, messages, documentation.
- Device info: when the bridge is not linked to the stove yet (open-firenet reports a null model and firmware version), the device shows "RIKA Unknown" and "MB ?" instead of "MB None".

## v2.4.0 (2026-09-30)

### Features
- New diagnostic sensors: error code, error sub-code and warning code.
- New air flap sensors (position and target, in %), created only on stoves that report them.
- New option (Settings > Devices & services > Open Firenet > Configure): pick a Home Assistant temperature sensor to show as the climate entity's current temperature, e.g. for a stove without a RIKA room sensor. Display only: the stove keeps regulating on its own sensor; use Home Assistant's Generic Thermostat or an automation to switch it on/off from that sensor.

### Fixes
- Stoves without a RIKA room sensor no longer report 102.4 °C: the room temperature is now unknown.

Requires open-firenet firmware with the new `/api/state` fields (`warning_code`, `air_flaps_percent`, `room_sensor_connected`) for the warning and air flap sensors.
