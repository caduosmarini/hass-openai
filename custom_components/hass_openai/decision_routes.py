"""Validate and execute configured Conversation Decisions routes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components.conversation import DOMAIN as ASSISTANT
from homeassistant.components.conversation import ConversationInput
from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
from homeassistant.components.script.const import DOMAIN as SCRIPT
from homeassistant.components.script.const import ScriptService
from homeassistant.const import (
    CONF_ENTITY_ID,
    CONF_NAME,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, callback, valid_entity_id
from homeassistant.exceptions import TemplateError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent, llm

from .action_failure import ActionFailure
from .const import (
    CONF_DECISIONS_ENABLED,
    CONF_DECISION_QUESTIONS,
    CONF_ORIGIN_TEXT,
    CONF_SHORTCUT_SENTENCES,
    CONF_SHORTCUT_SOURCE_AREAS,
    CONF_SHORTCUT_SOURCE_DEVICES,
    LOGGER,
)
from .conversation_shortcuts import normalize_shortcut_sentence
from .instructions import async_origin_area_id
from .control_policy import OriginControlPolicy, control_denied_response
from .route_templates import async_render_route_reply, validate_route_reply

_MAX_OPTIONS = 254  # Each question also includes a normal-conversation choice.
_MAX_QUESTIONS = 250  # Leave room in triage for four built-in groups and fallback.
_MAX_DECISION_TEXT_LENGTH = 1048576
_RESERVED_SERVICES = frozenset(ScriptService)

DecisionAction = Literal["script", "reply", "template", "llm"]


@dataclass(frozen=True, slots=True)
class DecisionRoute:
    """One configured option and its action."""

    name: str
    instructions: str
    action: DecisionAction
    entity_id: str | None = None
    reply: str | None = None
    source_areas: frozenset[str] = frozenset()
    source_devices: frozenset[str] = frozenset()
    sentences: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DecisionQuestion:
    """A classifier question with its own options, context and allowed origins."""

    name: str
    instructions: str
    routes: tuple[DecisionRoute, ...]
    include_context: bool
    source_areas: frozenset[str] = frozenset()
    source_devices: frozenset[str] = frozenset()


def _required_text(options: Mapping[str, object], key: str) -> str:
    value = options.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing Decisions route field: {key}")
    return value.strip()


def _origin_ids(options: Mapping[str, object], key: str) -> frozenset[str]:
    values = options.get(key, ())
    if not isinstance(values, (list, tuple)) or any(
        not isinstance(value, str) or not value.strip() for value in values
    ):
        raise ValueError(f"Invalid Decisions route origins: {key}")
    return frozenset(value.strip() for value in values)


def _decision_routes(settings: Mapping[str, object]) -> tuple[DecisionRoute, ...]:
    """Validate the classifier and convert its configured options to routes."""
    instructions = _required_text(settings, CONF_ORIGIN_TEXT)
    if len(instructions) > _MAX_DECISION_TEXT_LENGTH:
        raise ValueError("The Decisions routing question is too long")
    if not isinstance(settings.get("include_context", True), bool):
        raise ValueError("Invalid Decisions route context setting")
    rows = settings.get("options")
    if not isinstance(rows, (list, tuple)) or not 1 <= len(rows) <= _MAX_OPTIONS:
        raise ValueError(
            f"Configure between 1 and {_MAX_OPTIONS} Decisions route options"
        )

    routes = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Invalid Decisions route option")
        name = _required_text(row, CONF_NAME)
        instructions = _required_text(row, CONF_ORIGIN_TEXT)
        if len(name) + len(instructions) + 2 > _MAX_DECISION_TEXT_LENGTH:
            raise ValueError("The Decisions route description is too long")
        action = row.get("action")
        if action not in ("script", "reply", "template", "llm"):
            raise ValueError("Choose a script, text reply, template reply, or conversation action")

        entity_id = None
        if action == "script":
            entity_id = _required_text(row, CONF_ENTITY_ID)
            if not valid_entity_id(entity_id) or not entity_id.startswith(f"{SCRIPT}."):
                raise ValueError("The Decisions route target must be a script")

        reply = None
        if action in ("reply", "template"):
            reply = _required_text(row, "reply")
            if action == "template":
                validate_route_reply(reply)
        elif action == "script" and (custom_reply := row.get("reply")) is not None:
            if not isinstance(custom_reply, str):
                raise ValueError("The script reply must be text")
            reply = custom_reply.strip() or None

        text = row.get(CONF_SHORTCUT_SENTENCES, "")
        if not isinstance(text, str):
            raise ValueError("As frases exatas da opção devem ser texto.")
        sentences = tuple(line.strip() for line in text.splitlines() if line.strip())
        if any(not normalize_shortcut_sentence(sentence) for sentence in sentences):
            raise ValueError(f"As frases exatas de {name} precisam conter palavras ou números.")

        routes.append(
            DecisionRoute(
                name,
                instructions,
                cast(DecisionAction, action),
                entity_id,
                reply,
                _origin_ids(row, CONF_SHORTCUT_SOURCE_AREAS),
                _origin_ids(row, CONF_SHORTCUT_SOURCE_DEVICES),
                sentences,
            )
        )
    return tuple(routes)


def decision_route_questions(settings: Mapping[str, object]) -> tuple[DecisionQuestion, ...]:
    """Read multiple questions and keep the existing single-question format working."""
    questions = settings.get(CONF_DECISION_QUESTIONS, ())
    if not isinstance(questions, (list, tuple)):
        raise ValueError("Invalid Decisions questions.")
    rows = list(questions)
    if settings.get(CONF_ORIGIN_TEXT) or settings.get("options"):
        rows.insert(0, {**settings, CONF_NAME: settings.get(CONF_NAME) or "Decisões com ações"})
    if not 1 <= len(rows) <= _MAX_QUESTIONS:
        raise ValueError(f"Configure between 1 and {_MAX_QUESTIONS} Decisions questions.")

    parsed = []
    names = set()
    for row in rows:
        if not isinstance(row, Mapping):
            raise ValueError("Invalid Decisions question.")
        name = _required_text(row, CONF_NAME)
        if name.casefold() in names:
            raise ValueError("Use a distinct name for each Decisions question.")
        names.add(name.casefold())
        parsed.append(DecisionQuestion(
            name, _required_text(row, CONF_ORIGIN_TEXT), _decision_routes(row),
            cast(bool, row.get("include_context", True)),
            _origin_ids(row, CONF_SHORTCUT_SOURCE_AREAS),
            _origin_ids(row, CONF_SHORTCUT_SOURCE_DEVICES),
        ))
    return tuple(parsed)


@callback
def async_eligible_decision_questions(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    device_id: str | None,
    llm_apis: str | Sequence[str] | None,
    *,
    area_id: str | None = None,
) -> tuple[DecisionQuestion, ...]:
    """Filter both questions and their individual options by the actual origin."""
    if not settings.get(CONF_DECISIONS_ENABLED, False):
        return ()
    questions = decision_route_questions(settings)
    area_id = async_origin_area_id(hass, device_id) if device_id and any(
        question.source_areas or any(route.source_areas for route in question.routes)
        for question in questions
    ) else area_id
    selected_apis = (llm_apis,) if isinstance(llm_apis, str) else llm_apis or ()
    allow_scripts = llm.LLM_API_ASSIST in selected_apis

    def matches(areas: frozenset[str], devices: frozenset[str]) -> bool:
        return not (areas or devices) or device_id in devices or area_id in areas

    eligible = []
    for question in questions:
        if not matches(question.source_areas, question.source_devices):
            continue
        routes = tuple(
            route for route in question.routes
            if (allow_scripts or route.action != "script")
            and matches(route.source_areas, route.source_devices)
        )
        if routes:
            eligible.append(replace(question, routes=routes))
    return tuple(eligible)


def exact_decision_routes(
    questions: Sequence[DecisionQuestion], text: str
) -> tuple[DecisionRoute, ...]:
    """Match complete phrases after both levels of origin filtering."""
    normalized = normalize_shortcut_sentence(text)
    if not normalized:
        return ()
    return tuple(
        route
        for question in questions
        for route in question.routes
        if any(normalize_shortcut_sentence(sentence) == normalized for sentence in route.sentences)
    )


async def async_execute_decision_route(
    hass: HomeAssistant,
    user_input: ConversationInput,
    route: DecisionRoute,
    *,
    control_policy: OriginControlPolicy | None = None,
) -> intent.IntentResponse | ActionFailure | None:
    """Respond locally or call the one configured, authorized script."""
    language = (
        hass.config.language if user_input.language == "*" else user_input.language
    )
    if route.action in ("reply", "template") and route.reply:
        reply = route.reply
        if route.action == "template":
            try:
                reply = async_render_route_reply(reply, language)
            except TemplateError as err:
                LOGGER.warning(
                    "Decisions response template failed (%s)",
                    type(err.__cause__ or err).__name__,
                )
                return ActionFailure(
                    route.name, "The configured response template could not be rendered."
                )
        response = intent.IntentResponse(language)
        response.response_type = intent.IntentResponseType.QUERY_ANSWER
        response.async_set_speech(reply)
        return response
    if route.action != "script" or not (entity_id := route.entity_id):
        return None
    if control_policy is not None:
        # An arbitrary script can dispatch other services through templates and triggers.
        return control_denied_response(language)

    context = user_input.context
    if (user_id := context.user_id) is not None:
        user = await hass.auth.async_get_user(user_id)
        if (
            user is None
            or not user.is_active
            or not user.permissions.check_entity(entity_id, POLICY_CONTROL)
        ):
            return ActionFailure("Configured script", "Access to the script was denied.")

    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    state = hass.states.get(entity_id)
    if (
        exposed is None
        or not exposed.async_get_should_expose(ASSISTANT, entity_id)
    ):
        return ActionFailure("Configured script", "The script is not exposed to Assist.")
    if state is None or state.domain != SCRIPT or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return ActionFailure(route.name, "The script is unavailable.", entity_id)
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None or registry_entry.platform != SCRIPT:
        return ActionFailure(route.name, "The script is missing from the registry.", entity_id)
    # Core registers the blocking per-script service by unique ID. An entity ID
    # changed in the registry can have a different object ID.
    service = registry_entry.unique_id
    if service in _RESERVED_SERVICES or not hass.services.has_service(SCRIPT, service):
        return ActionFailure(route.name, "The configured script service is unavailable.", entity_id)

    portuguese = language.lower().replace("_", "-").split("-", 1)[0] == "pt"
    response = intent.IntentResponse(language)
    try:
        await hass.services.async_call(SCRIPT, service, blocking=True, context=context)
    except Exception as err:
        LOGGER.warning("Decisions route script failed (%s)", type(err).__name__)
        return ActionFailure(
            route.name, f"Script service failed ({type(err).__name__}).",
            entity_id, may_have_run=True,
        )
    else:
        response.async_set_speech(
            route.reply or ("Executei o script." if portuguese else "I ran the script.")
        )
    return response
