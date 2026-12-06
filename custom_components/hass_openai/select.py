"""Expose the active voice profile to Home Assistant and its automations."""

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity, RestoredExtraData

from .const import DOMAIN
from .voice_profiles import (
    DATA_SELECTED_VOICE_PROFILES,
    DEFAULT_PROFILE_OPTIONS,
    voice_profile_select_unique_id,
    voice_profiles,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add one shared voice profile selector for each connection with synthesis."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type == "tts":
            async_add_entities(
                [VoiceProfileSelect(hass, entry, subentry)],
                config_subentry_id=subentry.subentry_id,
            )
            return


class VoiceProfileSelect(SelectEntity, RestoreEntity):
    """Select a saved voice profile by name and restore it by stable ID."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True
    _attr_icon = "mdi:account-voice"
    _attr_should_poll = False

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, subentry: ConfigSubentry
    ) -> None:
        """Build the options for the lifetime of this configuration."""
        self._entry_id = entry.entry_id
        portuguese = hass.config.language.split("-")[0] == "pt"
        self._default = DEFAULT_PROFILE_OPTIONS["pt" if portuguese else "en"]
        self._attr_name = "Perfil de voz" if portuguese else "Voice profile"
        self._attr_unique_id = voice_profile_select_unique_id(entry.entry_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            entry_type=DeviceEntryType.SERVICE,
        )
        self._ids_by_name: dict[str, str | None] = {self._default: None}
        self._ids_by_name.update(
            (profile["name"], profile["id"]) for profile in voice_profiles(entry)
        )
        self._names_by_id = {
            profile_id: name for name, profile_id in self._ids_by_name.items()
        }
        self._attr_options = list(self._ids_by_name)
        self._attr_current_option = self._default

    async def async_added_to_hass(self) -> None:
        """Restore the same profile after its name changes or after restart."""
        await super().async_added_to_hass()
        if data := await self.async_get_last_extra_data():
            self._async_apply_option(
                self._names_by_id.get(data.as_dict().get("profile_id"), self._default)
            )

    async def async_will_remove_from_hass(self) -> None:
        """Drop the active profile while the selector is unloaded."""
        self.hass.data.get(DATA_SELECTED_VOICE_PROFILES, {}).pop(self._entry_id, None)
        await super().async_will_remove_from_hass()

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        """Persist the profile ID independently from its label."""
        return RestoredExtraData({"profile_id": self._ids_by_name[self._attr_current_option]})

    async def async_select_option(self, option: str) -> None:
        """Apply the profile to subsequent requests without reloading the entry."""
        self._async_apply_option(option)
        self.async_write_ha_state()

    @callback
    def _async_apply_option(self, option: str) -> None:
        self._attr_current_option = option
        active = self.hass.data.setdefault(DATA_SELECTED_VOICE_PROFILES, {})
        if (profile_id := self._ids_by_name[option]) is None:
            active.pop(self._entry_id, None)
        else:
            active[self._entry_id] = profile_id
