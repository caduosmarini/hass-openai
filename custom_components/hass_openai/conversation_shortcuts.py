"""Resolve and execute configured Conversation shortcuts in Home Assistant."""

import math
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal, NotRequired, TypedDict

from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components.conversation import DOMAIN as ASSISTANT
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
from homeassistant.components.input_select import ATTR_OPTIONS
from homeassistant.components.input_select import DOMAIN as INPUT_SELECT
from homeassistant.components.media_player.const import (
    ATTR_MEDIA_CONTENT_TYPE,
    ATTR_MEDIA_VOLUME_LEVEL,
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
    SERVICE_VOLUME_SET,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, State, callback, valid_entity_id
from homeassistant.helpers import intent, llm
from homeassistant.util import dt as dt_util

from .action_failure import ActionFailure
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
from .control_policy import OriginControlPolicy, control_denied_response

_MAX_ROUTES = 254  # Reserve one classifier choice for the normal conversation.
_WORDS = re.compile(r"[^\W_]+")
_VOLUME_PERCENT = re.compile(r"(?<![\w.,+−-])([0-9]{1,3})\s*(?:%|por cento\b|percent\b)(?![\w%])")
_EXACT_VOLUME = re.compile(
    r"(?:(?:coloca(?:r)?|coloque|poe|bota(?:r)?|bote|deixa(?:r)?|deixe|ajusta(?:r)?|"
    r"ajuste|define|defina|muda(?:r)?|mude|s[eé]ta(?:r)?|sete) (?:o )?|set (?:the )?)?"
    r"volume (?:(?:em|para|pra|no|to|at) )?([0-9]{1,3})(?:\s*(?:%|por cento|percent))?"
    r"(?:,? (?:por favor|please))?"
)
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


class ShortcutPhrases(TypedDict):
    """Exact phrases and optional playback status for one shortcut."""

    name: str
    sentences: Sequence[str]
    entity_id: NotRequired[str]
    available_now: NotRequired[bool]
    example: NotRequired[str]


@dataclass(frozen=True, slots=True)
class MusicAction:
    """A playback or volume command for the player linked to the origin."""

    service: str
    feature: MediaPlayerEntityFeature
    label: str
    speech_pt: str
    speech_en: str
    phrases: tuple[str, ...]
    state: MediaPlayerState = MediaPlayerState.PLAYING
    volume_step: int | None = None
    volume_percent: int | None = None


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
    MusicAction(
        SERVICE_VOLUME_SET, MediaPlayerEntityFeature.VOLUME_SET,
        "Aumentar volume", "", "",
        ("aumenta o volume", "aumentar volume", "aumente o volume", "sobe o volume",
         "sobe o som", "mais alto", "volume mais alto", "volume up", "turn up the volume"),
        volume_step=5,
    ),
    MusicAction(
        SERVICE_VOLUME_SET, MediaPlayerEntityFeature.VOLUME_SET,
        "Baixar volume", "", "",
        ("baixa o volume", "baixar volume", "baixe o volume", "abaixa o volume",
         "diminui o volume", "diminua o volume", "baixa o som", "mais baixo",
         "volume mais baixo", "volume down", "turn down the volume"),
        volume_step=-5,
    ),
)
_SET_VOLUME = MusicAction(
    SERVICE_VOLUME_SET, MediaPlayerEntityFeature.VOLUME_SET,
    "Definir volume", "", "", (),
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


def normalize_shortcut_sentence(text: str) -> str:
    """Normalize accents, case and punctuation while still matching all words."""
    return " ".join(_WORDS.findall(_strip_accents(text)))


def _strip_accents(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


def _volume_action(text: str, *, exact: bool) -> MusicAction | None:
    """Use the amount supplied in the utterance, never an inferred bucket."""
    text = " ".join(_strip_accents(text).split()).rstrip(".!?")
    if exact:
        matches = [match[1]] if (match := _EXACT_VOLUME.fullmatch(text)) else []
    else:
        matches = _VOLUME_PERCENT.findall(text)
    if len(matches) == 1 and (percent := int(matches[0])) <= 100:
        return replace(_SET_VOLUME, label=f"Definir volume em {percent}%", volume_percent=percent)
    return None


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
                normalized = normalize_shortcut_sentence(sentence)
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
    normalized = normalize_shortcut_sentence(text)
    if not normalized:
        return ()
    return tuple(
        route
        for route in routes
        if any(normalize_shortcut_sentence(sentence) == normalized for sentence in route.sentences)
    )


def matches_local_time(settings: Mapping[str, object], text: str) -> bool:
    """Return whether the built-in clock shortcut matches without reading the clock."""
    return bool(
        settings.get(CONF_SHORTCUTS_ENABLED, False)
        and settings.get(CONF_SHORTCUT_LOCAL_TIME, True)
        and normalize_shortcut_sentence(text) in (_TIME_SENTENCES | _PORTUGUESE_TIME_ALIASES)
    )


async def _async_music_player(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    device_id: str | None,
    user_id: str | None,
    llm_apis: str | Sequence[str] | None,
    *,
    include_unavailable: bool = False,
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
        or (not include_unavailable and state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE))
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
    if (
        not isinstance(features, int)
        or not features & action.feature
        or not hass.services.has_service(MEDIA_PLAYER, action.service)
    ):
        return False
    if action.service == SERVICE_VOLUME_SET:
        return state.state not in (MediaPlayerState.OFF, STATE_UNKNOWN, STATE_UNAVAILABLE) and (
            _target_volume(state, action) is not None
        )
    return state.state == action.state and state.attributes.get(ATTR_MEDIA_CONTENT_TYPE) in (
        MediaType.MUSIC, MediaType.TRACK,
    )


def _target_volume(player: State, action: MusicAction) -> float | None:
    if action.volume_percent is not None:
        return action.volume_percent / 100
    current = player.attributes.get(ATTR_MEDIA_VOLUME_LEVEL)
    if action.volume_step is not None and type(current) in (float, int) and 0 <= current <= 1:
        return min(1.0, max(0.0, round(current + action.volume_step / 100, 4)))
    return None


async def async_music_shortcut(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    text: str,
    device_id: str | None,
    user_id: str | None,
    llm_apis: str | Sequence[str] | None,
) -> tuple[MusicAction, State] | None:
    """Resolve an exact command against the configured player's current state."""
    action = _MUSIC_ACTION_BY_PHRASE.get(normalize_shortcut_sentence(text)) or _volume_action(text, exact=True)
    if action is not None and (
        player := await _async_music_player(hass, settings, device_id, user_id, llm_apis)
    ) is not None and _music_action_available(hass, player, action):
        return action, player
    return None


async def async_shortcut_phrase_catalog(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    device_id: str,
    user_id: str,
    llm_apis: str | Sequence[str] | None,
) -> list[ShortcutPhrases]:
    """List exact commands for a device without running the classifier or an action."""
    if not settings.get(CONF_SHORTCUTS_ENABLED, False):
        return []
    routes = async_eligible_shortcuts(hass, settings, device_id, llm_apis)
    catalog: list[ShortcutPhrases] = [
        {"name": route.name, "entity_id": route.entity_id, "sentences": route.sentences}
        for route in routes
        if route.sentences
    ]
    claimed = {normalize_shortcut_sentence(text) for route in routes for text in route.sentences}
    if settings.get(CONF_SHORTCUT_LOCAL_TIME, True):
        phrases = _TIME_SENTENCES | _PORTUGUESE_TIME_ALIASES
        if unclaimed := sorted(phrases - claimed):
            catalog.append({"name": "Hora local", "sentences": unclaimed})
        claimed.update(phrases)
    player = await _async_music_player(
        hass, settings, device_id, user_id, llm_apis, include_unavailable=True
    )
    if player is None:
        return catalog
    features = player.attributes.get(ATTR_SUPPORTED_FEATURES)
    if not isinstance(features, int):
        return catalog
    for action in _MUSIC_ACTIONS:
        sentences = [text for text in action.phrases if text not in claimed]
        if sentences and features & action.feature:
            catalog.append({
                "name": action.label, "sentences": sentences, "entity_id": player.entity_id,
                "available_now": _music_action_available(hass, player, action),
            })
    if features & MediaPlayerEntityFeature.VOLUME_SET:
        catalog.append({
            "name": _SET_VOLUME.label, "sentences": (), "entity_id": player.entity_id,
            "example": "Coloca o volume em 37% (de 0% a 100%)",
            "available_now": _music_action_available(hass, player, replace(_SET_VOLUME, volume_percent=37)),
        })
    return catalog


async def async_classifiable_shortcuts(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    routes: tuple[ConversationShortcut, ...],
    device_id: str | None,
    user_id: str | None,
    llm_apis: str | Sequence[str] | None,
    *,
    text: str = "",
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
        volume = _volume_action(text, exact=False)
        builtins.extend(
            ConversationShortcut(
                "music", action.label, _music_action_instructions(action),
                player.entity_id,
                music_action=action,
            )
            for action in (*_MUSIC_ACTIONS, *((volume,) if volume else ()))
            if _music_action_available(hass, player, action)
        )
    return (*builtins, *routes)


def _music_action_instructions(action: MusicAction) -> str:
    if action.volume_percent is not None:
        return (
            f"Set the volume of the linked player to exactly {action.volume_percent}%. "
            "Choose only for a request to set this absolute level. Ignore relative changes, "
            "volume queries, and requests targeting another player."
        )
    examples = f"Example requests: {', '.join(action.phrases)}."
    if action.volume_step is not None:
        direction = "Increase" if action.volume_step > 0 else "Decrease"
        return (
            f"{direction} the linked player's volume by 5 percentage points when the user "
            "asks for a relative change without specifying an amount or another player. "
            + examples
        )
    return f"{action.label}. Control the music player linked to the request's origin. {examples}"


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
    *,
    control_policy: OriginControlPolicy | None = None,
) -> intent.IntentResponse | ActionFailure:
    """Use an exposed and authorized shortcut target, or report why it failed."""
    language = _response_language(hass, user_input)
    if shortcut.kind == "time":
        return _clock_response(language)
    entity_id = shortcut.entity_id
    temperature = shortcut.kind == "temperature"
    if control_policy is not None and not temperature and not control_policy.allows_direct(hass, entity_id):
        return control_denied_response(language)
    if (user_id := user_input.context.user_id) is not None:
        permission = POLICY_READ if temperature else POLICY_CONTROL
        user = await hass.auth.async_get_user(user_id)
        if (
            user is None
            or not user.is_active
            or not user.permissions.check_entity(entity_id, permission)
        ):
            return ActionFailure("Configured shortcut", "Access to the shortcut target was denied.")

    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    state = hass.states.get(entity_id)
    expected_domain = {"temperature": SENSOR, "scene": INPUT_SELECT, "music": MEDIA_PLAYER}[
        shortcut.kind
    ]
    if (
        exposed is None
        or not exposed.async_get_should_expose(ASSISTANT, entity_id)
    ):
        return ActionFailure("Configured shortcut", "The shortcut target is not exposed to Assist.")
    if state is None or state.domain != expected_domain or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return ActionFailure(shortcut.name, "The shortcut target is unavailable.", entity_id)

    if shortcut.music_action is not None:
        if not _music_action_available(hass, state, shortcut.music_action):
            return ActionFailure(shortcut.name, "The player cannot perform this action in its current state.", entity_id)
        return await _async_execute_music_action(hass, user_input, shortcut.music_action, state)
    portuguese = _is_portuguese(language)
    response = intent.IntentResponse(language)
    if temperature:
        if (reply := _temperature_reply(state, portuguese)) is None:
            return ActionFailure(shortcut.name, "The sensor did not provide a usable temperature.", entity_id)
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
        return ActionFailure(
            shortcut.name, "The configured scene option or its service is unavailable.", entity_id, option
        )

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
        return ActionFailure(
            shortcut.name, f"Scene service failed ({type(err).__name__}).",
            entity_id, option, may_have_run=True,
        )
    else:
        updated = hass.states.get(entity_id)
        if updated is not None and updated.state == option:
            response.async_set_speech(
                f"Selecionei {option}." if portuguese else f"Selected {option}."
            )
            response.async_set_states([updated])
            return response

    return ActionFailure(
        shortcut.name, "The service returned but the selected option could not be confirmed.",
        entity_id, option, may_have_run=True,
    )


async def _async_execute_music_action(
    hass: HomeAssistant, user_input: ConversationInput, action: MusicAction, player: State
) -> intent.IntentResponse | ActionFailure:
    language = _response_language(hass, user_input)
    portuguese = _is_portuguese(language)
    response = intent.IntentResponse(language)
    volume = _target_volume(player, action)
    service_data: dict[str, str | float] = {ATTR_ENTITY_ID: player.entity_id}
    if volume is not None:
        service_data[ATTR_MEDIA_VOLUME_LEVEL] = volume
    try:
        await hass.services.async_call(
            MEDIA_PLAYER,
            action.service,
            service_data,
            blocking=True,
            context=user_input.context,
        )
    except Exception as err:
        LOGGER.warning(
            "Conversation music action %s failed (%s)", action.service, type(err).__name__
        )
        return ActionFailure(
            action.label, f"Media service {action.service} failed ({type(err).__name__}).",
            player.entity_id, f"{volume:.0%}" if volume is not None else None, may_have_run=True,
        )
    else:
        if volume is None:
            response.async_set_speech(action.speech_pt if portuguese else action.speech_en)
        elif portuguese:
            response.async_set_speech(f"Volume em {round(volume * 100)} por cento.")
        else:
            response.async_set_speech(f"Volume set to {round(volume * 100)} percent.")
    return response


async def async_local_shortcut(
    hass: HomeAssistant,
    user_input: ConversationInput,
    settings: Mapping[str, object],
    routes: Sequence[ConversationShortcut],
    llm_apis: str | Sequence[str] | None,
    *,
    on_match: Callable[[str], None] | None = None,
    control_policy: OriginControlPolicy | None = None,
) -> tuple[bool, intent.IntentResponse | ActionFailure | None]:
    """Report a local match separately from the result of executing it."""
    if not settings.get(CONF_SHORTCUTS_ENABLED, False):
        return False, None
    text = normalize_shortcut_sentence(user_input.text)
    if not text:
        return False, None
    matches = exact_shortcuts(routes, user_input.text)
    local_time = not matches and matches_local_time(settings, text)
    match_count = len(matches) + bool(local_time)
    if not match_count and (
        music_shortcut := await async_music_shortcut(
            hass,
            settings,
            user_input.text,
            user_input.device_id,
            user_input.context.user_id,
            llm_apis,
        )
    ) is not None:
        action, player = music_shortcut
        if on_match:
            on_match(action.label)
        if control_policy is not None and not control_policy.allows_direct(hass, player.entity_id):
            return True, control_denied_response(_response_language(hass, user_input))
        return True, await _async_execute_music_action(hass, user_input, action, player)
    if match_count != 1:
        return bool(match_count), None
    if matches:
        if on_match:
            on_match(matches[0].name)
        return True, await async_execute_shortcut(
            hass, user_input, matches[0], control_policy=control_policy
        )

    if on_match:
        on_match("Hora local")
    portuguese = text in (_PORTUGUESE_TIME | _PORTUGUESE_TIME_ALIASES)
    return True, _clock_response("pt-BR" if portuguese else "en")
