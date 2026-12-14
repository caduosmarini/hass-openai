"""Constants for the OpenAI Conversation integration.

Adapted for the Hass OpenAI custom integration.
"""

import logging

from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT
from homeassistant.helpers import llm

DOMAIN = "hass_openai"
PANEL_PATH = "hass-openai"
LOGGER: logging.Logger = logging.getLogger(__package__)

DEFAULT_ENTRY_TITLE = "OpenAI Personalizado"
DEFAULT_CONVERSATION_NAME = f"{DEFAULT_ENTRY_TITLE} Conversa"
DEFAULT_EVALUATION_NAME = f"{DEFAULT_ENTRY_TITLE} Avaliação"
DEFAULT_AI_TASK_NAME = f"{DEFAULT_ENTRY_TITLE} Tarefa de IA"
DEFAULT_STT_NAME = f"{DEFAULT_ENTRY_TITLE} Transcrição"
DEFAULT_TTS_NAME = f"{DEFAULT_ENTRY_TITLE} Síntese de voz"
DEFAULT_NAME = DEFAULT_CONVERSATION_NAME
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_ELEVENLABS_STT_MODEL = "scribe_v2"
DEFAULT_ELEVENLABS_TTS_MODEL = "eleven_flash_v2_5"
CONF_VOICE_PROFILES = "voice_profiles"

REALTIME_RELAY_PATH = "/api/hass_openai/realtime"
REALTIME_RELAY_SUBENTRY_TYPE = "realtime_relay"
REALTIME_RELAY_INHERIT = "inherit"
REALTIME_RELAY_MODELS = (
    "gpt-realtime-2.1-mini",
    "gpt-realtime-2.1",
    "gpt-realtime-2",
    "gpt-realtime-1.5",
)
REALTIME_RELAY_VOICES = (
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "sage",
    "shimmer",
    "verse",
    "marin",
    "cedar",
)
REALTIME_RELAY_REASONING_LEVELS = ("minimal", "low", "medium", "high", "xhigh")
REALTIME_RELAY_NOISE_MODES = ("off", "near_field", "far_field")
REALTIME_RELAY_TRANSCRIPTION_MODELS = (
    "gpt-transcribe",
    "gpt-realtime-whisper",
    "gpt-live-transcribe",
    "gpt-4o-transcribe",
    "gpt-4o-mini-transcribe",
)
DEFAULT_REALTIME_RELAY_VERBOSITY = "instructions"
REALTIME_RELAY_VERBOSITY_INSTRUCTIONS = {
    DEFAULT_REALTIME_RELAY_VERBOSITY: "",
    "low": (
        "By default, say only the requested information in one short sentence. "
        "Confirm successful device actions in at most five words. "
        "Give more detail when explicitly asked."
    ),
    "medium": (
        "By default, answer directly in one or two short sentences. "
        "Include enough context to make the answer clear."
    ),
    "high": (
        "By default, give a fuller spoken answer when the question warrants it. "
        "Include relevant context or steps, even if that takes more than two sentences. "
        "Keep routine device confirmations brief."
    ),
}
CONF_RELAY_TOKEN = "relay_token"
CONF_RELAY_TOKEN_HASH = "relay_token_hash"
CONF_PRELOAD_ASSIST_ENTITIES = "preload_assist_entities"
CONF_RELAY_SESSION_OPTIONS = "session_options"
CONF_RELAY_VOICE = "voice"
CONF_RELAY_SPEED = "speed"
CONF_RELAY_NOISE_REDUCTION = "noise_reduction"
CONF_RELAY_TRANSCRIPTION_MODEL = "transcription_model"
CONF_RELAY_TRANSCRIPTION_LANGUAGE = "transcription_language"
CONF_RELAY_TRANSCRIPTION_KEYWORDS = "transcription_keywords"

PROVIDER_OPENAI = "openai"
PROVIDER_ELEVENLABS = "elevenlabs"

