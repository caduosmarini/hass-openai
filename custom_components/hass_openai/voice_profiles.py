"""Shared voice profiles for a connection's conversation and synthesis."""

from collections.abc import Iterator, Mapping
from typing import TypedDict

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import CONF_VOICE_PROFILES, DOMAIN, PANEL_PATH

DATA_SELECTED_VOICE_PROFILES: HassKey[dict[str, str]] = HassKey(
    f"{DOMAIN}_selected_voice_profiles"
)
DEFAULT_PROFILE_OPTIONS = {"pt": "Padrão", "en": "Default"}


class VoiceProfile(TypedDict):
    """A named set of pronunciation and vocabulary instructions."""

    id: str
    name: str
    prompt: str


def voice_profile_select_unique_id(entry_id: str) -> str:
    """Keep the selector's registry identity across updates."""
    return f"{entry_id}_voice_profile"


def voice_profile_panel_url(subentry_id: str) -> str:
    """Open the voice settings for a synthesis device from its device page."""
    return f"homeassistant://{PANEL_PATH}?tab=voice&subentry_id={subentry_id}"


def voice_profiles(
    entry: ConfigEntry, *, exclude_subentry_id: str | None = None
) -> Iterator[VoiceProfile]:
    """Yield the profiles saved in the connection's synthesis settings."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type == "tts" and subentry.subentry_id != exclude_subentry_id:
            yield from subentry.data.get(CONF_VOICE_PROFILES, ())


def validate_voice_profiles(
    rows: list[VoiceProfile], existing: Iterator[VoiceProfile]
) -> None:
    """Normalize edited profiles and require distinct IDs and option labels."""
    saved = list(existing)
    ids = {row["id"] for row in saved}
    names = {
        name.casefold()
        for name in (*DEFAULT_PROFILE_OPTIONS.values(), *(row["name"] for row in saved))
    }
    for row in rows:
        profile_id = row["id"].strip()
        name = row["name"].strip()
        if not name or len(name) > 255:
            raise ValueError("Use um nome de perfil com até 255 caracteres.")
        if name.casefold() in names:
            raise ValueError(f'Já existe uma opção de perfil chamada "{name}" nesta conexão.')
        if not profile_id or profile_id in ids:
            raise ValueError("Cada perfil de voz precisa ter um identificador único.")
        names.add(name.casefold())
        ids.add(profile_id)
        row.update(id=profile_id, name=name, prompt=row["prompt"].strip())


@callback
def async_voice_profile_prompt(hass: HomeAssistant, entry: ConfigEntry) -> str:
    """Return the currently selected profile's instructions."""
    selected = hass.data.get(DATA_SELECTED_VOICE_PROFILES, {}).get(entry.entry_id)
    if selected is None:
        return ""
    return next(
        (profile["prompt"] for profile in voice_profiles(entry) if profile["id"] == selected),
        "",
    )


@callback
def async_voice_conversation_instructions(
    hass: HomeAssistant, entry: ConfigEntry
) -> str:
    """Direct the conversation model to apply the voice profile to its reply."""
    if prompt := async_voice_profile_prompt(hass, entry):
        return (
            "Voice profile for the user-facing reply. Apply its language, dialect "
            "and vocabulary guidance when writing the words to be spoken. "
            "Leave entity names and tool arguments intact.\n"
            f"{prompt}"
        )
    return ""
