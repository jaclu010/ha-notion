"""The Notion Workspace integration."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import NotionAuthError, NotionClient, NotionError
from .const import (
    AUTH_OAUTH,
    CONF_API_TOKEN,
    CONF_AUTH_TYPE,
    CONF_DEBUG,
    CONF_USER_ID,
    DEFAULT_DEBUG,
    DOMAIN,
    SUBENTRY_DATABASE,
    SUBENTRY_PAGE,
)
from .coordinator import (
    INACCESSIBLE_PREFIX,
    NotionDatabaseCoordinator,
    NotionPageCoordinator,
    inaccessible_issue_id,
)
from .entity import expected_unique_ids
from .filters import subentry_unique_id
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)
_PACKAGE_LOGGER = logging.getLogger(__package__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.DATE,
    Platform.DATETIME,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.TODO,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type NotionConfigEntry = ConfigEntry[NotionRuntimeData]


@dataclass(slots=True)
class NotionRuntimeData:
    """Objects shared by the platforms of one config entry."""

    client: NotionClient
    me: dict[str, Any]
    coordinators: dict[str, NotionDatabaseCoordinator | NotionPageCoordinator] = field(default_factory=dict)


def _apply_debug(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Turn the package logger up to DEBUG while debug mode is on."""
    store: dict[str, Any] = hass.data.setdefault(DOMAIN, {})
    if entry.options.get(CONF_DEBUG, DEFAULT_DEBUG):
        store.setdefault("original_log_level", _PACKAGE_LOGGER.level)
        _PACKAGE_LOGGER.setLevel(logging.DEBUG)
        _LOGGER.debug("Debug mode on: logging Notion API calls, sync diffs and writes")
    elif "original_log_level" in store:
        _PACKAGE_LOGGER.setLevel(store.pop("original_log_level"))


def _restore_log_level(hass: HomeAssistant, unloading: ConfigEntry) -> None:
    others = [
        entry
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
        if entry.entry_id != unloading.entry_id and entry.options.get(CONF_DEBUG, DEFAULT_DEBUG)
    ]
    store: dict[str, Any] = hass.data.get(DOMAIN, {})
    if not others and "original_log_level" in store:
        _PACKAGE_LOGGER.setLevel(store.pop("original_log_level"))


async def _token_getter(hass: HomeAssistant, entry: ConfigEntry):
    """Return an async callable giving a valid access token."""
    if entry.data.get(CONF_AUTH_TYPE) == AUTH_OAUTH:
        try:
            implementation = await config_entry_oauth2_flow.async_get_config_entry_implementation(hass, entry)
        except config_entry_oauth2_flow.ImplementationUnavailableError as err:
            raise ConfigEntryNotReady("OAuth credentials are not available") from err
        session = config_entry_oauth2_flow.OAuth2Session(hass, entry, implementation)

        async def oauth_token() -> str:
            await session.async_ensure_token_valid()
            return session.token["access_token"]

        return oauth_token

    token = entry.data[CONF_API_TOKEN]

    async def static_token() -> str:
        return token

    return static_token


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate an entry to the current config version."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        # Debug mode was on by default up to 0.2.2 and stored as on at setup;
        # turn it off once so existing entries follow the new default.
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_DEBUG: False}, minor_version=2
        )
        _LOGGER.info("Debug mode turned off (now off by default); turn it on again under Configure")
    if entry.minor_version < 3:
        # 0.3.0: a database can be added more than once (with different filters), so its
        # subentry unique id is no longer the bare data source id. Entities and devices are
        # keyed on the subentry id, which does not change.
        for subentry in list(entry.subentries.values()):
            if subentry.subentry_type == SUBENTRY_DATABASE:
                unique_id = subentry_unique_id(subentry.data)
                if subentry.unique_id != unique_id:
                    hass.config_entries.async_update_subentry(entry, subentry, unique_id=unique_id)
        hass.config_entries.async_update_entry(entry, minor_version=3)
        _LOGGER.debug("Migrated %s to 1.3 (database subentry unique ids)", entry.title)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NotionConfigEntry) -> bool:
    """Set up Notion Workspace from a config entry."""
    _apply_debug(hass, entry)
    client = NotionClient(async_get_clientsession(hass), await _token_getter(hass, entry))
    try:
        me = await client.users_me()
    except NotionAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except NotionError as err:
        raise ConfigEntryNotReady(str(err)) from err
    client.remember_user(me)
    _LOGGER.debug("Authenticated as %s (%s)", me.get("name"), me.get("type"))

    runtime = NotionRuntimeData(client=client, me=me)
    for subentry_id, subentry in entry.subentries.items():
        if subentry.subentry_type == SUBENTRY_DATABASE:
            runtime.coordinators[subentry_id] = NotionDatabaseCoordinator(
                hass, entry, subentry, client, entry.data.get(CONF_USER_ID)
            )
        elif subentry.subentry_type == SUBENTRY_PAGE:
            runtime.coordinators[subentry_id] = NotionPageCoordinator(hass, entry, subentry, client)

    # A single failing database or page must not block the others, so no
    # first-refresh-or-raise here; failed coordinators show as unavailable.
    await asyncio.gather(*(coordinator.async_refresh() for coordinator in runtime.coordinators.values()))
    for coordinator in runtime.coordinators.values():
        if isinstance(coordinator.last_exception, ConfigEntryAuthFailed):
            raise coordinator.last_exception

    entry.runtime_data = runtime
    _remove_stale(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


def _remove_stale(hass: HomeAssistant, entry: NotionConfigEntry) -> None:
    """Remove devices, entities and repair issues left behind by removed subentries or old settings.

    Home Assistant removes a subentry's device and entities when the subentry is deleted; this
    also catches what earlier versions or changed settings left behind (a deselected property,
    a calendar turned off, a page property that became editable).
    """
    entity_registry = er.async_get(hass)
    expected = {
        subentry_id: expected_unique_ids(subentry) for subentry_id, subentry in entry.subentries.items()
    }
    for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
        subentry_id = entity.config_subentry_id
        if subentry_id is None:
            continue
        if subentry_id not in expected or entity.unique_id not in expected[subentry_id]:
            _LOGGER.debug("Removing stale entity %s (%s)", entity.entity_id, entity.unique_id)
            entity_registry.async_remove(entity.entity_id)
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        ids = {identifier for domain, identifier in device.identifiers if domain == DOMAIN}
        if ids and not ids & expected.keys():
            _LOGGER.debug("Removing device %s of a removed subentry", device.name)
            device_registry.async_remove_device(device.id)
    # Repair issues of subentries that no longer exist in any entry of this integration.
    known = {
        subentry_id for other in hass.config_entries.async_entries(DOMAIN) for subentry_id in other.subentries
    }
    for domain, issue_key in list(ir.async_get(hass).issues):
        if domain != DOMAIN or not issue_key.startswith(INACCESSIBLE_PREFIX):
            continue
        if issue_key.removeprefix(INACCESSIBLE_PREFIX) not in known:
            ir.async_delete_issue(hass, DOMAIN, issue_key)


async def _async_update_listener(hass: HomeAssistant, entry: NotionConfigEntry) -> None:
    """Reload when options or subentries change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: NotionConfigEntry) -> None:
    """Remove the repair issues of a deleted entry."""
    for subentry_id in entry.subentries:
        ir.async_delete_issue(hass, DOMAIN, inaccessible_issue_id(subentry_id))


async def async_unload_entry(hass: HomeAssistant, entry: NotionConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        _restore_log_level(hass, entry)
    return unloaded