CONF_BASE_URL = "base_url"
CONF_API_PROTOCOL = "api_protocol"
CONF_PROVIDER_ENTRY = "provider_entry"
CONF_DECISIONS_PROVIDER_ENTRY = "decisions_provider_entry"
CONF_DECISIONS_MODEL = "decisions_model"
API_PROTOCOL_AUTO = "auto"
API_PROTOCOL_RESPONSES = "responses"
API_PROTOCOL_CHAT = "chat_completions"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_DEFAULT_MODEL = "deepseek-flash"
CONF_AREA_INSTRUCTIONS = "area_instructions"
CONF_CHAT_MODEL = "chat_model"
CONF_DEVICE_INSTRUCTIONS = "device_instructions"
CONF_IMAGE_MODEL = "image_model"
CONF_CODE_INTERPRETER = "code_interpreter"
CONF_ELEVENLABS_API_KEY = "elevenlabs_api_key"
CONF_ELEVENLABS_VOICE_ID = "elevenlabs_voice_id"
CONF_MAX_TOKENS = "max_tokens"
CONF_ORIGIN_RULES = "rules"
CONF_ORIGIN_CONTROL_POLICY = "origin_control_policy"
CONF_ORIGIN_TARGET = "target"
CONF_ORIGIN_TEXT = "instructions"
CONF_CONVERSATION_DECISIONS = "conversation_decisions"
CONF_CONVERSATION_ROUTES = "conversation_routes"
CONF_CONVERSATION_SHORTCUTS = "conversation_shortcuts"
CONF_EXPANDED_DECISIONS = "expanded_decisions"
CONF_EXPANDED_DECISIONS_ROUND_TIES_UP = "round_ties_up"
CONF_DECISIONS_ENABLED = "enabled"
CONF_DECISIONS_MIN_CONFIDENCE = "decisions_min_confidence"
CONF_DECISIONS_TRIAGE_CONFIDENCE = "decisions_triage_confidence"
DEFAULT_DECISIONS_MIN_CONFIDENCE = 90
DEFAULT_DECISIONS_TRIAGE_CONFIDENCE = 55
DEFAULT_VOLUME_STEP = 10
CONF_DECISION_QUESTIONS = "questions"
CONF_DECISION_CHOICES = "choices"
CONF_SHORTCUTS_ENABLED = "enabled"
CONF_SHORTCUT_LOCAL_TIME = "local_time"
CONF_MUSIC_STOP_SHORTCUTS = "music_stop_shortcuts"  # Keep existing player bindings.
CONF_TEMPERATURE_SHORTCUTS = "temperature_shortcuts"
CONF_SCENE_SHORTCUTS = "scene_shortcuts"
CONF_SHORTCUT_SENTENCES = "sentences"
CONF_SHORTCUT_OPTION = "option"
CONF_SHORTCUT_SOURCE_AREAS = "source_areas"
CONF_SHORTCUT_SOURCE_DEVICES = "source_devices"
CONF_PRO_MODE = "pro_mode"
CONF_PROVIDER = "provider"
CONF_REASONING_EFFORT = "reasoning_effort"
CONF_REASONING_SUMMARY = "reasoning_summary"
CONF_RECOMMENDED = "recommended"
CONF_STORE_RESPONSES = "store_responses"
CONF_SERVICE_TIER = "service_tier"
CONF_STT_LANGUAGE_MODE = "stt_language_mode"
CONF_SPEAKER_ID_URL = "speaker_id_url"
CONF_SPEAKER_ID_TOKEN = "speaker_id_token"
CONF_STT_PREFERRED_LANGUAGE = "stt_preferred_language"
CONF_STT_SECONDARY_LANGUAGE = "stt_secondary_language"
CONF_TEMPERATURE = "temperature"
CONF_TOP_P = "top_p"
CONF_TTS_SPEED = "tts_speed"
CONF_VERBOSITY = "verbosity"
CONF_WEB_SEARCH = "web_search"
CONF_WEB_SEARCH_USER_LOCATION = "user_location"
CONF_WEB_SEARCH_CONTEXT_SIZE = "search_context_size"
CONF_WEB_SEARCH_CITY = "city"
CONF_WEB_SEARCH_REGION = "region"
CONF_WEB_SEARCH_COUNTRY = "country"
CONF_WEB_SEARCH_TIMEZONE = "timezone"
CONF_WEB_SEARCH_INLINE_CITATIONS = "inline_citations"
RECOMMENDED_CODE_INTERPRETER = False
RECOMMENDED_DECISION_MODEL = "gpt-6-luna"
RECOMMENDED_CHAT_MODEL = "gpt-4o-mini"
RECOMMENDED_IMAGE_MODEL = "gpt-image-2.5-flare"
RECOMMENDED_MAX_TOKENS = 3000
RECOMMENDED_PRO_MODE = False
RECOMMENDED_REASONING_EFFORT = "low"
RECOMMENDED_STORE_RESPONSES = False
RECOMMENDED_REASONING_SUMMARY = "auto"
RECOMMENDED_SERVICE_TIER = "auto"
DEFAULT_STT_MODEL = "gpt-4o-mini-transcribe"
GPT_TRANSCRIBE_MODEL = "gpt-transcribe"
SCRIBE_V3_MODEL = "scribe_v3"
RECOMMENDED_STT_MODEL = GPT_TRANSCRIBE_MODEL
RECOMMENDED_TEMPERATURE = 1.0
RECOMMENDED_TOP_P = 1.0
DEFAULT_TTS_MODEL = "gpt-4o-mini-tts"
RECOMMENDED_TTS_MODEL = "gpt-realtime-2.1-mini"
REALTIME_TTS_MODELS = (RECOMMENDED_TTS_MODEL, "gpt-realtime-2.1")
REALTIME_TTS_MAX_SPEED = 1.5
RECOMMENDED_TTS_SPEED = 1.0
RECOMMENDED_VERBOSITY = "medium"
RECOMMENDED_WEB_SEARCH = False
RECOMMENDED_WEB_SEARCH_CONTEXT_SIZE = "medium"
RECOMMENDED_WEB_SEARCH_USER_LOCATION = False
RECOMMENDED_WEB_SEARCH_INLINE_CITATIONS = False
DEFAULT_STT_PROMPT = (
    "The following conversation is a smart home user talking to Home Assistant."
)

