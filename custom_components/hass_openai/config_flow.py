"""Config flow for OpenAI Conversation integration.

Adapted for the Hass OpenAI custom integration.
"""

from abc import abstractmethod
from collections.abc import Mapping
from hashlib import sha256
import json
import logging
from typing import Any, override
from urllib.parse import urlsplit

import httpx
import openai
import probatio

from homeassistant import data_entry_flow
from homeassistant.components.zone import ENTITY_ID_HOME
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_API_KEY,
    CONF_DEVICE_ID,
    CONF_ENTITY_ID,
    CONF_LLM_HASS_API,
    CONF_NAME,
    CONF_PROMPT,
    EntityStateAttribute,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers import llm, template
from homeassistant.helpers.field_visibility import FieldCondition
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    DeviceSelector,
    DeviceSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    LanguageSelector,
    LanguageSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorField,
    Selector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TemplateSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.typing import VolDictType

from . import create_client, get_base_url
from .assist_snapshot import AssistSnapshot, async_assist_snapshot_info
from .providers import resolve_provider_entry
from .const import (
    API_PROTOCOL_AUTO,
    API_PROTOCOL_CHAT,
    API_PROTOCOL_RESPONSES,
    CONF_AREA_INSTRUCTIONS,
    CONF_API_PROTOCOL,
    CONF_BASE_URL,
    CONF_CHAT_MODEL,
    CONF_CODE_INTERPRETER,
    CONF_CONVERSATION_DECISIONS,
    CONF_CONVERSATION_ROUTES,
    CONF_CONVERSATION_SHORTCUTS,
    CONF_DECISIONS_MIN_CONFIDENCE,
    CONF_DECISIONS_MODEL,
    CONF_DECISIONS_PROVIDER_ENTRY,
    CONF_DECISIONS_TRIAGE_CONFIDENCE,
    CONF_DECISION_CHOICES,
    CONF_DECISION_QUESTIONS,
    CONF_DECISIONS_ENABLED,
    CONF_DEVICE_INSTRUCTIONS,
    CONF_ELEVENLABS_API_KEY,
    CONF_ELEVENLABS_VOICE_ID,
    CONF_EXPANDED_DECISIONS,
    CONF_IMAGE_MODEL,
    CONF_MAX_TOKENS,
    CONF_ORIGIN_CONTROL_POLICY,
    CONF_ORIGIN_RULES,
    CONF_ORIGIN_TARGET,
    CONF_ORIGIN_TEXT,
    CONF_PRELOAD_ASSIST_ENTITIES,
    CONF_PRO_MODE,
    CONF_PROVIDER,
    CONF_PROVIDER_ENTRY,
    CONF_RELAY_NOISE_REDUCTION,
    CONF_RELAY_SESSION_OPTIONS,
    CONF_RELAY_SPEED,
    CONF_RELAY_TOKEN,
    CONF_RELAY_TOKEN_HASH,
    CONF_RELAY_TRANSCRIPTION_KEYWORDS,
    CONF_RELAY_TRANSCRIPTION_LANGUAGE,
    CONF_RELAY_TRANSCRIPTION_MODEL,
    CONF_RELAY_VOICE,
    CONF_REASONING_EFFORT,
    CONF_REASONING_SUMMARY,
    CONF_RECOMMENDED,
    CONF_SCENE_SHORTCUTS,
    CONF_SERVICE_TIER,
    CONF_MUSIC_STOP_SHORTCUTS,
    CONF_SHORTCUT_LOCAL_TIME,
    CONF_SHORTCUT_OPTION,
    CONF_SHORTCUT_SENTENCES,
    CONF_SHORTCUT_SOURCE_AREAS,
    CONF_SHORTCUT_SOURCE_DEVICES,
    CONF_SHORTCUTS_ENABLED,
    CONF_SPEAKER_ID_TOKEN,
    CONF_SPEAKER_ID_URL,
    CONF_STT_LANGUAGE_MODE,
    CONF_STT_PREFERRED_LANGUAGE,
    CONF_STT_SECONDARY_LANGUAGE,
    CONF_STORE_RESPONSES,
    CONF_TEMPERATURE,
    CONF_TEMPERATURE_SHORTCUTS,
    CONF_TOP_P,
    CONF_TTS_SPEED,
    CONF_VERBOSITY,
    CONF_VOICE_PROFILES,
    CONF_WEB_SEARCH,
    CONF_WEB_SEARCH_CITY,
    CONF_WEB_SEARCH_CONTEXT_SIZE,
    CONF_WEB_SEARCH_COUNTRY,
    CONF_WEB_SEARCH_INLINE_CITATIONS,
    CONF_WEB_SEARCH_REGION,
    CONF_WEB_SEARCH_TIMEZONE,
    CONF_WEB_SEARCH_USER_LOCATION,
    DEFAULT_AI_TASK_NAME,
    DEFAULT_BASE_URL,
    DEEPSEEK_BASE_URL,
    DEFAULT_CONVERSATION_NAME,
    DEFAULT_ELEVENLABS_STT_MODEL,
    DEFAULT_ELEVENLABS_TTS_MODEL,
    DEFAULT_ENTRY_TITLE,
    DEFAULT_EVALUATION_NAME,
    DEFAULT_REALTIME_RELAY_VERBOSITY,
    DEFAULT_STT_MODEL,
    DEFAULT_STT_NAME,
    DEFAULT_STT_PROMPT,
    DEFAULT_TTS_MODEL,
    DEFAULT_TTS_NAME,
    DOMAIN,
    GPT_TRANSCRIBE_MODEL,
    PROVIDER_ELEVENLABS,
    PROVIDER_OPENAI,
    REALTIME_RELAY_INHERIT,
    REALTIME_RELAY_MODELS,
    REALTIME_RELAY_NOISE_MODES,
    REALTIME_RELAY_PATH,
    REALTIME_RELAY_REASONING_LEVELS,
    REALTIME_RELAY_SUBENTRY_TYPE,
    REALTIME_RELAY_TRANSCRIPTION_MODELS,
    REALTIME_RELAY_VERBOSITY_INSTRUCTIONS,
    REALTIME_RELAY_VOICES,
    REALTIME_TTS_MAX_SPEED,
    REALTIME_TTS_MODELS,
    RECOMMENDED_AI_TASK_OPTIONS,
    RECOMMENDED_CHAT_MODEL,
    RECOMMENDED_CODE_INTERPRETER,
    RECOMMENDED_CONVERSATION_OPTIONS,
    RECOMMENDED_DECISION_MODEL,
    RECOMMENDED_EVALUATION_OPTIONS,
    RECOMMENDED_IMAGE_MODEL,
    RECOMMENDED_MAX_TOKENS,
    RECOMMENDED_PRO_MODE,
    RECOMMENDED_REASONING_EFFORT,
    RECOMMENDED_REASONING_SUMMARY,
    RECOMMENDED_SERVICE_TIER,
    RECOMMENDED_STORE_RESPONSES,
    RECOMMENDED_STT_MODEL,
    RECOMMENDED_STT_OPTIONS,
    RECOMMENDED_TEMPERATURE,
    RECOMMENDED_TOP_P,
    RECOMMENDED_TTS_OPTIONS,
    RECOMMENDED_TTS_SPEED,
    RECOMMENDED_VERBOSITY,
    RECOMMENDED_WEB_SEARCH,
    RECOMMENDED_WEB_SEARCH_CONTEXT_SIZE,
    RECOMMENDED_WEB_SEARCH_INLINE_CITATIONS,
    RECOMMENDED_WEB_SEARCH_USER_LOCATION,
    SCRIBE_V3_MODEL,
    STT_LANGUAGE_AUTO,
    STT_LANGUAGE_PIPELINE,
    STT_LANGUAGE_PREFERRED,
    SUPPORTED_ULTRAFAST_MODELS,
    UNSUPPORTED_CODE_INTERPRETER_MODELS,
    UNSUPPORTED_FLEX_SERVICE_TIERS_MODELS,
    UNSUPPORTED_IMAGE_MODELS,
    UNSUPPORTED_MODELS,
    UNSUPPORTED_PRIORITY_SERVICE_TIERS_MODELS,
    UNSUPPORTED_WEB_SEARCH_MODELS,
)
from .conversation_history import CONF_HISTORY_LIMIT
from .conversation_shortcuts import conversation_shortcuts
from .decisions import conversation_questions
from .instructions import async_conversation_instructions
from .realtime_settings import is_realtime_model, realtime_transcription_language
from .relay_context import (
    DATA_ECHO_CONTEXT_ESTIMATES,
    async_relay_context,
    estimate_text_tokens,
)

