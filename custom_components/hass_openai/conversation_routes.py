"""Select and execute conversation routes from the integration or user settings."""

from collections.abc import Mapping, Sequence

from homeassistant.components.conversation import ConversationInput
from homeassistant.core import HomeAssistant
from homeassistant.helpers.intent import IntentResponse

from .action_failure import ActionFailure
from .control_policy import OriginControlPolicy
from .conversation_shortcuts import (
    ConversationShortcut,
    async_exact_builtin_shortcut,
    async_execute_shortcut,
    exact_shortcuts,
)
from .decision_routes import (
    DecisionQuestion,
    DecisionRoute,
    async_execute_decision_route,
    exact_decision_routes,
)

type ConversationRoute = ConversationShortcut | DecisionRoute


async def async_match_conversation_routes(
    hass: HomeAssistant,
    text: str,
    device_id: str | None,
    user_id: str | None,
    shortcut_settings: Mapping[str, object],
    shortcuts: Sequence[ConversationShortcut],
    questions: Sequence[DecisionQuestion],
    llm_apis: str | Sequence[str] | None,
) -> tuple[ConversationRoute, ...]:
    """Match local routes in their existing priority order."""
    if not text.strip():
        return ()
    if matches := exact_shortcuts(shortcuts, text):
        return matches
    if builtin := await async_exact_builtin_shortcut(
        hass, shortcut_settings, text, device_id, user_id, llm_apis
    ):
        return (builtin,)
    return exact_decision_routes(questions, text)


async def async_execute_conversation_route(
    hass: HomeAssistant,
    user_input: ConversationInput,
    route: ConversationRoute,
    *,
    control_policy: OriginControlPolicy | None = None,
) -> IntentResponse | ActionFailure | None:
    """Execute a selected route using the checks for its action."""
    if isinstance(route, ConversationShortcut):
        return await async_execute_shortcut(hass, user_input, route, control_policy=control_policy)
    return await async_execute_decision_route(hass, user_input, route, control_policy=control_policy)
