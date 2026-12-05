"""Resolve and execute configured Conversation shortcuts in Home Assistant."""

import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components.conversation import DOMAIN as ASSISTANT
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
from homeassistant.components.input_select import ATTR_OPTIONS
from homeassistant.components.input_select import DOMAIN as INPUT_SELECT
from homeassistant.components.media_player.const import (
    ATTR_MEDIA_CONTENT_TYPE,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.components.media_player.const import DOMAIN as MEDIA_PLAYER
from homeassistant.components.sensor import DOMAIN as SENSOR
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_OPTION,
    ATTR_SUPPORTED_FEATURES,
    ATTR_UNIT_OF_MEASUREMENT,
    CONF_DEVICE_ID,
    CONF_ENTITY_ID,
    CONF_NAME,
    SERVICE_MEDIA_NEXT_TRACK,
    SERVICE_MEDIA_PAUSE,
    SERVICE_MEDIA_PLAY,
    SERVICE_MEDIA_PREVIOUS_TRACK,
    SERVICE_MEDIA_STOP,
    SERVICE_SELECT_OPTION,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, State, callback, valid_entity_id
from homeassistant.helpers import intent, llm
from homeassistant.util import dt as dt_util

from .const import (
    CONF_MUSIC_STOP_SHORTCUTS,
    CONF_ORIGIN_TEXT,
    CONF_SCENE_SHORTCUTS,
    CONF_SHORTCUT_LOCAL_TIME,
    CONF_SHORTCUT_OPTION,
    CONF_SHORTCUT_SENTENCES,
    CONF_SHORTCUT_SOURCE_AREAS,
    CONF_SHORTCUT_SOURCE_DEVICES,
    CONF_SHORTCUTS_ENABLED,
    CONF_TEMPERATURE_SHORTCUTS,
    LOGGER,
)
from .instructions import async_origin_area_id

_MAX_ROUTES = 254  # Reserve one classifier choice for the normal conversation.
_WORDS = re.compile(r"[^\W_]+")
_PORTUGUESE_TIME = frozenset(
    {
        "agora sao que horas",
        "me diz a hora",
        "me diz que horas sao",
        "me diga a hora",
        "me diga que horas sao",
        "pode me dizer que horas sao",
        "qual a hora",
        "qual a hora agora",
        "qual e a hora",
        "qual e a hora agora",
        "qual e o horario agora",
        "qual o horario agora",
        "que hora e",
        "que hora e agora",
        "que horas sao",
        "que horas sao agora",
        "que horas sao por favor",
    }
)
_ENGLISH_TIME = frozenset(
    {
        "can you tell me the time",
        "tell me the time",
        "what is the current time",
        "what is the time",
        "what is the time now",
        "what s the time",
        "what s the time now",
        "what time is it",
        "what time is it now",
        "what time is it please",
    }
)
_TIME_SENTENCES = _PORTUGUESE_TIME | _ENGLISH_TIME
# Keep these as fallbacks so an existing shortcut can still own the phrase.
_PORTUGUESE_TIME_ALIASES = frozenset(
    {
        "quero saber a hora",
        "quero saber a hora agora",
        "quero saber que horas sao",
        "quero saber que horas sao agora",
    }
)
_TEMPERATURE_UNITS = {
    UnitOfTemperature.CELSIUS: "Celsius",
    UnitOfTemperature.FAHRENHEIT: "Fahrenheit",
    UnitOfTemperature.KELVIN: "kelvin",
}

type ShortcutKind = Literal["temperature", "scene", "time", "music"]


@dataclass(frozen=True, slots=True)
class MusicAction:
    """An exact music command with a required player state and capability."""

    service: str
    feature: MediaPlayerEntityFeature
    label: str
    speech_pt: str
    speech_en: str
    phrases: tuple[str, ...]
    state: MediaPlayerState = MediaPlayerState.PLAYING


_MUSIC_ACTIONS = (
    MusicAction(
        SERVICE_MEDIA_STOP, MediaPlayerEntityFeature.STOP,
        "Parar música", "Parei a música.", "Stopped the music.",
        (
            "para", "para a musica", "para por favor", "parar", "parar a musica",
            "pare", "pare a musica", "pare por favor", "pode parar a musica",
            "stop", "stop please", "stop the music",
        ),
    ),
    MusicAction(
        SERVICE_MEDIA_NEXT_TRACK, MediaPlayerEntityFeature.NEXT_TRACK,
        "Próxima faixa", "Pulei para a próxima faixa.", "Skipped to the next track.",
        (
            "proxima", "proxima faixa", "proxima musica", "vai para a proxima musica",
            "passa para a proxima faixa", "passa para a proxima musica", "pula essa",
            "pula essa musica", "pula a musica", "pule a musica", "next track", "skip this song",
        ),
    ),
    MusicAction(
        SERVICE_MEDIA_PREVIOUS_TRACK, MediaPlayerEntityFeature.PREVIOUS_TRACK,
        "Faixa anterior", "Voltei para a faixa anterior.", "Went to the previous track.",
        (
            "anterior", "faixa anterior", "musica anterior", "volta uma",
            "volta para a faixa anterior", "volta para a musica anterior",
            "volte para a musica anterior", "previous track", "previous song",
        ),
    ),
    MusicAction(
        SERVICE_MEDIA_PAUSE, MediaPlayerEntityFeature.PAUSE,
        "Pausar música", "Pausei a música.", "Paused the music.",
        ("pausa", "pausa a musica", "pausar a musica", "pause a musica", "pause the music"),
    ),
    MusicAction(
        SERVICE_MEDIA_PLAY, MediaPlayerEntityFeature.PLAY,
        "Retomar música", "Retomei a música.", "Resumed the music.",
        (
            "retoma a musica", "retomar a musica", "retome a musica", "continua a musica",
            "continue a musica", "despausa a musica", "resume the music",
        ),
        state=MediaPlayerState.PAUSED,
    ),
)
_MUSIC_ACTION_BY_PHRASE = {
    phrase: action for action in _MUSIC_ACTIONS for phrase in action.phrases
}


@dataclass(frozen=True, slots=True)
class ConversationShortcut:
    """A preconfigured target and the requests it can handle."""

    kind: ShortcutKind
    name: str
    instructions: str
    entity_id: str = ""
    option: str | None = None
    sentences: tuple[str, ...] = ()
    source_areas: frozenset[str] = frozenset()
    source_devices: frozenset[str] = frozenset()
    music_action: MusicAction | None = None

    @property
    def has_origin_filter(self) -> bool:
        """Return whether the shortcut is restricted to specific origins."""
        return bool(self.source_areas or self.source_devices)


def _normalize_sentence(text: str) -> str:
    """Normalize accents, case and punctuation while still matching all words."""
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(_WORDS.findall(text))


def _required_text(row: Mapping[str, object], key: str) -> str:
    """Read a required string from a user-defined route."""
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing shortcut field: {key}")
    return value


def _source_ids(row: Mapping[str, object], key: str) -> frozenset[str]:
    """Read area or device IDs from a multiple selector."""
    values = row.get(key, ())
    if not isinstance(values, (list, tuple)) or any(
        not isinstance(value, str) or not value.strip() for value in values
    ):
        raise ValueError(f"Invalid shortcut origins: {key}")
    return frozenset(value.strip() for value in values)


def _music_targets(settings: Mapping[str, object]) -> dict[str, str]:
    """Read explicit media targets keyed by the device that heard the request."""
    rows = settings.get(CONF_MUSIC_STOP_SHORTCUTS, ())
    if not isinstance(rows, (list, tuple)):
        raise ValueError("Invalid music shortcuts")
    targets = {}
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Invalid music shortcut")
        device_id = _required_text(row, CONF_DEVICE_ID).strip()
        entity_id = _required_text(row, CONF_ENTITY_ID).strip()
        if device_id in targets:
            raise ValueError("Configure only one music player per source device")
        if not valid_entity_id(entity_id) or not entity_id.startswith(f"{MEDIA_PLAYER}."):
            raise ValueError("Choose a media player for the music shortcut")
        targets[device_id] = entity_id
    return targets


def _origins_overlap(left: ConversationShortcut, right: ConversationShortcut) -> bool:
    """Detect a shared explicit origin without assuming a device stays in an area."""
    return (
        not left.has_origin_filter
        or not right.has_origin_filter
        or bool(left.source_areas & right.source_areas)
        or bool(left.source_devices & right.source_devices)
    )


def conversation_shortcuts(
    settings: Mapping[str, object],
) -> tuple[ConversationShortcut, ...]:
    """Validate configured routes and their exact sentences."""
    _music_targets(settings)
    routes: list[ConversationShortcut] = []
    time_sentences = (
        _TIME_SENTENCES if settings.get(CONF_SHORTCUT_LOCAL_TIME, True) else ()
    )
    seen: dict[str, list[ConversationShortcut]] = {}
    route_types: tuple[tuple[ShortcutKind, str, str], ...] = (
        ("temperature", CONF_TEMPERATURE_SHORTCUTS, SENSOR),
        ("scene", CONF_SCENE_SHORTCUTS, INPUT_SELECT),
    )
    for kind, key, domain in route_types:
        rows = settings.get(key, ())
        if not isinstance(rows, (list, tuple)):
            raise ValueError(f"Invalid shortcut list: {key}")
        if len(routes) + len(rows) > _MAX_ROUTES:
            raise ValueError(f"Configure at most {_MAX_ROUTES} shortcuts")
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError(f"Invalid shortcut row: {key}")
            name = _required_text(row, CONF_NAME).strip()
            instructions = _required_text(row, CONF_ORIGIN_TEXT).strip()
            entity_id = _required_text(row, CONF_ENTITY_ID).strip()
            if not valid_entity_id(entity_id) or not entity_id.startswith(f"{domain}."):
                raise ValueError(f"Shortcut target must be a {domain} entity")
            option = (
                _required_text(row, CONF_SHORTCUT_OPTION) if kind == "scene" else None
            )
            text = row.get(CONF_SHORTCUT_SENTENCES, "")
            if not isinstance(text, str):
                raise ValueError("Shortcut sentences must be text")
            sentences = tuple(
                line.strip() for line in text.splitlines() if line.strip()
            )
            route = ConversationShortcut(
                kind,
                name,
                instructions,
                entity_id,
                option,
                sentences,
                source_areas=_source_ids(row, CONF_SHORTCUT_SOURCE_AREAS),
                source_devices=_source_ids(row, CONF_SHORTCUT_SOURCE_DEVICES),
            )
            for sentence in sentences:
                normalized = _normalize_sentence(sentence)
                if (
                    not normalized
                    or normalized in time_sentences
                    or any(
                        _origins_overlap(route, previous)
                        for previous in seen.get(normalized, ())
                    )
                ):
                    raise ValueError(
                        "Shortcut sentences must contain words and be distinct at each origin"
                    )
                seen.setdefault(normalized, []).append(route)
            routes.append(route)
    return tuple(routes)


@callback
def async_shortcuts_for_origin(
    hass: HomeAssistant, routes: Sequence[ConversationShortcut], device_id: str | None
) -> tuple[ConversationShortcut, ...]:
    """Keep eligible routes before exact matching or sending choices to Decisions."""
    area_id = (
        async_origin_area_id(hass, device_id)
        if device_id and any(route.source_areas for route in routes)
        else None
    )
    return tuple(
        route
        for route in routes
        if not route.has_origin_filter
        or device_id in route.source_devices
        or area_id in route.source_areas
    )


@callback
def async_eligible_shortcuts(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    device_id: str | None,
    llm_apis: str | Sequence[str] | None,
) -> tuple[ConversationShortcut, ...]:
    """Return the same eligible routes for execution and configuration preview."""
    if not settings.get(CONF_SHORTCUTS_ENABLED, False):
        return ()
    routes = async_shortcuts_for_origin(hass, conversation_shortcuts(settings), device_id)
    selected_apis = [llm_apis] if isinstance(llm_apis, str) else llm_apis or []
    if llm.LLM_API_ASSIST not in selected_apis:
        return tuple(route for route in routes if route.kind != "scene")
    return routes


def exact_shortcuts(
    routes: Sequence[ConversationShortcut], text: str
) -> tuple[ConversationShortcut, ...]:
    """Find whole-utterance matches without reading target states or running actions."""
    normalized = _normalize_sentence(text)
    if not normalized:
        return ()
    return tuple(
        route
        for route in routes
        if any(_normalize_sentence(sentence) == normalized for sentence in route.sentences)
    )


def matches_local_time(settings: Mapping[str, object], text: str) -> bool:
    """Return whether the built-in clock shortcut matches without reading the clock."""
    return bool(
        settings.get(CONF_SHORTCUTS_ENABLED, False)
        and settings.get(CONF_SHORTCUT_LOCAL_TIME, True)
        and _normalize_sentence(text) in (_TIME_SENTENCES | _PORTUGUESE_TIME_ALIASES)
    )


async def _async_music_player(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    device_id: str | None,
    user_id: str | None,
    llm_apis: str | Sequence[str] | None,
) -> State | None:
    """Get the exposed and authorized player associated with this origin."""
    selected_apis = [llm_apis] if isinstance(llm_apis, str) else llm_apis or []
    if (
        not device_id
        or not settings.get(CONF_SHORTCUTS_ENABLED, False)
        or llm.LLM_API_ASSIST not in selected_apis
    ):
        return None
    entity_id = _music_targets(settings).get(device_id)
    if not entity_id:
        return None
    if user_id is not None:
        user = await hass.auth.async_get_user(user_id)
        if (
            user is None
            or not user.is_active
            or not user.permissions.check_entity(entity_id, POLICY_CONTROL)
        ):
            return None
    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    state = hass.states.get(entity_id)
    if (
        state is None
        or state.attributes.get(ATTR_MEDIA_CONTENT_TYPE) not in (MediaType.MUSIC, MediaType.TRACK)
        or exposed is None
        or not exposed.async_get_should_expose(ASSISTANT, entity_id)
    ):
        return None
    return state


def supports_music_shortcuts(state: State) -> bool:
    """Check durable player capabilities without depending on active playback."""
    features = state.attributes.get(ATTR_SUPPORTED_FEATURES)
    return isinstance(features, int) and any(
        features & action.feature for action in _MUSIC_ACTIONS
    )


def _music_action_available(hass: HomeAssistant, state: State, action: MusicAction) -> bool:
    features = state.attributes.get(ATTR_SUPPORTED_FEATURES)
    return (
        state.state == action.state
        and state.attributes.get(ATTR_MEDIA_CONTENT_TYPE) in (MediaType.MUSIC, MediaType.TRACK)
        and isinstance(features, int)
        and bool(features & action.feature)
        and hass.services.has_service(MEDIA_PLAYER, action.service)
    )


async def async_music_shortcut(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    text: str,
    device_id: str | None,
    user_id: str | None,
    llm_apis: str | Sequence[str] | None,
) -> tuple[MusicAction, State] | None:
    """Resolve an exact command against the configured player's current state."""
    action = _MUSIC_ACTION_BY_PHRASE.get(_normalize_sentence(text))
    if action is not None and (
        player := await _async_music_player(hass, settings, device_id, user_id, llm_apis)
    ) is not None and _music_action_available(hass, player, action):
        return action, player
    return None


async def async_classifiable_shortcuts(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    routes: tuple[ConversationShortcut, ...],
    device_id: str | None,
    user_id: str | None,
    llm_apis: str | Sequence[str] | None,
) -> tuple[ConversationShortcut, ...]:
    """Add the clock and currently available music commands to configured routes."""
    if not settings.get(CONF_SHORTCUTS_ENABLED, False):
        return ()
    builtins = []
    if settings.get(CONF_SHORTCUT_LOCAL_TIME, True):
        builtins.append(ConversationShortcut(
            "time", "Hora local",
            "Tell the user the current local clock time. Excludes dates, timers and time elsewhere.",
        ))
    if (player := await _async_music_player(hass, settings, device_id, user_id, llm_apis)) is not None:
        builtins.extend(
            ConversationShortcut(
                "music", action.label,
                f"{action.label}. Control the music player linked to the request's origin. "
                f"Example requests: {', '.join(action.phrases)}.",
                player.entity_id,
                music_action=action,
            )
            for action in _MUSIC_ACTIONS
            if _music_action_available(hass, player, action)
        )
    return (*builtins, *routes)


def _response_language(hass: HomeAssistant, user_input: ConversationInput) -> str:
    """Use the input language or the configured language if unspecified."""
    return hass.config.language if user_input.language == "*" else user_input.language


def _is_portuguese(language: str) -> bool:
    """Recognize Portuguese locale variants."""
    return language.casefold().replace("_", "-").split("-", 1)[0] == "pt"


def _time_reply(portuguese: bool) -> str:
    """Return the current Home Assistant local time as a spoken sentence."""
    now = dt_util.now()
    if not portuguese:
        meridiem = "AM" if now.hour < 12 else "PM"
        return f"It is {now.hour % 12 or 12}:{now.minute:02d} {meridiem}."
    if now.minute == 0 and now.hour in (0, 12):
        return "Agora é meia-noite." if now.hour == 0 else "Agora é meio-dia."
    hours = "é 1 hora" if now.hour == 1 else f"são {now.hour} horas"
    minutes = ""
    if now.minute:
        minutes = f" e {now.minute} minuto{'s' if now.minute != 1 else ''}"
    return f"Agora {hours}{minutes}."


def _clock_response(language: str) -> intent.IntentResponse:
    response = intent.IntentResponse(language)
    response.response_type = intent.IntentResponseType.QUERY_ANSWER
    response.async_set_speech(_time_reply(_is_portuguese(language)))
    return response


def _temperature_reply(state: State, portuguese: bool) -> str | None:
    """Render a temperature sensor's numeric state with its own unit."""
    if state.attributes.get(ATTR_DEVICE_CLASS) != SensorDeviceClass.TEMPERATURE:
        return None
    unit_value = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if not isinstance(unit_value, str):
        return None
    unit = _TEMPERATURE_UNITS.get(unit_value)
    if unit is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None

    amount = format(value or 0, "g")
    plural = abs(value) != 1
    if portuguese:
        degree = "graus" if plural else "grau"
        unit_name = "kelvins" if plural else "kelvin"
        if unit != "kelvin":
            unit_name = f"{degree} {unit}"
        return f"A temperatura é de {amount.replace('.', ',')} {unit_name}."
    unit_name = "kelvins" if plural else "kelvin"
    if unit != "kelvin":
        degree = "degrees" if plural else "degree"
        unit_name = f"{degree} {unit}"
    return f"The temperature is {amount} {unit_name}."


async def async_execute_shortcut(
    hass: HomeAssistant,
    user_input: ConversationInput,
    shortcut: ConversationShortcut,
) -> intent.IntentResponse | None:
    """Use an exposed and authorized shortcut target, or allow normal routing."""
    language = _response_language(hass, user_input)
    if shortcut.kind == "time":
        return _clock_response(language)
    entity_id = shortcut.entity_id
    temperature = shortcut.kind == "temperature"
    if (user_id := user_input.context.user_id) is not None:
        permission = POLICY_READ if temperature else POLICY_CONTROL
        user = await hass.auth.async_get_user(user_id)
        if (
            user is None
            or not user.is_active
            or not user.permissions.check_entity(entity_id, permission)
        ):
            return None

    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    state = hass.states.get(entity_id)
    expected_domain = {"temperature": SENSOR, "scene": INPUT_SELECT, "music": MEDIA_PLAYER}[
        shortcut.kind
    ]
    if (
        state is None
        or state.domain != expected_domain
        or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE)
        or exposed is None
        or not exposed.async_get_should_expose(ASSISTANT, entity_id)
    ):
        return None

    if shortcut.music_action is not None:
        if not _music_action_available(hass, state, shortcut.music_action):
            return None
        return await _async_execute_music_action(hass, user_input, shortcut.music_action, state)
    portuguese = _is_portuguese(language)
    response = intent.IntentResponse(language)
    if temperature:
        if (reply := _temperature_reply(state, portuguese)) is None:
            return None
        response.response_type = intent.IntentResponseType.QUERY_ANSWER
        response.async_set_speech(reply)
        response.async_set_states([state])
        return response

    option = shortcut.option
    available = state.attributes.get(ATTR_OPTIONS)
    if (
        shortcut.kind != "scene"
        or option is None
        or not isinstance(available, (list, tuple))
        or option not in available
        or not hass.services.has_service(INPUT_SELECT, SERVICE_SELECT_OPTION)
    ):
        return None

    try:
        await hass.services.async_call(
            INPUT_SELECT,
            SERVICE_SELECT_OPTION,
            {ATTR_ENTITY_ID: entity_id, ATTR_OPTION: option},
            blocking=True,
            context=user_input.context,
        )
    except Exception as err:
        LOGGER.warning(
            "Conversation shortcut selection failed (%s)", type(err).__name__
        )
    else:
        updated = hass.states.get(entity_id)
        if updated is not None and updated.state == option:
            response.async_set_speech(
                f"Selecionei {option}." if portuguese else f"Selected {option}."
            )
            response.async_set_states([updated])
            return response

    # Dispatch may already have changed the state, so never retry via the LLM.
    response.async_set_error(
        intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
        "Não consegui confirmar a seleção."
        if portuguese
        else "I couldn't confirm the selection.",
    )
    return response