_LOGGER = logging.getLogger(__name__)
CONF_REMOVE_ELEVENLABS_KEY = "remove_elevenlabs_key"
CONF_RECALCULATE_TOKEN_ESTIMATE = "recalculate_token_estimate"
CONF_CUSTOM_AUDIO_MODEL = "custom_audio_model"
OTHER_AUDIO_MODEL = "__other__"

CHAT_MODELS = (
    "gpt-6-luna",
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "gpt-6.2-astra",
    "gpt-6.1-sol",
    "gpt-6-astra",
    "gpt-5.6-sol",
    "gpt-5.4-mini",
    RECOMMENDED_CHAT_MODEL,
)
IMAGE_MODELS = (
    "gpt-image-2.6-flare",
    "gpt-image-2.6-sunburst",
    RECOMMENDED_IMAGE_MODEL,
    "gpt-image-2.5-sunburst",
    "gpt-image-2",
    "gpt-image-1.5",
    "gpt-image-1-mini",
)


def _model_selector(models: tuple[str, ...]) -> SelectSelector:
    """Offer model presets and allow a compatible model ID from another provider."""
    return SelectSelector(
        SelectSelectorConfig(
            options=list(models),
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="model",
            custom_value=True,
        )
    )


def _origin_instructions_section(
    target_selector: Selector[Any], translation_key: str
) -> data_entry_flow.section:
    """Build a repeatable list of instructions with a registry-backed target."""
    return data_entry_flow.section(
        probatio.Schema(
            {
                probatio.Optional(CONF_ORIGIN_RULES, default=list): ObjectSelector(
                    {
                        "fields": {
                            CONF_ORIGIN_TARGET: {
                                "required": True,
                                "selector": target_selector,
                            },
                            CONF_ORIGIN_TEXT: {
                                "required": True,
                                "selector": TextSelector(
                                    TextSelectorConfig(multiline=True)
                                ),
                            },
                        },
                        "multiple": True,
                        "label_field": CONF_ORIGIN_TARGET,
                        "description_field": CONF_ORIGIN_TEXT,
                        "translation_key": translation_key,
                    }
                )
            }
        ),
        {"collapsed": True},
    )


def _conversation_decisions_section() -> data_entry_flow.section:
    """Build the optional Decisions configuration for a conversation agent."""
    return data_entry_flow.section(
        probatio.Schema(
            {
                probatio.Optional(CONF_DECISIONS_ENABLED, default=False): bool,
                probatio.Optional(CONF_DECISION_QUESTIONS, default=list): ObjectSelector(
                    {
                        "fields": {
                            CONF_NAME: {"required": True, "selector": TextSelector()},
                            CONF_ORIGIN_TEXT: {
                                "required": True,
                                "selector": TextSelector(
                                    TextSelectorConfig(multiline=True)
                                ),
                            },
                            CONF_DECISION_CHOICES: {
                                "selector": TextSelector(
                                    TextSelectorConfig(multiline=True)
                                ),
                            },
                        },
                        "multiple": True,
                        "label_field": CONF_NAME,
                        "description_field": CONF_ORIGIN_TEXT,
                        "translation_key": "conversation_decision_question",
                    }
                ),
            }
        ),
        {"collapsed": True},
    )


def _conversation_shortcut_selector(*, scene: bool) -> ObjectSelector:
    """Build repeatable shortcut rows with an appropriate entity selector."""
    entity_filter: EntitySelectorConfig = (
        {"filter": {"domain": "input_select"}}
        if scene
        else {"filter": {"domain": "sensor", "device_class": "temperature"}}
    )
    fields: dict[str, ObjectSelectorField] = {
        CONF_NAME: {"required": True, "selector": TextSelector()},
        CONF_ENTITY_ID: {"required": True, "selector": EntitySelector(entity_filter)},
    }
    if scene:
        fields[CONF_SHORTCUT_OPTION] = {"required": True, "selector": TextSelector()}
    fields.update(
        {
            CONF_ORIGIN_TEXT: {
                "required": True,
                "selector": TextSelector(TextSelectorConfig(multiline=True)),
            },
            CONF_SHORTCUT_SENTENCES: {
                "selector": TextSelector(TextSelectorConfig(multiline=True)),
            },
            CONF_SHORTCUT_SOURCE_AREAS: {
                "selector": AreaSelector(AreaSelectorConfig(multiple=True)),
            },
            CONF_SHORTCUT_SOURCE_DEVICES: {
                "selector": DeviceSelector(DeviceSelectorConfig(multiple=True)),
            },
        }
    )
    return ObjectSelector(
        {
            "fields": fields,
            "multiple": True,
            "label_field": CONF_NAME,
            "description_field": CONF_ENTITY_ID,
            "translation_key": (
                "conversation_scene_shortcut"
                if scene
                else "conversation_temperature_shortcut"
            ),
        }
    )


def _conversation_shortcuts_section() -> data_entry_flow.section:
    """Build the optional local shortcuts configuration for a conversation agent."""
    return data_entry_flow.section(
        probatio.Schema(
            {
                probatio.Optional(CONF_SHORTCUTS_ENABLED, default=False): bool,
                probatio.Optional(CONF_SHORTCUT_LOCAL_TIME, default=True): bool,
                probatio.Optional(CONF_MUSIC_STOP_SHORTCUTS, default=list): ObjectSelector(
                    {
                        "fields": {
                            CONF_DEVICE_ID: {"required": True, "selector": DeviceSelector()},
                            CONF_ENTITY_ID: {
                                "required": True,
                                "selector": EntitySelector({"filter": {"domain": "media_player"}}),
                            },
                        },
                        "multiple": True,
                        "label_field": CONF_ENTITY_ID,
                        "translation_key": "conversation_music_stop_shortcut",
                    }
                ),
                probatio.Optional(CONF_TEMPERATURE_SHORTCUTS, default=list): (
                    _conversation_shortcut_selector(scene=False)
                ),
                probatio.Optional(CONF_SCENE_SHORTCUTS, default=list): (
                    _conversation_shortcut_selector(scene=True)
                ),
            }
        ),
        {"collapsed": True},
    )


STEP_REAUTH_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(probatio.Secret(CONF_API_KEY)): str,
    }
)
_API_PROTOCOL_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=[
            SelectOptionDict(label="Automático / Automatic", value=API_PROTOCOL_AUTO),
            SelectOptionDict(label="Responses API", value=API_PROTOCOL_RESPONSES),
            SelectOptionDict(label="Chat Completions", value=API_PROTOCOL_CHAT),
        ],
        mode=SelectSelectorMode.DROPDOWN,
    )
)
STEP_USER_DATA_SCHEMA = STEP_REAUTH_DATA_SCHEMA.extend(
    {
        probatio.Optional(CONF_NAME): str,
        probatio.Optional(CONF_BASE_URL): str,
        probatio.Optional(CONF_API_PROTOCOL, default=API_PROTOCOL_AUTO): _API_PROTOCOL_SELECTOR,
        probatio.Optional("connection_only", default=False): bool,
        probatio.Optional(probatio.Secret(CONF_ELEVENLABS_API_KEY)): str,
    }
)
STEP_RECONFIGURE_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Optional(probatio.Secret(CONF_API_KEY)): str,
        probatio.Optional(CONF_BASE_URL): str,
        probatio.Optional(CONF_API_PROTOCOL, default=API_PROTOCOL_AUTO): _API_PROTOCOL_SELECTOR,
        probatio.Optional(probatio.Secret(CONF_ELEVENLABS_API_KEY)): str,
    }
)


