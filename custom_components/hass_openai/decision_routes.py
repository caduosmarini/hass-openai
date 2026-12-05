"""Validate and execute configured Conversation Decisions routes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent, llm

from .const import (
    CONF_DECISIONS_ENABLED,
    CONF_ORIGIN_TEXT,
    CONF_SHORTCUT_SOURCE_AREAS,
    CONF_SHORTCUT_SOURCE_DEVICES,
    LOGGER,
)
from .instructions import async_origin_area_id

_MAX_OPTIONS = 254  # Each question also includes a normal-conversation choice.
_MAX_DECISION_TEXT_LENGTH = 1048576
_RESERVED_SERVICES = frozenset(ScriptService)

DecisionAction = Literal["script", "reply", "llm"]


@dataclass(frozen=True, slots=True)
class DecisionRoute:
    """One configured option and its fixed action."""

    name: str
    instructions: str
    action: DecisionAction
    entity_id: str | None = None
    reply: str | None = None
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


def decision_routes(settings: Mapping[str, object]) -> tuple[DecisionRoute, ...]:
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
        if action not in ("script", "reply", "llm"):
            raise ValueError("Choose a script, reply, or conversation action")

        entity_id = None
        if action == "script":
            entity_id = _required_text(row, CONF_ENTITY_ID)
            if not valid_entity_id(entity_id) or not entity_id.startswith(f"{SCRIPT}."):
                raise ValueError("The Decisions route target must be a script")

        reply = None
        if action == "reply":
            reply = _required_text(row, "reply")
        elif action == "script" and (custom_reply := row.get("reply")) is not None:
            if not isinstance(custom_reply, str):
                raise ValueError("The script reply must be text")
            reply = custom_reply.strip() or None

        routes.append(
            DecisionRoute(
                name,
                instructions,
                cast(DecisionAction, action),
                entity_id,
                reply,
                _origin_ids(row, CONF_SHORTCUT_SOURCE_AREAS),
                _origin_ids(row, CONF_SHORTCUT_SOURCE_DEVICES),
            )
        )
    return tuple(routes)


@callback
def async_eligible_decision_routes(
    hass: HomeAssistant,
    settings: Mapping[str, object],
    device_id: str | None,
    llm_apis: str | Sequence[str] | None,
) -> tuple[DecisionRoute, ...]:
    """Select classifier options available to this origin and agent."""
    if not settings.get(CONF_DECISIONS_ENABLED, False):
        return ()
    routes = decision_routes(settings)
    area_id = (
        async_origin_area_id(hass, device_id)
        if device_id and any(route.source_areas for route in routes)
        else None
    )
    selected_apis = (llm_apis,) if isinstance(llm_apis, str) else llm_apis or ()
    allow_scripts = llm.LLM_API_ASSIST in selected_apis
    return tuple(
        route
        for route in routes
        if (allow_scripts or route.action != "script")
        and (
            not (route.source_areas or route.source_devices)
            or device_id in route.source_devices
            or area_id in route.source_areas
        )
    )


async def async_execute_decision_route(
    hass: HomeAssistant, user_input: ConversationInput, route: DecisionRoute
) -> intent.IntentResponse | None:
    """Respond locally or call the one configured, authorized script."""
    language = (
        hass.config.language if user_input.language == "*" else user_input.language
    )
    if route.action == "reply" and route.reply:
        response = intent.IntentResponse(language)
        response.response_type = intent.IntentResponseType.QUERY_ANSWER
        response.async_set_speech(route.reply)
        return response
    if route.action != "script" or not (entity_id := route.entity_id):
        return None

    context = user_input.context
    if (user_id := context.user_id) is not None:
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
        or state.domain != SCRIPT
        or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        or exposed is None
        or not exposed.async_get_should_expose(ASSISTANT, entity_id)
    ):
        return None
    registry_entry = er.async_get(hass).async_get(entity_id)
    if registry_entry is None or registry_entry.platform != SCRIPT:
        return None
    # Core registers the blocking per-script service by unique ID. An entity ID
    # changed in the registry can have a different object ID.
    service = registry_entry.unique_id
    if service in _RESERVED_SERVICES or not hass.services.has_service(SCRIPT, service):
        return None

    portuguese = language.lower().replace("_", "-").split("-", 1)[0] == "pt"
    response = intent.IntentResponse(language)
    try:
        await hass.services.async_call(SCRIPT, service, blocking=True, context=context)
    except Exception as err:
        LOGGER.warning("Decisions route script failed (%s)", type(err).__name__)
        # The script could have already performed an action before failing.
        response.async_set_error(
            intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
            "Não consegui confirmar a execução do script."
            if portuguese
            else "I couldn't confirm the script ran.",
        )
    else:
        response.async_set_speech(
            route.reply or ("Executei o script." if portuguese else "I ran the script.")
        )
    return response
