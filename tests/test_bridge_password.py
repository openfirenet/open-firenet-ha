"""Bridge password (bridge firmware 6.0, openfirenet/open-firenet#183): HTTP Digest, set up, reauthentication."""
import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.open_firenet.const import DOMAIN


def _entry(hass, bridge, password=None):
    data = {CONF_HOST: bridge.host, CONF_SCAN_INTERVAL: 300}
    if password:
        data[CONF_PASSWORD] = password
    entry = MockConfigEntry(domain=DOMAIN, data=data)
    entry.add_to_hass(hass)
    return entry


async def test_reads_and_commands_with_the_password(hass, bridge):
    bridge.password = "pässwörd"
    entry = _entry(hass, bridge, "pässwörd")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    coordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_set_controls(on=True)
    assert bridge.posts[-1] == {"on": True}
    # The middleware answers the last challenge at once: one 401 for the first request, not one per request.
    assert bridge.challenges == 1


async def test_without_the_password_the_entry_asks_for_it(hass, bridge):
    bridge.password = "secret"
    entry = _entry(hass, bridge)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]

    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {CONF_PASSWORD: "wrong"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {CONF_PASSWORD: "secret"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "secret"
    assert entry.state is ConfigEntryState.LOADED


async def test_reauth_with_an_empty_password_forgets_it(hass, bridge):
    entry = _entry(hass, bridge, "old")
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert CONF_PASSWORD not in entry.data


async def test_a_command_after_the_password_changed(hass, bridge):
    bridge.password = "first"
    entry = _entry(hass, bridge, "first")
    assert await hass.config_entries.async_setup(entry.entry_id)
    bridge.password = "second"
    with pytest.raises(HomeAssistantError) as err:
        await hass.data[DOMAIN][entry.entry_id].async_set_controls(on=True)
    assert err.value.translation_key == "auth_failed"


@pytest.mark.parametrize(
    ("given", "locked", "error"),
    [(None, False, "invalid_auth"), ("wrong", False, "invalid_auth"), ("secret", True, "too_many_attempts")],
)
async def test_adding_a_protected_bridge(hass, bridge, given, locked, error):
    bridge.password = "secret"
    bridge.locked = locked
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    user_input = {CONF_HOST: bridge.host, CONF_SCAN_INTERVAL: 30}
    if given:
        user_input[CONF_PASSWORD] = given
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": error}

    bridge.locked = False
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {**user_input, CONF_PASSWORD: "secret"})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_PASSWORD] == "secret"


async def test_an_open_bridge_is_added_without_a_password(hass, bridge):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: bridge.host, CONF_SCAN_INTERVAL: 30})
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert CONF_PASSWORD not in result["data"]


async def test_reconfigure_keeps_the_saved_password(hass, bridge):
    bridge.password = "secret"
    entry = _entry(hass, bridge, "secret")
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: bridge.host})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_PASSWORD] == "secret"