def normalize_base_url(value: str) -> str:
    """Validate and normalize an alternative API base URL."""
    url = httpx.URL(value)
    if (
        url.scheme not in ("http", "https")
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        raise httpx.InvalidURL("Expected an HTTP or HTTPS API base URL")
    return str(url).rstrip("/")


async def validate_input(hass: HomeAssistant, data: dict[str, Any]) -> None:
    """Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """
    client = create_client(hass, data)
    await client.models.list(timeout=10.0)


class OpenAIConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for OpenAI Conversation."""

    VERSION = 2
    MINOR_VERSION = 8

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        return await self._async_step_api_key(user_input, "user")

    async def _async_step_api_key(
        self, user_input: dict[str, Any] | None, step_id: str
    ) -> ConfigFlowResult:
        """Handle the API connection form."""
        errors: dict[str, str] = {}
        entry = None
        schema = STEP_USER_DATA_SCHEMA
        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            schema = STEP_REAUTH_DATA_SCHEMA
        elif self.source == SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            schema = STEP_RECONFIGURE_DATA_SCHEMA
            if entry.data.get(CONF_ELEVENLABS_API_KEY):
                schema = schema.extend(
                    {probatio.Optional(CONF_REMOVE_ELEVENLABS_KEY): bool}
                )

        saved_data = entry.data if entry is not None else {}
        suggested_url = (user_input or {}).get(
            CONF_BASE_URL, saved_data.get(CONF_BASE_URL, "")
        )

        if user_input is not None:
            data = dict(saved_data)
            if api_key := user_input.get(CONF_API_KEY, "").strip():
                data[CONF_API_KEY] = api_key
            if self.source != SOURCE_REAUTH:
                try:
                    if base_url := suggested_url.strip():
                        data[CONF_BASE_URL] = normalize_base_url(base_url)
                    else:
                        data.pop(CONF_BASE_URL, None)
                except httpx.InvalidURL:
                    errors[CONF_BASE_URL] = "invalid_base_url"
                protocol = user_input.get(CONF_API_PROTOCOL, API_PROTOCOL_AUTO)
                if protocol == API_PROTOCOL_AUTO:
                    data.pop(CONF_API_PROTOCOL, None)
                else:
                    data[CONF_API_PROTOCOL] = protocol

                if user_input.get(CONF_REMOVE_ELEVENLABS_KEY):
                    data.pop(CONF_ELEVENLABS_API_KEY, None)
                elif elevenlabs_key := user_input.get(CONF_ELEVENLABS_API_KEY, "").strip():
                    data[CONF_ELEVENLABS_API_KEY] = elevenlabs_key

            if not api_key and (
                self.source != SOURCE_RECONFIGURE
                or not data.get(CONF_API_KEY)
                or get_base_url(data) != get_base_url(saved_data)
            ):
                errors[CONF_API_KEY] = "api_key_required"

            if not errors:
                self._abort_duplicate_connection(data)
                if error := await self._async_validate_connection(data):
                    errors["base"] = error

            if not errors:
                self._abort_duplicate_connection(data)
                if entry is not None:
                    if entry.update_listeners:
                        return self.async_update_and_abort(entry, data=data)
                    return self.async_update_reload_and_abort(entry, data=data)
                endpoint = httpx.URL(get_base_url(data))
                deepseek = endpoint.scheme == "https" and endpoint.host == httpx.URL(DEEPSEEK_BASE_URL).host
                if deepseek:
                    title = "DeepSeek"
                elif get_base_url(data) == DEFAULT_BASE_URL:
                    title = DEFAULT_ENTRY_TITLE
                else:
                    title = f"{DEFAULT_ENTRY_TITLE} · {endpoint.host}"
                connection_only = (
                    user_input.get("connection_only")
                    or protocol == API_PROTOCOL_CHAT
                    or (protocol == API_PROTOCOL_AUTO and deepseek)
                )
                return self.async_create_entry(
                    title=user_input.get(CONF_NAME, "").strip() or title,
                    data=data,
                    subentries=[] if connection_only else [
                        {
                            "subentry_type": "conversation",
                            "data": RECOMMENDED_CONVERSATION_OPTIONS,
                            "title": DEFAULT_CONVERSATION_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "ai_task_data",
                            "data": RECOMMENDED_AI_TASK_OPTIONS,
                            "title": DEFAULT_AI_TASK_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "ai_task_evaluate",
                            "data": RECOMMENDED_EVALUATION_OPTIONS,
                            "title": DEFAULT_EVALUATION_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "stt",
                            "data": RECOMMENDED_STT_OPTIONS,
                            "title": DEFAULT_STT_NAME,
                            "unique_id": None,
                        },
                        {
                            "subentry_type": "tts",
                            "data": RECOMMENDED_TTS_OPTIONS,
                            "title": DEFAULT_TTS_NAME,
                            "unique_id": None,
                        },
                    ],
                )

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {
                    CONF_BASE_URL: suggested_url,
                    CONF_API_PROTOCOL: (user_input or {}).get(
                        CONF_API_PROTOCOL, saved_data.get(CONF_API_PROTOCOL, API_PROTOCOL_AUTO)
                    ),
                    "connection_only": (user_input or {}).get("connection_only", False),
                    CONF_NAME: (user_input or {}).get(CONF_NAME, ""),
                },
            ),
            errors=errors,
            description_placeholders={
                "instructions_url": "https://www.home-assistant.io/integrations/openai_conversation/#prerequisites",
            },
        )

    def _abort_duplicate_connection(self, data: dict[str, Any]) -> None:
        """Abort if the endpoint and API key are already configured."""
        for entry in self._async_current_entries(include_ignore=False):
            if (
                entry.entry_id != self.context.get("entry_id")
                and entry.data.get(CONF_API_KEY) == data[CONF_API_KEY]
                and get_base_url(entry.data) == get_base_url(data)
            ):
                raise data_entry_flow.AbortFlow("already_configured")

    async def _async_validate_connection(self, data: dict[str, Any]) -> str | None:
        """Return the form error for a failed connection."""
        try:
            await validate_input(self.hass, data)
        except openai.APIConnectionError:
            return "cannot_connect"
        except openai.AuthenticationError:
            return "invalid_auth"
        except Exception:
            _LOGGER.exception("Unexpected exception")
            return "unknown"
        return None

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Perform reauth upon an API authentication error."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Dialog that informs the user that reauth is required."""
        return await self._async_step_api_key(user_input, "reauth_confirm")

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of the API connection."""
        return await self._async_step_api_key(user_input, "reconfigure")

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return subentries supported by this integration."""
        return {
            "conversation": OpenAISubentryFlowHandler,
            "ai_task_data": OpenAISubentryFlowHandler,
            "ai_task_evaluate": OpenAISubentryEvaluationFlowHandler,
            "stt": OpenAISubentrySTTFlowHandler,
            "tts": OpenAISubentryTTSFlowHandler,
            REALTIME_RELAY_SUBENTRY_TYPE: OpenAIRealtimeRelayFlowHandler,
        }


class OpenAIRealtimeRelayFlowHandler(ConfigSubentryFlow):
    """Configure an OpenAI Realtime relay for a paired device."""

    _pending_token_hash: str | None = None

    @staticmethod
    def _session_options_section() -> data_entry_flow.section:
        """Build the optional, per-relay session settings."""
        schema: VolDictType = {
            probatio.Optional(key, default=REALTIME_RELAY_INHERIT): SelectSelector(
                SelectSelectorConfig(
                    options=[REALTIME_RELAY_INHERIT, *choices],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key=translation_key,
                    custom_value=key == CONF_CHAT_MODEL,
                )
            )
            for key, choices, translation_key in (
                (CONF_CHAT_MODEL, REALTIME_RELAY_MODELS, "realtime_relay_model"),
                (CONF_RELAY_VOICE, REALTIME_RELAY_VOICES, "realtime_relay_voice"),
                (
                    CONF_REASONING_EFFORT,
                    REALTIME_RELAY_REASONING_LEVELS,
                    "realtime_relay_reasoning",
                ),
                (
                    CONF_RELAY_NOISE_REDUCTION,
                    REALTIME_RELAY_NOISE_MODES,
                    "realtime_relay_noise_reduction",
                ),
                (
                    CONF_RELAY_TRANSCRIPTION_MODEL,
                    REALTIME_RELAY_TRANSCRIPTION_MODELS,
                    "realtime_relay_transcription_model",
                ),
            )
        }
        schema.update(
            {
                probatio.Optional(CONF_RELAY_SPEED): NumberSelector(
                    NumberSelectorConfig(
                        min=0.25,
                        max=REALTIME_TTS_MAX_SPEED,
                        step=0.01,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                probatio.Optional(CONF_RELAY_TRANSCRIPTION_LANGUAGE): LanguageSelector(
                    LanguageSelectorConfig(native_name=True)
                ),
                probatio.Optional(CONF_RELAY_TRANSCRIPTION_KEYWORDS): TextSelector(
                    TextSelectorConfig(multiline=True)
                ),
            }
        )
        return data_entry_flow.section(probatio.Schema(schema), {"collapsed": True})

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Start adding a relay."""
        return await self.async_step_init(user_input)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Create a relay and its credential."""
        return self._async_relay_form(user_input, "init")

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Edit the relay and optionally replace its credential."""
        return self._async_relay_form(user_input, "reconfigure")

    @callback
    def _async_relay_form(
        self, user_input: dict[str, Any] | None, step_id: str
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        subentry = (
            self._get_reconfigure_subentry() if step_id == "reconfigure" else None
        )
        saved = subentry.data if subentry is not None else {}
        try:
            resolve_provider_entry(self.hass, entry, saved, "realtime", require_loaded=False)
        except HomeAssistantError:
            return self.async_abort(reason="relay_official_endpoint_required")
        schema: VolDictType = {}
        if subentry is None:
            schema[probatio.Required(CONF_NAME, default="Relay Realtime")] = str
        schema.update(
            {
                probatio.Optional(CONF_RELAY_TOKEN): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                probatio.Optional(CONF_DEVICE_ID): DeviceSelector(),
                probatio.Optional(
                    CONF_VERBOSITY, default=DEFAULT_REALTIME_RELAY_VERBOSITY
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=list(REALTIME_RELAY_VERBOSITY_INSTRUCTIONS),
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="realtime_relay_verbosity",
                    )
                ),
                probatio.Optional(CONF_PROMPT): TemplateSelector(),
                probatio.Optional(
                    CONF_PRELOAD_ASSIST_ENTITIES, default=False
                ): bool,
                probatio.Optional(CONF_AREA_INSTRUCTIONS): _origin_instructions_section(
                    AreaSelector(), "area_instruction_rule"
                ),
                probatio.Optional(CONF_DEVICE_INSTRUCTIONS): _origin_instructions_section(
                    DeviceSelector(), "device_instruction_rule"
                ),
                probatio.Optional(CONF_RELAY_SESSION_OPTIONS): (
                    self._session_options_section()
                ),
                probatio.Optional(CONF_RECALCULATE_TOKEN_ESTIMATE, default=False): bool,
            }
        )

        options = dict(saved if user_input is None else user_input)
        if CONF_PROVIDER_ENTRY in saved:
            options[CONF_PROVIDER_ENTRY] = saved[CONF_PROVIDER_ENTRY]
        token = options.pop(CONF_RELAY_TOKEN, "")
        options.pop(CONF_RELAY_TOKEN_HASH, None)
        recalculate = options.pop(CONF_RECALCULATE_TOKEN_ESTIMATE, False)
        errors: dict[str, str] = {}
        if user_input is not None:
            token_hash = self._pending_token_hash or saved.get(CONF_RELAY_TOKEN_HASH)
            if not token and not token_hash and not recalculate:
                errors[CONF_RELAY_TOKEN] = "relay_token_required"
            elif token and (
                not 32 <= len(token) <= 256
                or any(not "!" <= char <= "~" for char in token)
            ):
                errors[CONF_RELAY_TOKEN] = "relay_token_invalid"
                self._pending_token_hash = None
            elif token:
                token_hash = sha256(token.encode("ascii")).hexdigest()
                self._pending_token_hash = token_hash

            if prompt := options.get(CONF_PROMPT):
                try:
                    template.Template(prompt, self.hass).ensure_valid()
                except TemplateError:
                    errors[CONF_PROMPT] = "invalid_template"

            if CONF_RELAY_SESSION_OPTIONS in options:
                session_options = dict(options[CONF_RELAY_SESSION_OPTIONS])
                options[CONF_RELAY_SESSION_OPTIONS] = session_options
                model = session_options.get(
                    CONF_CHAT_MODEL, REALTIME_RELAY_INHERIT
                ).strip()
                session_options[CONF_CHAT_MODEL] = model
                if model != REALTIME_RELAY_INHERIT and not is_realtime_model(model):
                    errors["base"] = "relay_model_invalid"
                elif (
                    locale := session_options.get(CONF_RELAY_TRANSCRIPTION_LANGUAGE)
                ) and not realtime_transcription_language(locale):
                    errors["base"] = "relay_transcription_language_invalid"
            elif CONF_RELAY_SESSION_OPTIONS in saved:
                options[CONF_RELAY_SESSION_OPTIONS] = saved[CONF_RELAY_SESSION_OPTIONS]

            if not errors and not recalculate:
                options[CONF_RELAY_TOKEN_HASH] = token_hash
                if subentry is None:
                    name = options.pop(CONF_NAME).strip() or "Relay Realtime"
                    return self.async_create_entry(title=name, data=options)
                return self.async_update_and_abort(entry, subentry, data=options)

        context = async_relay_context(self.hass, options)
        instruction_tokens = estimate_text_tokens(context.instructions)
        assist_tokens = estimate_text_tokens(context.assist_inventory)
        startup_tokens = instruction_tokens + assist_tokens
        placeholders = {
            "instruction_tokens": str(instruction_tokens),
            "assist_tokens": str(assist_tokens),
            "inventory_omitted": (
                f"⚠ {context.inventory_limit.omitted_items}"
                if context.inventory_limit is not None else "0"
            ),
            "echo_prompt_tokens": "—",
            "echo_tool_tokens": "—",
        }
        if subentry is not None:
            relay_path = f"{REALTIME_RELAY_PATH}/{entry.entry_id}/{subentry.subentry_id}"
            placeholders["relay_path"] = relay_path
            estimates = self.hass.data.get(DATA_ECHO_CONTEXT_ESTIMATES, {})
            if (echo := estimates.get(subentry.subentry_id)) is not None:
                startup_tokens += echo.instructions + echo.tools
                placeholders["echo_prompt_tokens"] = str(echo.instructions)
                placeholders["echo_tool_tokens"] = str(echo.tools)
        placeholders["startup_tokens"] = str(startup_tokens)

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(schema), options
            ),
            errors=errors,
            description_placeholders=placeholders,
        )


class OpenAISubentryFlowHandler(ConfigSubentryFlow):
    """Flow for managing OpenAI subentries."""

    options: dict[str, Any]

    @property
    def _is_new(self) -> bool:
        """Return if this is a new subentry."""
        return self.source == "user"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a subentry."""
        if self._subentry_type == "ai_task_data":
            self.options = RECOMMENDED_AI_TASK_OPTIONS.copy()
        else:
            self.options = RECOMMENDED_CONVERSATION_OPTIONS.copy()
        return await self.async_step_init()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Handle reconfiguration of a subentry."""
        self.options = self._get_reconfigure_subentry().data.copy()
        return await self.async_step_init()

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Manage initial options."""
        # abort if entry is not loaded
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        options = self.options
        errors: dict[str, str] = {}
        is_conversation = self._subentry_type == "conversation"

        hass_apis: list[SelectOptionDict] = [
            SelectOptionDict(
                label=api.name,
                value=api.id,
            )
            for api in llm.async_get_apis(self.hass)
        ]
        if suggested_llm_apis := options.get(CONF_LLM_HASS_API):
            if isinstance(suggested_llm_apis, str):
                suggested_llm_apis = [suggested_llm_apis]
            valid_apis = {api.id for api in llm.async_get_apis(self.hass)}
            options[CONF_LLM_HASS_API] = [
                api for api in suggested_llm_apis if api in valid_apis
            ]

        step_schema: VolDictType = {}

        if self._is_new:
            if self._subentry_type == "ai_task_data":
                default_name = DEFAULT_AI_TASK_NAME
            else:
                default_name = DEFAULT_CONVERSATION_NAME
            step_schema[probatio.Required(CONF_NAME, default=default_name)] = str

        if is_conversation:
            step_schema.update(
                {
                    probatio.Optional(CONF_PROMPT): TemplateSelector(),
                    probatio.Optional(
                        CONF_PRELOAD_ASSIST_ENTITIES, default=False
                    ): bool,
                    probatio.Optional(CONF_AREA_INSTRUCTIONS): _origin_instructions_section(
                        AreaSelector(), "area_instruction_rule"
                    ),
                    probatio.Optional(CONF_DEVICE_INSTRUCTIONS): _origin_instructions_section(
                        DeviceSelector(), "device_instruction_rule"
                    ),
                    probatio.Optional(CONF_CONVERSATION_SHORTCUTS): (
                        _conversation_shortcuts_section()
                    ),
                    probatio.Optional(CONF_CONVERSATION_DECISIONS): (
                        _conversation_decisions_section()
                    ),
                    probatio.Optional(CONF_LLM_HASS_API): SelectSelector(
                        SelectSelectorConfig(
                            options=hass_apis,
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                    probatio.Optional(
                        CONF_RECALCULATE_TOKEN_ESTIMATE, default=False
                    ): bool,
                }
            )

        step_schema[
            probatio.Required(CONF_CHAT_MODEL, default=RECOMMENDED_CHAT_MODEL)
        ] = _model_selector(CHAT_MODELS)
        step_schema[
            probatio.Required(
                CONF_RECOMMENDED, default=options.get(CONF_RECOMMENDED, False)
            )
        ] = bool

        not_recommended: FieldCondition = {
            "field": CONF_RECOMMENDED,
            "value": False,
        }
        step_schema.update(
            {
                data_entry_flow.Optional(
                    CONF_MAX_TOKENS,
                    default=RECOMMENDED_MAX_TOKENS,
                    visible=not_recommended,
                ): int,
                data_entry_flow.Optional(
                    CONF_TOP_P,
                    default=RECOMMENDED_TOP_P,
                    visible=not_recommended,
                ): NumberSelector(NumberSelectorConfig(min=0, max=1, step=0.05)),
                data_entry_flow.Optional(
                    CONF_TEMPERATURE,
                    default=RECOMMENDED_TEMPERATURE,
                    visible=not_recommended,
                ): NumberSelector(NumberSelectorConfig(min=0, max=2, step=0.05)),
                data_entry_flow.Optional(
                    CONF_STORE_RESPONSES,
                    default=RECOMMENDED_STORE_RESPONSES,
                    visible=not_recommended,
                ): bool,
            }
        )

        if user_input is not None:
            recalculate = False
            if is_conversation:
                recalculate = user_input.pop(CONF_RECALCULATE_TOKEN_ESTIMATE, False)
                # Empty optional fields can be omitted from the submitted form.
                for field in (
                    CONF_PROMPT,
                    CONF_AREA_INSTRUCTIONS,
                    CONF_DEVICE_INSTRUCTIONS,
                    CONF_PRELOAD_ASSIST_ENTITIES,
                    CONF_CONVERSATION_SHORTCUTS,
                ):
                    if field not in user_input:
                        options.pop(field, None)
                decisions = user_input.get(CONF_CONVERSATION_DECISIONS, {})
                if decisions.get(CONF_DECISIONS_ENABLED):
                    try:
                        conversation_questions(decisions.get(CONF_DECISION_QUESTIONS, []))
                    except ValueError:
                        errors["base"] = "invalid_decision_questions"
                user_input[CONF_CONVERSATION_DECISIONS] = decisions
                shortcuts = user_input.get(CONF_CONVERSATION_SHORTCUTS, {})
                if shortcuts.get(CONF_SHORTCUTS_ENABLED):
                    try:
                        conversation_shortcuts(shortcuts)
                    except ValueError:
                        errors.setdefault("base", "invalid_conversation_shortcuts")

            if user_input.get(CONF_LLM_HASS_API) is None:
                user_input.pop(CONF_LLM_HASS_API, None)

            model = user_input.get(CONF_CHAT_MODEL, RECOMMENDED_CHAT_MODEL).strip()
            user_input[CONF_CHAT_MODEL] = model
            if not model:
                errors[CONF_CHAT_MODEL] = "model_required"
            elif model in UNSUPPORTED_MODELS:
                errors[CONF_CHAT_MODEL] = "model_not_supported"

            if not errors and not recalculate and user_input[CONF_RECOMMENDED]:
                if CONF_PROVIDER_ENTRY in options:
                    user_input[CONF_PROVIDER_ENTRY] = options[CONF_PROVIDER_ENTRY]
                if is_conversation:
                    for field in (
                        CONF_CONVERSATION_ROUTES,
                        CONF_EXPANDED_DECISIONS,
                        CONF_ORIGIN_CONTROL_POLICY,
                        CONF_DECISIONS_MODEL,
                        CONF_DECISIONS_PROVIDER_ENTRY,
                        CONF_DECISIONS_MIN_CONFIDENCE,
                        CONF_DECISIONS_TRIAGE_CONFIDENCE,
                        CONF_HISTORY_LIMIT,
                    ):
                        if field in options:
                            user_input[field] = options[field]
                if self._is_new:
                    return self.async_create_entry(
                        title=user_input.pop(CONF_NAME),
                        data=user_input,
                    )
                return self.async_update_and_abort(
                    self._get_entry(),
                    self._get_reconfigure_subentry(),
                    data=user_input,
                )

            options.update(user_input)
            if CONF_LLM_HASS_API in options and CONF_LLM_HASS_API not in user_input:
                options.pop(CONF_LLM_HASS_API)
            if not errors and not recalculate:
                return await self.async_step_model()

        placeholders = None
        suggested_options = options
        if is_conversation:
            suggested_options = {CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT, **options}
            prompt = options.get(CONF_PROMPT)
            try:
                instructions = async_conversation_instructions(self.hass, prompt)
            except TemplateError:
                instructions = prompt or llm.DEFAULT_INSTRUCTIONS_PROMPT
            inventory = (
                async_assist_snapshot_info(self.hass, for_conversation=True)
                if options.get(CONF_PRELOAD_ASSIST_ENTITIES)
                else AssistSnapshot()
            )
            instruction_tokens = estimate_text_tokens(instructions)
            assist_tokens = estimate_text_tokens(inventory.text)
            placeholders = {
                "startup_tokens": str(instruction_tokens + assist_tokens),
                "instruction_tokens": str(instruction_tokens),
                "assist_tokens": str(assist_tokens),
                "inventory_omitted": (
                    f"⚠ {inventory.limit.omitted_items}" if inventory.limit is not None else "0"
                ),
            }

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(step_schema), suggested_options
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_model(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Manage model-specific options."""
        options = self.options
        errors: dict[str, str] = {}

        step_schema: VolDictType = {}

        model = options[CONF_CHAT_MODEL]

        if not model.startswith(tuple(UNSUPPORTED_CODE_INTERPRETER_MODELS)):
            step_schema.update(
                {
                    probatio.Optional(
                        CONF_CODE_INTERPRETER,
                        default=RECOMMENDED_CODE_INTERPRETER,
                    ): bool,
                }
            )
        elif CONF_CODE_INTERPRETER in options:
            options.pop(CONF_CODE_INTERPRETER)

        if reasoning_options := self._get_reasoning_options(model):
            step_schema.update(
                {
                    probatio.Optional(
                        CONF_REASONING_EFFORT,
                        default=RECOMMENDED_REASONING_EFFORT,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=reasoning_options,
                            translation_key=CONF_REASONING_EFFORT,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            )
        elif CONF_REASONING_EFFORT in options:
            options.pop(CONF_REASONING_EFFORT)

        if model.startswith(("gpt-5.6", "gpt-6")):
            step_schema.update(
                {
                    probatio.Optional(
                        CONF_PRO_MODE,
                        default=RECOMMENDED_PRO_MODE,
                    ): bool,
                }
            )
        elif CONF_PRO_MODE in options:
            options.pop(CONF_PRO_MODE)

        if model.startswith(("gpt-5", "gpt-6")):
            step_schema.update(
                {
                    probatio.Optional(
                        CONF_VERBOSITY,
                        default=RECOMMENDED_VERBOSITY,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=["low", "medium", "high"],
                            translation_key=CONF_VERBOSITY,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            )
        elif CONF_VERBOSITY in options:
            options.pop(CONF_VERBOSITY)

        if model.startswith(("o", "gpt-5", "gpt-6")):
            reasoning_summary_options = ["off", "auto", "concise", "detailed"]
            if model.startswith("o"):
                reasoning_summary_options.remove("concise")
            stored_summary = options.get(
                CONF_REASONING_SUMMARY, RECOMMENDED_REASONING_SUMMARY
            )
            if stored_summary not in reasoning_summary_options:
                stored_summary = RECOMMENDED_REASONING_SUMMARY
                options[CONF_REASONING_SUMMARY] = stored_summary
            step_schema.update(
                {
                    probatio.Optional(
                        CONF_REASONING_SUMMARY,
                        default=stored_summary,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=reasoning_summary_options,
                            translation_key=CONF_REASONING_SUMMARY,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            )
        elif CONF_REASONING_SUMMARY in options:
            options.pop(CONF_REASONING_SUMMARY)

        service_tiers = self._get_service_tiers(model)
        if service_tiers != ["auto", "default"]:
            step_schema[
                probatio.Optional(
                    CONF_SERVICE_TIER,
                    default=RECOMMENDED_SERVICE_TIER,
                )
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=service_tiers,
                    translation_key=CONF_SERVICE_TIER,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        else:
            options.pop(CONF_SERVICE_TIER, None)
        if options.get(CONF_SERVICE_TIER) not in service_tiers:
            options.pop(CONF_SERVICE_TIER, None)

        if not model.startswith(tuple(UNSUPPORTED_WEB_SEARCH_MODELS)):
            step_schema.update(
                {
                    probatio.Optional(
                        CONF_WEB_SEARCH,
                        default=RECOMMENDED_WEB_SEARCH,
                    ): bool,
                    probatio.Optional(
                        CONF_WEB_SEARCH_CONTEXT_SIZE,
                        default=RECOMMENDED_WEB_SEARCH_CONTEXT_SIZE,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=["low", "medium", "high"],
                            translation_key=CONF_WEB_SEARCH_CONTEXT_SIZE,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    probatio.Optional(
                        CONF_WEB_SEARCH_USER_LOCATION,
                        default=RECOMMENDED_WEB_SEARCH_USER_LOCATION,
                    ): bool,
                    probatio.Optional(
                        CONF_WEB_SEARCH_INLINE_CITATIONS,
                        default=RECOMMENDED_WEB_SEARCH_INLINE_CITATIONS,
                    ): bool,
                }
            )
        elif CONF_WEB_SEARCH in options:
            options = {
                k: v
                for k, v in options.items()
                if k
                not in (
                    CONF_WEB_SEARCH,
                    CONF_WEB_SEARCH_CONTEXT_SIZE,
                    CONF_WEB_SEARCH_USER_LOCATION,
                    CONF_WEB_SEARCH_CITY,
                    CONF_WEB_SEARCH_REGION,
                    CONF_WEB_SEARCH_COUNTRY,
                    CONF_WEB_SEARCH_TIMEZONE,
                    CONF_WEB_SEARCH_INLINE_CITATIONS,
                )
            }

        if self._subentry_type == "ai_task_data" and not model.startswith(
            tuple(UNSUPPORTED_IMAGE_MODELS)
        ):
            step_schema[
                probatio.Optional(CONF_IMAGE_MODEL, default=RECOMMENDED_IMAGE_MODEL)
            ] = _model_selector(IMAGE_MODELS)

        if user_input is not None:
            if CONF_IMAGE_MODEL in user_input:
                user_input[CONF_IMAGE_MODEL] = (
                    user_input[CONF_IMAGE_MODEL].strip() or RECOMMENDED_IMAGE_MODEL
                )
            if user_input.get(CONF_WEB_SEARCH):
                if user_input.get(CONF_REASONING_EFFORT) == "minimal":
                    errors[CONF_WEB_SEARCH] = "web_search_minimal_reasoning"
                if user_input.get(CONF_WEB_SEARCH_USER_LOCATION) and not errors:
                    user_input.update(await self._get_location_data())
                else:
                    options.pop(CONF_WEB_SEARCH_CITY, None)
                    options.pop(CONF_WEB_SEARCH_REGION, None)
                    options.pop(CONF_WEB_SEARCH_COUNTRY, None)
                    options.pop(CONF_WEB_SEARCH_TIMEZONE, None)
            if (
                user_input.get(CONF_CODE_INTERPRETER)
                and user_input.get(CONF_REASONING_EFFORT) == "minimal"
            ):
                errors[CONF_CODE_INTERPRETER] = "code_interpreter_minimal_reasoning"

            options.update(user_input)
            if not errors:
                if self._is_new:
                    return self.async_create_entry(
                        title=options.pop(CONF_NAME),
                        data=options,
                    )
                return self.async_update_and_abort(
                    self._get_entry(),
                    self._get_reconfigure_subentry(),
                    data=options,
                )

        return self.async_show_form(
            step_id="model",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(step_schema), options
            ),
            errors=errors,
        )

    def _get_reasoning_options(self, model: str) -> list[str]:
        """Get reasoning effort options based on model."""
        if not model.startswith(("o", "gpt-5", "gpt-6")) or model.startswith(
            "gpt-5-pro"
        ):
            return []

        models_reasoning_map: dict[str | tuple[str, ...], list[str]] = {
            ("gpt-6-luna", "gpt-6.1-terra"): [
                "none",
                "low",
                "medium",
                "high",
                "xhigh",
                "max",
            ],
            "gpt-6": ["low", "medium", "high", "xhigh", "max"],
            "gpt-5.6": ["none", "low", "medium", "high", "xhigh", "max"],
            ("gpt-5.2-pro", "gpt-5.4-pro", "gpt-5.5-pro"): ["medium", "high", "xhigh"],
            ("gpt-5.2", "gpt-5.3", "gpt-5.4", "gpt-5.5"): [
                "none",
                "low",
                "medium",
                "high",
                "xhigh",
            ],
            "gpt-5.1": ["none", "low", "medium", "high"],
            "gpt-5": ["minimal", "low", "medium", "high"],
            "": ["low", "medium", "high"],  # The default case
        }

        for prefix, options in models_reasoning_map.items():
            if model.startswith(prefix):
                return options
        return []  # pragma: no cover

    def _get_service_tiers(self, model: str) -> list[str]:
        """Get service tier options based on model."""
        service_tiers = ["auto"]

        if not model.startswith(tuple(UNSUPPORTED_FLEX_SERVICE_TIERS_MODELS)):
            service_tiers.append("flex")

        service_tiers.append("default")

        if not model.startswith(tuple(UNSUPPORTED_PRIORITY_SERVICE_TIERS_MODELS)):
            service_tiers.append("priority")

        if (
            model in SUPPORTED_ULTRAFAST_MODELS
            or get_base_url(self._get_entry().data) != DEFAULT_BASE_URL
        ):
            service_tiers.append("ultrafast")

        return service_tiers

    async def _get_location_data(self) -> dict[str, str]:
        """Get approximate location data of the user."""
        location_data: dict[str, str] = {}
        zone_home = self.hass.states.get(ENTITY_ID_HOME)
        if zone_home is not None:
            client = create_client(self.hass, self._get_entry().data)
            location_schema = probatio.Schema(
                {
                    probatio.Optional(
                        CONF_WEB_SEARCH_CITY,
                        description=(
                            "Free text input for the city, e.g. `San Francisco`"
                        ),
                    ): str,
                    probatio.Optional(
                        CONF_WEB_SEARCH_REGION,
                        description="Free text input for the region, e.g. `California`",
                    ): str,
                }
            )
            response = await client.responses.create(
                model=RECOMMENDED_CHAT_MODEL,
                input=[
                    {
                        "role": "system",
                        "content": "Where are the following coordinates located: "
                        f"({zone_home.attributes[EntityStateAttribute.LATITUDE]},"
                        f" {zone_home.attributes[EntityStateAttribute.LONGITUDE]})?",
                    }
                ],
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "approximate_location",
                        "description": "Approximate location data of the user "
                        "for refined web search results",
                        "schema": probatio.to_openapi(
                            location_schema, openapi_version="3.1.0"
                        ),
                        "strict": False,
                    }
                },
                store=self.options.get(
                    CONF_STORE_RESPONSES, RECOMMENDED_STORE_RESPONSES
                ),
            )
            location_data = location_schema(json.loads(response.output_text) or {})

        if self.hass.config.country:
            location_data[CONF_WEB_SEARCH_COUNTRY] = self.hass.config.country
        location_data[CONF_WEB_SEARCH_TIMEZONE] = self.hass.config.time_zone

        _LOGGER.debug("Location data: %s", location_data)

        return location_data


class AudioSubentryFlowHandler(ConfigSubentryFlow):
    """Choose and configure an audio provider for a subentry."""

    options: dict[str, Any]
    openai_options: dict[str, Any]
    openai_name: str
    openai_default_model: str
    openai_models: list[str]
    elevenlabs_name: str
    elevenlabs_default_model: str
    elevenlabs_models: list[str]
    elevenlabs_requires_voice = False
    supports_transcription_language = False
    shared_provider_settings: tuple[str, ...] = ()

    @abstractmethod
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure the audio subentry for OpenAI."""

    @property
    def _is_new(self) -> bool:
        """Return if this is a new subentry."""
        return self.source == "user"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add an audio subentry."""
        self.options = self.openai_options.copy()
        return await self.async_step_provider()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an audio subentry."""
        self.options = self._get_reconfigure_subentry().data.copy()
        return await self.async_step_provider()

    async def async_step_provider(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose how to process audio."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        provider = self.options.get(CONF_PROVIDER, PROVIDER_OPENAI)
        has_elevenlabs_key = self._has_elevenlabs_key()
        if user_input is None and not has_elevenlabs_key and provider == PROVIDER_OPENAI:
            return await self.async_step_init()

        if user_input is not None:
            selection = user_input[CONF_PROVIDER]
            shared = {
                key: self.options[key]
                for key in (CONF_PROVIDER_ENTRY, *self.shared_provider_settings)
                if key in self.options
            }
            if selection == PROVIDER_ELEVENLABS:
                if provider != selection:
                    self.options = {CONF_PROVIDER: selection, **shared}
                return await self.async_step_elevenlabs()
            if selection != provider:
                self.options = {**self.openai_options, **shared}
            return await self.async_step_init()

        providers = [PROVIDER_OPENAI]
        if has_elevenlabs_key:
            providers.append(PROVIDER_ELEVENLABS)
        return self.async_show_form(
            step_id="provider",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_PROVIDER,
                        default=provider if provider in providers else PROVIDER_OPENAI,
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=providers,
                            translation_key=CONF_PROVIDER,
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            ),
        )

    def _has_elevenlabs_key(self) -> bool:
        entry = self._get_entry()
        try:
            provider = resolve_provider_entry(
                self.hass, entry, self.options, "model", require_loaded=False
            )
        except HomeAssistantError:
            return False
        return bool(provider.data.get(CONF_ELEVENLABS_API_KEY))

    async def async_step_elevenlabs(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure a model and, for synthesis, a voice."""
        entry = self._get_entry()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")
        if not self._has_elevenlabs_key():
            return self.async_abort(reason="elevenlabs_key_required")

        provider_schema: VolDictType = {}
        if self.elevenlabs_requires_voice:
            provider_schema[probatio.Required(CONF_ELEVENLABS_VOICE_ID)] = str
        return self._async_audio_model_form("elevenlabs", provider_schema, user_input)

    def _async_audio_model_form(
        self,
        step_id: str,
        provider_schema: VolDictType,
        user_input: dict[str, Any] | None,
    ) -> SubentryFlowResult:
        """Select a model preset or enter a model ID."""
        elevenlabs = step_id == "elevenlabs"
        multilingual_model = SCRIBE_V3_MODEL if elevenlabs else GPT_TRANSCRIBE_MODEL
        models = self.elevenlabs_models if elevenlabs else self.openai_models
        default_model = (
            self.elevenlabs_default_model if elevenlabs else self.openai_default_model
        )
        saved_model = self.options.get(CONF_CHAT_MODEL) or default_model
        saved_choice = saved_model if saved_model in models else OTHER_AUDIO_MODEL
        suggested = self.options | {CONF_CHAT_MODEL: saved_choice}
        if saved_choice == OTHER_AUDIO_MODEL:
            suggested[CONF_CUSTOM_AUDIO_MODEL] = saved_model

        errors: dict[str, str] = {}
        if user_input is not None:
            suggested.update(user_input)
            options = self.options | user_input
            custom_model = options.pop(CONF_CUSTOM_AUDIO_MODEL, "").strip()
            choice = user_input.get(CONF_CHAT_MODEL, saved_choice)
            if choice == OTHER_AUDIO_MODEL:
                suggested[CONF_CUSTOM_AUDIO_MODEL] = custom_model
                if not custom_model:
                    errors[CONF_CUSTOM_AUDIO_MODEL] = "model_required"
                options[CONF_CHAT_MODEL] = custom_model
            else:
                options[CONF_CHAT_MODEL] = choice

            if elevenlabs and self.elevenlabs_requires_voice:
                voice_id = options[CONF_ELEVENLABS_VOICE_ID].strip()
                options[CONF_ELEVENLABS_VOICE_ID] = voice_id
                if not voice_id:
                    errors[CONF_ELEVENLABS_VOICE_ID] = "voice_required"

            if self.supports_transcription_language:
                secondary_language = user_input.get(CONF_STT_SECONDARY_LANGUAGE)
                if options.get(CONF_STT_LANGUAGE_MODE) == STT_LANGUAGE_PREFERRED:
                    primary_language = options.get(CONF_STT_PREFERRED_LANGUAGE)
                    if not primary_language:
                        errors[CONF_STT_PREFERRED_LANGUAGE] = "language_required"
                    elif (
                        options[CONF_CHAT_MODEL] == multilingual_model
                        and secondary_language
                        and primary_language.partition("-")[0].lower()
                        == secondary_language.partition("-")[0].lower()
                    ):
                        errors[CONF_STT_SECONDARY_LANGUAGE] = "language_duplicate"
                else:
                    options.pop(CONF_STT_PREFERRED_LANGUAGE, None)

                if (
                    options.get(CONF_STT_LANGUAGE_MODE) != STT_LANGUAGE_PREFERRED
                    or options[CONF_CHAT_MODEL] != multilingual_model
                    or not secondary_language
                ):
                    options.pop(CONF_STT_SECONDARY_LANGUAGE, None)

                speaker_url = options.pop(CONF_SPEAKER_ID_URL, "").strip()
                speaker_token = user_input.get(CONF_SPEAKER_ID_TOKEN, "").strip()
                options.pop(CONF_SPEAKER_ID_TOKEN, None)
                if speaker_url:
                    try:
                        address = urlsplit(speaker_url)
                        valid_url = (
                            address.scheme in ("http", "https")
                            and address.hostname
                            and address.port != 0
                            and address.username is None
                            and not address.query
                            and not address.fragment
                            and not any(char.isspace() for char in speaker_url)
                        )
                    except ValueError:
                        valid_url = False
                    if not valid_url:
                        errors[CONF_SPEAKER_ID_URL] = "speaker_id_url_invalid"
                    options[CONF_SPEAKER_ID_URL] = speaker_url
                    if any(char.isspace() for char in speaker_token):
                        errors[CONF_SPEAKER_ID_TOKEN] = "speaker_id_token_invalid"
                    elif speaker_token:
                        options[CONF_SPEAKER_ID_TOKEN] = speaker_token
                    elif speaker_url == self.options.get(CONF_SPEAKER_ID_URL):
                        if saved_token := self.options.get(CONF_SPEAKER_ID_TOKEN):
                            options[CONF_SPEAKER_ID_TOKEN] = saved_token

            if (
                not elevenlabs
                and options[CONF_CHAT_MODEL] in REALTIME_TTS_MODELS
                and options.get(CONF_TTS_SPEED, RECOMMENDED_TTS_SPEED)
                > REALTIME_TTS_MAX_SPEED
            ):
                errors[CONF_TTS_SPEED] = "realtime_speed_out_of_range"

            if not errors:
                return self._save_options(options)

        step_schema: VolDictType = {}
        if self._is_new:
            default_name = self.elevenlabs_name if elevenlabs else self.openai_name
            step_schema[probatio.Required(CONF_NAME, default=default_name)] = str
        step_schema[probatio.Required(CONF_CHAT_MODEL, default=saved_choice)] = (
            SelectSelector(
                SelectSelectorConfig(
                    options=[*models, OTHER_AUDIO_MODEL],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key="audio_model",
                )
            )
        )
        custom_model_selected: FieldCondition = {
            "field": CONF_CHAT_MODEL,
            "value": OTHER_AUDIO_MODEL,
        }
        step_schema[
            data_entry_flow.Optional(
                CONF_CUSTOM_AUDIO_MODEL, visible=custom_model_selected
            )
        ] = str
        step_schema.update(provider_schema)
        if self.supports_transcription_language:
            step_schema[
                probatio.Required(CONF_STT_LANGUAGE_MODE, default=STT_LANGUAGE_PIPELINE)
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=[
                        STT_LANGUAGE_PIPELINE,
                        STT_LANGUAGE_AUTO,
                        STT_LANGUAGE_PREFERRED,
                    ],
                    mode=SelectSelectorMode.DROPDOWN,
                    translation_key=CONF_STT_LANGUAGE_MODE,
                )
            )
            preferred_language_selected: FieldCondition = {
                "field": CONF_STT_LANGUAGE_MODE,
                "value": STT_LANGUAGE_PREFERRED,
            }
            step_schema[
                data_entry_flow.Optional(
                    CONF_STT_PREFERRED_LANGUAGE,
                    visible=preferred_language_selected,
                )
            ] = LanguageSelector(LanguageSelectorConfig(native_name=True))
            step_schema[
                data_entry_flow.Optional(
                    CONF_STT_SECONDARY_LANGUAGE,
                    visible=[
                        preferred_language_selected,
                        {"field": CONF_CHAT_MODEL, "value": multilingual_model},
                    ],
                )
            ] = LanguageSelector(LanguageSelectorConfig(native_name=True))
            step_schema[probatio.Optional(CONF_SPEAKER_ID_URL, default="")] = str
            step_schema[probatio.Optional(CONF_SPEAKER_ID_TOKEN)] = TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            )
            suggested.pop(CONF_SPEAKER_ID_TOKEN, None)
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(step_schema), suggested
            ),
            errors=errors,
        )

    def _save_options(self, options: dict[str, Any]) -> SubentryFlowResult:
        """Create or update the configured audio subentry."""
        if self._is_new:
            return self.async_create_entry(title=options.pop(CONF_NAME), data=options)
        return self.async_update_and_abort(
            self._get_entry(), self._get_reconfigure_subentry(), data=options
        )


class OpenAISubentrySTTFlowHandler(AudioSubentryFlowHandler):
    """Configure a speech-to-text provider."""

    openai_options = RECOMMENDED_STT_OPTIONS
    openai_name = DEFAULT_STT_NAME
    openai_default_model = DEFAULT_STT_MODEL
    openai_models = [
        RECOMMENDED_STT_MODEL,
        DEFAULT_STT_MODEL,
        "gpt-4o-transcribe",
        "gpt-4o-transcribe-diarize",
        "gpt-4o-mini-transcribe-2025-12-15",
        "whisper-1",
    ]
    elevenlabs_name = "ElevenLabs Transcrição"
    elevenlabs_default_model = SCRIBE_V3_MODEL
    elevenlabs_models = [SCRIBE_V3_MODEL, DEFAULT_ELEVENLABS_STT_MODEL, "scribe_v2_medical"]
    supports_transcription_language = True
    shared_provider_settings = (CONF_SPEAKER_ID_URL, CONF_SPEAKER_ID_TOKEN)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure OpenAI speech recognition."""
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        provider_schema: VolDictType = {
            probatio.Optional(
                CONF_PROMPT,
                description={
                    "suggested_value": self.options.get(CONF_PROMPT, DEFAULT_STT_PROMPT)
                },
            ): TextSelector(
                TextSelectorConfig(multiline=True, type=TextSelectorType.TEXT)
            )
        }
        return self._async_audio_model_form("init", provider_schema, user_input)


class OpenAISubentryTTSFlowHandler(AudioSubentryFlowHandler):
    """Configure a text-to-speech provider."""

    openai_options = RECOMMENDED_TTS_OPTIONS
    openai_name = DEFAULT_TTS_NAME
    openai_default_model = DEFAULT_TTS_MODEL
    openai_models = [
        *REALTIME_TTS_MODELS,
        DEFAULT_TTS_MODEL,
        "gpt-4o-mini-tts-2025-12-15",
        "tts-1",
        "tts-1-hd",
    ]
    elevenlabs_name = "ElevenLabs Síntese de voz"
    elevenlabs_default_model = DEFAULT_ELEVENLABS_TTS_MODEL
    elevenlabs_models = [
        DEFAULT_ELEVENLABS_TTS_MODEL,
        "eleven_multilingual_v2",
        "eleven_v3",
        "eleven_v4",
        "eleven_flash_v2",
    ]
    elevenlabs_requires_voice = True
    shared_provider_settings = (CONF_PROMPT, CONF_VOICE_PROFILES)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure OpenAI speech synthesis."""
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        provider_schema: VolDictType = {
            probatio.Optional(CONF_PROMPT): TextSelector(
                TextSelectorConfig(multiline=True, type=TextSelectorType.TEXT)
            ),
            probatio.Optional(
                CONF_TTS_SPEED, default=RECOMMENDED_TTS_SPEED
            ): NumberSelector(NumberSelectorConfig(min=0.25, max=4.0, step=0.01)),
        }
        return self._async_audio_model_form("init", provider_schema, user_input)


class OpenAISubentryEvaluationFlowHandler(ConfigSubentryFlow):
    """Configure an OpenAI evaluation entity."""

    options: dict[str, Any]

    @property
    def _is_new(self) -> bool:
        """Return if this is a new subentry."""
        return self.source == "user"

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add an evaluation task entity."""
        self.options = {CONF_CHAT_MODEL: RECOMMENDED_DECISION_MODEL}
        return await self.async_step_init()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Reconfigure an evaluation task entity."""
        self.options = self._get_reconfigure_subentry().data.copy()
        return await self.async_step_init()

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Configure the decision model."""
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="entry_not_loaded")

        if user_input is not None:
            self.options.update(user_input)
            if self._is_new:
                return self.async_create_entry(
                    title=self.options.pop(CONF_NAME), data=self.options
                )
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                data=self.options,
            )

        schema: VolDictType = {}
        if self._is_new:
            schema[probatio.Required(CONF_NAME, default=DEFAULT_EVALUATION_NAME)] = str
        schema[probatio.Required(CONF_CHAT_MODEL)] = _model_selector(
            (RECOMMENDED_DECISION_MODEL,)
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(schema), self.options
            ),
        )