async def _async_execute_music_action(
    hass: HomeAssistant, user_input: ConversationInput, action: MusicAction, player: State
) -> intent.IntentResponse:
    language = _response_language(hass, user_input)
    portuguese = _is_portuguese(language)
    response = intent.IntentResponse(language)
    try:
        await hass.services.async_call(
            MEDIA_PLAYER,
            action.service,
            {ATTR_ENTITY_ID: player.entity_id},
            blocking=True,
            context=user_input.context,
        )
    except Exception as err:
        LOGGER.warning(
            "Conversation music action %s failed (%s)", action.service, type(err).__name__
        )
        response.async_set_error(
            intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
            "Não consegui controlar a reprodução."
            if portuguese
            else "I couldn't control playback.",
        )
    else:
        response.async_set_speech(action.speech_pt if portuguese else action.speech_en)
    return response


async def async_local_shortcut(
    hass: HomeAssistant,
    user_input: ConversationInput,
    settings: Mapping[str, object],
    routes: Sequence[ConversationShortcut],
    llm_apis: str | Sequence[str] | None,
    *,
    on_match: Callable[[str], None] | None = None,
) -> tuple[bool, intent.IntentResponse | None]:
    """Report a local match separately from the result of executing it."""
    if not settings.get(CONF_SHORTCUTS_ENABLED, False):
        return False, None
    text = _normalize_sentence(user_input.text)
    if not text:
        return False, None
    matches = exact_shortcuts(routes, user_input.text)
    local_time = not matches and matches_local_time(settings, text)
    match_count = len(matches) + bool(local_time)
    if not match_count and (
        music_shortcut := await async_music_shortcut(
            hass,
            settings,
            text,
            user_input.device_id,
            user_input.context.user_id,
            llm_apis,
        )
    ) is not None:
        action, player = music_shortcut
        if on_match:
            on_match(action.label)
        return True, await _async_execute_music_action(hass, user_input, action, player)
    if match_count != 1:
        return bool(match_count), None
    if matches:
        if on_match:
            on_match(matches[0].name)
        return True, await async_execute_shortcut(hass, user_input, matches[0])

    if on_match:
        on_match("Hora local")
    portuguese = text in (_PORTUGUESE_TIME | _PORTUGUESE_TIME_ALIASES)
    return True, _clock_response("pt-BR" if portuguese else "en")