UNSUPPORTED_MODELS: list[str] = [
    "o1-mini",
    "o1-mini-2024-09-12",
    "o1-preview",
    "o1-preview-2024-09-12",
    "gpt-4o-realtime-preview",
    "gpt-4o-realtime-preview-2024-12-17",
    "gpt-4o-realtime-preview-2024-10-01",
    "gpt-4o-mini-realtime-preview",
    "gpt-4o-mini-realtime-preview-2024-12-17",
]

UNSUPPORTED_WEB_SEARCH_MODELS: list[str] = [
    "gpt-3.5",
    "gpt-4-turbo",
    "gpt-4.1-nano",
    "o1",
    "o3-mini",
]

UNSUPPORTED_IMAGE_MODELS: list[str] = [
    "gpt-5-mini",
    "o3-mini",
    "o4",
    "o1",
    "gpt-3.5",
    "gpt-4-turbo",
]

UNSUPPORTED_CODE_INTERPRETER_MODELS: list[str] = [
    "gpt-5-pro",
    "gpt-5.2-pro",
    "gpt-5-codex",
    "gpt-5.1-codex",
    "gpt-5.2-codex",
]

UNSUPPORTED_EXTENDED_CACHE_RETENTION_MODELS: list[str] = [
    "o1",
    "o3",
    "o4",
    "gpt-3.5",
    "gpt-4-turbo",
    "gpt-4o",
    "gpt-4.1-mini",
    "gpt-4.1-nano",
    "gpt-5-mini",
    "gpt-5-nano",
]

RECOMMENDED_CONVERSATION_OPTIONS = {
    CONF_RECOMMENDED: True,
    CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
    CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT,
}
RECOMMENDED_AI_TASK_OPTIONS = {
    CONF_RECOMMENDED: True,
}
RECOMMENDED_EVALUATION_OPTIONS = {
    CONF_CHAT_MODEL: RECOMMENDED_DECISION_MODEL,
}
RECOMMENDED_STT_OPTIONS = {CONF_CHAT_MODEL: RECOMMENDED_STT_MODEL}
RECOMMENDED_TTS_OPTIONS = {
    CONF_PROMPT: "",
    CONF_CHAT_MODEL: RECOMMENDED_TTS_MODEL,
}

STT_LANGUAGE_PIPELINE = "pipeline"
STT_LANGUAGE_AUTO = "auto"
STT_LANGUAGE_PREFERRED = "preferred"

SUPPORTED_ULTRAFAST_MODELS = frozenset(
    {
        "gpt-5.6-sol",
        "gpt-6-astra",
        "gpt-6.1-sol",
        "gpt-6.2-astra",
        "gpt-6.2-sol",
    }
)

UNSUPPORTED_FLEX_SERVICE_TIERS_MODELS: list[str] = [
    "gpt-5.3",
    "gpt-5.2-chat",
    "gpt-5.1-chat",
    "gpt-5-chat",
    "gpt-5.2-codex",
    "gpt-5.1-codex",
    "gpt-5-codex",
    "gpt-5.2-pro",
    "gpt-5-pro",
    "gpt-4",
    "o1",
    "o3-pro",
    "o3-deep-research",
    "o4-mini-deep-research",
    "o3-mini",
    "codex-mini",
]
UNSUPPORTED_PRIORITY_SERVICE_TIERS_MODELS: list[str] = [
    "gpt-5-nano",
    "gpt-5.3-chat",
    "gpt-5.2-chat",
    "gpt-5.1-chat",
    "gpt-5.1-codex-mini",
    "gpt-5-chat",
    "gpt-5.2-pro",
    "gpt-5-pro",
    "o1",
    "o3-pro",
    "o3-deep-research",
    "o4-mini-deep-research",
    "o3-mini",
    "codex-mini",
]
