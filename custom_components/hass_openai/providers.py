"""Resolve the configured API connection for each profile capability."""

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import (
    API_PROTOCOL_CHAT,
    API_PROTOCOL_RESPONSES,
    CONF_API_PROTOCOL,
    CONF_BASE_URL,
    CONF_DECISIONS_PROVIDER_ENTRY,
    CONF_ELEVENLABS_API_KEY,
    CONF_PROVIDER_ENTRY,
    DEEPSEEK_BASE_URL,
    DEEPSEEK_DEFAULT_MODEL,
    DEFAULT_BASE_URL,
    DOMAIN,
    RECOMMENDED_DECISION_MODEL,
)

_MODELS_KEY = f"{DOMAIN}_connection_models"


def connection_base_url(data: Mapping[str, Any]) -> str:
    """Return the endpoint used by this API connection."""
    return data.get(CONF_BASE_URL) or DEFAULT_BASE_URL


def is_deepseek(entry: ConfigEntry) -> bool:
    """Return whether this connection targets the official DeepSeek endpoint."""
    url = urlsplit(connection_base_url(entry.data))
    return url.scheme == "https" and url.netloc == urlsplit(DEEPSEEK_BASE_URL).netloc


def is_official_openai(entry: ConfigEntry) -> bool:
    """Return whether this connection targets the official OpenAI API."""
    return connection_base_url(entry.data).rstrip("/") == DEFAULT_BASE_URL


def uses_chat_completions(entry: ConfigEntry) -> bool:
    """Honor an explicit protocol and recognize DeepSeek in automatic mode."""
    protocol = entry.data.get(CONF_API_PROTOCOL)
    if protocol in (API_PROTOCOL_RESPONSES, API_PROTOCOL_CHAT):
        return protocol == API_PROTOCOL_CHAT
    return is_deepseek(entry)


def supports_decisions(entry: ConfigEntry) -> bool:
    """Recognize native Decisions connections and the DeepSeek classifier."""
    return is_deepseek(entry) or is_official_openai(entry) or not uses_chat_completions(entry)


def default_decision_model(entry: ConfigEntry) -> str:
    """Use a compatible default for the chosen evaluation connection."""
    return DEEPSEEK_DEFAULT_MODEL if is_deepseek(entry) else RECOMMENDED_DECISION_MODEL


@callback
def resolve_provider_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    settings: Mapping[str, Any],
    feature: str,
    *,
    require_loaded: bool = True,
) -> ConfigEntry:
    """Use the selected connection, or preserve the profile's original connection."""
    field = CONF_DECISIONS_PROVIDER_ENTRY if feature == "decisions" else CONF_PROVIDER_ENTRY
    if provider_id := settings.get(field):
        provider = hass.config_entries.async_get_entry(provider_id)
        if provider is None or provider.domain != DOMAIN or provider.disabled_by is not None:
            raise HomeAssistantError("A conexão selecionada não está disponível.")
        if require_loaded and provider.state is not ConfigEntryState.LOADED:
            raise HomeAssistantError(f"A conexão {provider.title} ainda não está disponível.")
    else:
        provider = entry
    if feature in ("decisions", "evaluation") and not supports_decisions(provider):
        raise HomeAssistantError("Selecione OpenAI, DeepSeek ou uma conexão compatível com o Decisions.")
    if feature == "realtime" and not is_official_openai(provider):
        raise HomeAssistantError("O Relay Realtime requer uma conexão oficial da OpenAI.")
    return provider


@callback
def cache_provider_models(hass: HomeAssistant, entry: ConfigEntry, models: list[str]) -> None:
    """Keep a small model catalog from the successful connection check."""
    catalogs = hass.data.setdefault(_MODELS_KEY, {})
    catalogs[entry.entry_id] = sorted(set(models))[:300]

    @callback
    def clear_models() -> None:
        catalogs.pop(entry.entry_id, None)

    entry.async_on_unload(clear_models)


@callback
def provider_choices(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Return connection labels and capabilities without exposing keys or URLs."""
    catalogs = hass.data.get(_MODELS_KEY, {})
    return [
        {
            "id": entry.entry_id,
            "title": entry.title,
            "protocol": API_PROTOCOL_CHAT if uses_chat_completions(entry) else API_PROTOCOL_RESPONSES,
            "official": is_official_openai(entry),
            "deepseek": is_deepseek(entry),
            "decisions": supports_decisions(entry),
            "elevenlabs": bool(entry.data.get(CONF_ELEVENLABS_API_KEY)),
            "models": catalogs.get(entry.entry_id, []),
        }
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.disabled_by is None
    ]
