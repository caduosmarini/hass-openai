"""Conversation support for OpenAI."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from functools import partial
import json
import logging
import re
from typing import Literal, cast, override

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import ai_task, conversation
from homeassistant.components.homeassistant.llm import DYNAMIC_CONTEXT_PROMPT
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT, MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers import intent, llm
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OpenAIConfigEntry
from .action_failure import ActionFailure
from .assist_snapshot import async_assist_snapshot
from .const import (
    CONF_CONVERSATION_DECISIONS,
    CONF_CONVERSATION_ROUTES,
    CONF_CONVERSATION_SHORTCUTS,
    CONF_DECISIONS_MIN_CONFIDENCE,
    CONF_DECISIONS_MODEL,
    CONF_DECISIONS_TRIAGE_CONFIDENCE,
    CONF_DECISION_QUESTIONS,
    CONF_DECISIONS_ENABLED,
    CONF_EXPANDED_DECISIONS,
    CONF_EXPANDED_DECISIONS_ROUND_TIES_UP,
    CONF_PRELOAD_ASSIST_ENTITIES,
    CONF_SHORTCUTS_ENABLED,
    CONF_WEB_SEARCH,
    DEFAULT_DECISIONS_MIN_CONFIDENCE,
    DEFAULT_DECISIONS_TRIAGE_CONFIDENCE,
    DOMAIN,
)
from .conversation_history import (
    ConversationTrace,
    async_conversation_history,
    history_limit,
)
from .control_policy import OriginControlPolicy, ScopedControlAPI
from .conversation_routes import (
    async_execute_conversation_route,
    async_match_conversation_routes,
)
from .conversation_shortcuts import (
    ConversationShortcut,
    async_classifiable_shortcuts,
    async_eligible_shortcuts,
    scene_selector_ids,
)
from .decision_routes import DecisionQuestion, async_eligible_decision_questions
from .decisions import (
    MAX_DECISIONS_QUESTIONS,
    async_evaluate_provider_questions,
    conversation_questions,
    decision_values,
    with_recognized_speaker,
)
from .entity import OpenAIBaseLLMEntity, _convert_content_to_param, _format_tool
from .expanded_actions import (
    async_execute_expanded_action,
    async_expanded_actions,
    async_expanded_area_names,
)
from .expanded_routing import async_prepare_expanded_prompt, async_route_expanded
from .instructions import (
    async_conversation_instructions,
    async_origin_area_name,
    async_origin_instructions,
)
from .providers import default_decision_model, is_deepseek, resolve_provider_entry
from .routing_choices import TRIAGE_QUESTION, RoutingResult, async_route_request
from .speaker_recognition import (
    CONF_SPEAKER_HISTORY_SAMPLES,
    SpeakerRecognition,
    speaker_turn_history,
    remember_speaker_sample,
    take_speaker,
)
from .voice_profiles import async_voice_conversation_instructions

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)
_DECISIONS_TIMEOUT = 3
_TURN_PROMPT_PLACEHOLDER = "__HASS_OPENAI_TURN_INSTRUCTIONS__"
_VOICE_PROGRESS_INSTRUCTIONS = (
    "If a web search or Home Assistant tool is expected to take time, you may first say one short "
    "sentence in the user's language about what you are about to do. End that public "
    "text with two actual newline characters (a blank line), then call the tool in "
    "the same turn. After the tool returns, give a short final reply based on its "
    "result. For quick actions, skip the progress sentence and just report the result."
)
_CORE_ASSIST_CONTEXT = re.compile(
    rf"^{re.escape(DYNAMIC_CONTEXT_PROMPT)}\n"
    r"Static Context: An overview of the areas and the devices in this smart home:\n"
    r"(?:^- (?:areas|domain|names):[^\n]*(?:\n|$)(?:^(?:[ \t]+[^\n]*)?\n)*)+",
    re.MULTILINE,
)

def _speaker_prompt(
    speaker: SpeakerRecognition | None, previous_turns: Sequence[Mapping[str, str]] = (),
) -> str:
    """Present each turn's recognition result without assuming speaker continuity."""
    if speaker is not None and speaker.name:
        current = (
            "Local voice recognition matched the current speaker to the enrolled voice "
            + json.dumps(speaker.name, ensure_ascii=False)
            + ". Use this name for the current speaker."
        )
    elif speaker is not None or previous_turns:
        current = (
            "Local voice recognition did not identify the current speaker."
            if speaker is not None
            else "No voice recognition result was available for the current turn."
        )
        current += " Treat the current speaker as unknown based on voice."
    else:
        return ""

    earlier = ""
    if previous_turns:
        earlier = (
            " Previous requests in this conversation, oldest to newest: "
            + json.dumps(previous_turns, ensure_ascii=False)
            + ". Different people can use the same device or conversation. Each result describes "
            "only its own request. An unknown current voice does not invalidate an earlier match. "
            "If asked about a change, explain that the earlier voice matched and the current voice "
            "was not identified, when that is what the results say. Do not call it an earlier mistake."
        )
    return (
        current + earlier
        + " When asked about speaker recognition, report these results directly. "
        "Mention authentication only if explicitly relevant."
    )


def _with_assist_snapshot(prompt: str, api_prompt: str, snapshot: str) -> str:
    """Replace Core's known Assist inventory on the provider copy of the prompt."""
    if api_prompt and (match := _CORE_ASSIST_CONTEXT.search(api_prompt)):
        api_prompt_with_snapshot = (
            api_prompt[: match.start()] + snapshot + "\n" + api_prompt[match.end() :]
        )
        if f"\n{api_prompt}" in prompt:
            return prompt.replace(f"\n{api_prompt}", f"\n{api_prompt_with_snapshot}", 1)
    return f"{prompt}\n\n{snapshot}"


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: OpenAIConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up conversation entities."""
    for subentry in config_entry.subentries.values():
        if subentry.subentry_type != "conversation":
            continue

        async_add_entities(
            [OpenAIConversationEntity(config_entry, subentry)],
            config_subentry_id=subentry.subentry_id,
        )


class OpenAIConversationEntity(
    conversation.ConversationEntity,
    conversation.AbstractConversationAgent,
    OpenAIBaseLLMEntity,
):
    """OpenAI conversation agent."""

    _attr_supports_streaming = True

    def __init__(self, entry: OpenAIConfigEntry, subentry: ConfigSubentry) -> None:
        """Initialize the agent."""
        super().__init__(entry, subentry)
        if self.subentry.data.get(CONF_LLM_HASS_API):
            self._attr_supported_features = (
                conversation.ConversationEntityFeature.CONTROL
            )

    @property
    @override
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Return a list of supported languages."""
        return MATCH_ALL

    @override
    async def async_added_to_hass(self) -> None:
        """When entity is added to Home Assistant."""
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    @override
    async def async_will_remove_from_hass(self) -> None:
        """When entity will be removed from Home Assistant."""
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    @override
    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Process the user input and call the API."""
        if not history_limit(self.subentry.data):
            return await self._async_process_message(user_input, chat_log)
        trace = ConversationTrace(user_input.text, user_input.device_id)
        status = "cancelled"
        response = ""
        try:
            result = await self._async_process_message(user_input, chat_log, trace)
            status = "error" if result.response.error_code is not None else "ok"
            response = result.response.speech.get("plain", {}).get("speech", "")
            return result
        except Exception as err:
            status = "error"
            trace.step("error", error=type(err).__name__)
            raise
        finally:
            try:
                history = async_conversation_history(
                    self.hass, self.entry.entry_id, self.subentry.subentry_id
                )
                await history.async_append(trace.finish(status, response))
            except Exception as err:
                _LOGGER.warning("Could not record Conversation history (%s)", type(err).__name__)

    async def _async_process_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
        trace: ConversationTrace | None = None,
    ) -> conversation.ConversationResult:
        speaker = take_speaker(user_input.text)
        if speaker is not None and trace:
            sample = None
            if self.subentry.data.get(CONF_SPEAKER_HISTORY_SAMPLES) is True:
                sample = remember_speaker_sample(
                    self.hass, speaker, (self.entry.entry_id, self.subentry.subentry_id)
                )
            trace.step(
                "speaker", name=speaker.name, sample=sample,
                outcome="recognized" if speaker.name else "unknown",
            )
        options = self.subentry.data
        llm_context = user_input.as_llm_context(DOMAIN)
        decision_options = options.get(CONF_CONVERSATION_DECISIONS, {})
        evaluate = decision_options.get(CONF_DECISIONS_ENABLED, False)
        question_rows = decision_options.get(CONF_DECISION_QUESTIONS, [])
        expanded_settings = options.get(CONF_EXPANDED_DECISIONS, {})
        expanded = expanded_settings.get(CONF_DECISIONS_ENABLED, False)
        render_per_turn = expanded or evaluate or bool(question_rows)
        preload_assist = options.get(CONF_PRELOAD_ASSIST_ENTITIES, False)
        prompt = options.get(CONF_PROMPT) or llm.DEFAULT_INSTRUCTIONS_PROMPT

        decisions = None
        failure = None
        llm_apis = options.get(CONF_LLM_HASS_API)
        control_policy = OriginControlPolicy.for_origin(self.hass, options, user_input.device_id, speaker)
        if trace and control_policy and control_policy.speaker_rule_names:
            trace.step("speaker_exception", name=" · ".join(control_policy.speaker_rule_names))
        route_settings = options.get(CONF_CONVERSATION_ROUTES, {})
        shortcut_settings = options.get(CONF_CONVERSATION_SHORTCUTS, {})
        routes = ()
        shortcuts = ()
        request_user_id = llm_context.context.user_id if llm_context.context else None
        earlier_speakers = speaker_turn_history(chat_log, self.subentry.subentry_id, request_user_id, speaker)
        if user_input.text.strip():
            try:
                routes = async_eligible_decision_questions(
                    self.hass, route_settings, user_input.device_id, llm_apis
                )
            except ValueError:
                _LOGGER.warning("Invalid conversation routes for %s", self.entity_id)
            try:
                shortcuts = async_eligible_shortcuts(
                    self.hass, shortcut_settings, user_input.device_id, llm_apis
                )
            except ValueError:
                _LOGGER.warning("Invalid conversation shortcuts for %s", self.entity_id)
                shortcut_settings = {}

        matches = await async_match_conversation_routes(
            self.hass,
            user_input.text,
            user_input.device_id,
            request_user_id,
            shortcut_settings,
            shortcuts,
            routes,
            llm_apis,
        )
        if len(matches) == 1:
            route = matches[0]
            if trace:
                trace.step("exact", name=route.name, outcome="selected")
            response = await async_execute_conversation_route(
                self.hass, user_input, route, control_policy=control_policy,
            )
            if trace:
                self._record_action(trace, response)
            if isinstance(response, ActionFailure):
                failure = response
            elif response is not None:
                return self._record_direct_response(chat_log, response)
        elif trace:
            if matches:
                trace.step("exact", outcome="fallback", count=len(matches))
            else:
                trace.step("exact", outcome="miss")

        if (
            not expanded
            and not matches
            and not routes
            and shortcut_settings.get(CONF_SHORTCUTS_ENABLED, False)
            and user_input.text.strip()
        ):
            response, decisions = await self._async_classify_shortcuts(
                user_input,
                shortcut_settings,
                shortcuts,
                question_rows if evaluate else None,
                llm_apis,
                control_policy=control_policy,
                trace=trace,
                speaker=speaker,
            )
            if isinstance(response, ActionFailure):
                failure = response
            elif response is not None:
                return self._record_direct_response(chat_log, response)

        # Core can reuse the system prompt when tools are enabled. Keep a stable
        # placeholder in that cache and replace it only in the provider request.
        cached_prompt = cast(conversation.SystemContent, chat_log.content[0]).content
        if cached_prompt.startswith(_TURN_PROMPT_PLACEHOLDER) != render_per_turn:
            chat_log.llm_api = None

        if control_policy is not None:
            # Core caches API instances. Build fresh guarded tools for the current rules.
            chat_log.llm_api = None
            selected = (llm_apis,) if isinstance(llm_apis, str) else llm_apis or ()
            llm_api = ScopedControlAPI(
                self.hass, control_policy, llm.LLM_API_ASSIST in selected
            )
        else:
            llm_api = llm_apis

        try:
            await chat_log.async_provide_llm_data(
                llm_context,
                llm_api,
                _TURN_PROMPT_PLACEHOLDER
                if render_per_turn
                else "{% set decisao = {} %}" + prompt,
                user_input.extra_system_prompt,
            )
        except conversation.ConverseError as err:
            if trace:
                trace.step("error", error=type(err).__name__)
            if failure is not None:
                return self._record_recovery_error(user_input, chat_log)
            return err.as_conversation_result()

        origin = "\n\n".join(filter(None, (
            async_origin_instructions(self.hass, options, user_input.device_id),
            async_voice_conversation_instructions(self.hass, self.entry),
            _speaker_prompt(speaker, earlier_speakers),
        )))
        voice_progress = (
            _VOICE_PROGRESS_INSTRUCTIONS
            if user_input.satellite_id and (
                options.get(CONF_WEB_SEARCH) or (chat_log.llm_api and chat_log.llm_api.tools)
            ) else ""
        )
        system_prompt = None
        if render_per_turn or preload_assist:
            user_id = llm_context.context.user_id if llm_context.context else None
            user = await self.hass.auth.async_get_user(user_id) if user_id else None
            core_prompt = cast(conversation.SystemContent, chat_log.content[0]).content
            if preload_assist and control_policy is None and (user is not None or not user_id):
                snapshot = async_assist_snapshot(
                    self.hass,
                    for_conversation=True,
                    can_read=partial(user.permissions.check_entity, key=POLICY_READ)
                    if user is not None
                    else None,
                )
                if snapshot:
                    api_prompt = chat_log.llm_api.api_prompt if chat_log.llm_api else ""
                    core_prompt = _with_assist_snapshot(core_prompt, api_prompt, snapshot)
            if expanded:
                area = async_origin_area_name(self.hass, user_input.device_id)
                decisions_origin = "\n\n".join(filter(None, (origin, voice_progress)))
                history = [
                    item for item in _convert_content_to_param(chat_log.content[1:])
                    if item.get("type") in ("message", "function_call", "function_call_output")
                ]
                if (history and history[-1].get("role") == "user"
                        and history[-1].get("content") == user_input.text):
                    history.pop()
                tools = [
                    _format_tool(tool, chat_log.llm_api.custom_serializer)
                    for tool in chat_log.llm_api.tools
                ] if chat_log.llm_api else []
                base_context = core_prompt.removeprefix(_TURN_PROMPT_PLACEHOLDER)
                questions = self._decision_questions(question_rows) if evaluate else {}
                instructions = await async_prepare_expanded_prompt(
                    user_input.text, prompt, decisions_origin, area, questions,
                    partial(self._async_get_decision_answers, trace=trace, speaker=speaker),
                    lambda values: self._render_instructions(
                        prompt, llm_context, values, user.name if user is not None else None
                    ),
                    context_prompt=base_context, history=history, tools=tools,
                )
                core_prompt = instructions + base_context
                if not matches and user_input.text.strip():
                    response = await self._async_expanded_route(
                        user_input, routes, shortcuts, shortcut_settings, llm_apis,
                        core_prompt, decisions_origin, area,
                        expanded_settings.get(CONF_EXPANDED_DECISIONS_ROUND_TIES_UP, False),
                        trace, history=history, tools=tools, control_policy=control_policy,
                        speaker=speaker,
                    )
                    if isinstance(response, ActionFailure):
                        failure = response
                    elif response is not None:
                        return self._record_direct_response(chat_log, response)
            elif render_per_turn:
                if evaluate and decisions is None:
                    decisions = await self._async_get_decisions(
                        user_input.text, question_rows, trace, speaker=speaker,
                    )
                instructions = self._render_instructions(
                    prompt, llm_context, decisions or {}, user.name if user is not None else None,
                )
                core_prompt = instructions + core_prompt.removeprefix(_TURN_PROMPT_PLACEHOLDER)
            system_prompt = core_prompt

        if not expanded and routes and not matches and failure is None:
            evidence = user_input.text
            if any(question.include_context for question in routes):
                context_prompt = (
                    system_prompt
                    if system_prompt is not None
                    else cast(conversation.SystemContent, chat_log.content[0]).content
                )
                history = [
                    {"role": content.role, "text": content.content}
                    for content in chat_log.content[1:]
                    if isinstance(
                        content, (conversation.UserContent, conversation.AssistantContent)
                    )
                    and isinstance(content.content, str)
                    and content.content
                ]
                if history and history[-1] == {"role": "user", "text": user_input.text}:
                    history.pop()
                evidence = json.dumps(
                    {
                        "agent_prompt": context_prompt,
                        "origin_instructions": origin,
                        "history": history,
                        "request": user_input.text,
                    },
                    ensure_ascii=False,
                )
            response = await self._async_route(
                user_input,
                routes,
                evidence,
                shortcut_settings,
                shortcuts,
                llm_apis,
                trace,
                control_policy=control_policy,
                speaker=speaker,
            )
            if isinstance(response, ActionFailure):
                failure = response
            elif response is not None:
                return self._record_direct_response(chat_log, response)

        start = len(chat_log.content)
        if trace:
            trace.step("llm", outcome="started")
        if failure is not None:
            origin = "\n\n".join(filter(None, (origin, failure.model_context())))
        if voice_progress:
            origin = "\n\n".join(filter(None, (origin, voice_progress)))
        try:
            await self._async_handle_chat_log(
                chat_log,
                origin_instructions=origin,
                system_prompt=system_prompt,
                voice_web_progress=bool(user_input.satellite_id),
            )
        except HomeAssistantError as err:
            if failure is None:
                raise
            if trace:
                trace.step("llm", outcome="error", error=type(err).__name__)
            return self._record_recovery_error(user_input, chat_log)
        if trace:
            tools = [
                item.tool_name for item in chat_log.content[start:]
                if isinstance(item, conversation.ToolResultContent)
            ]
            trace.step("llm", outcome="completed", tools=tools)

        result = conversation.async_get_result_from_chat_log(user_input, chat_log)
        if failure is not None and result.response.error_code is not None:
            return self._record_recovery_error(user_input, chat_log)
        return result

    def _record_recovery_error(
        self, user_input: conversation.ConversationInput, chat_log: conversation.ChatLog
    ) -> conversation.ConversationResult:
        language = self.hass.config.language if user_input.language == "*" else user_input.language
        portuguese = language.lower().replace("_", "-").split("-", 1)[0] == "pt"
        response = intent.IntentResponse(language)
        response.async_set_error(
            intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
            "O atalho falhou e não consegui concluir o pedido de outra forma."
            if portuguese else "The shortcut failed and I couldn't complete the request another way.",
        )
        return self._record_direct_response(chat_log, response)

    def _record_direct_response(
        self, chat_log: conversation.ChatLog, response: intent.IntentResponse,
    ) -> conversation.ConversationResult:
        """Record a local outcome as an ordinary turn so follow-ups can use it."""
        speech = response.speech.get("plain", {}).get("speech", "")
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=self.entity_id, content=speech)
        )
        return conversation.ConversationResult(
            response=response,
            conversation_id=chat_log.conversation_id,
        )

    async def _async_expanded_route(
        self,
        user_input: conversation.ConversationInput,
        routes: tuple[DecisionQuestion, ...],
        configured_shortcuts: tuple[ConversationShortcut, ...],
        shortcut_settings: Mapping[str, object],
        llm_apis: str | list[str] | None,
        prompt: str,
        origin: str,
        area: str | None,
        round_ties_up: bool,
        trace: ConversationTrace | None,
        *,
        history: Sequence[Mapping[str, object]],
        tools: Sequence[Mapping[str, object]],
        control_policy: OriginControlPolicy | None = None,
        speaker: SpeakerRecognition | None = None,
    ) -> intent.IntentResponse | ActionFailure | None:
        """Gather eligible options and act only on an accepted selection."""
        device_id, user_id = user_input.device_id, user_input.context.user_id
        shortcuts = await async_classifiable_shortcuts(
            self.hass, shortcut_settings, configured_shortcuts, device_id, user_id,
            llm_apis, text=user_input.text,
        )
        actions = await async_expanded_actions(
            self.hass, device_id=device_id, user_id=user_id, llm_apis=llm_apis,
            scene_selectors=scene_selector_ids(shortcut_settings),
            control_policy=control_policy,
        )
        language = self.hass.config.language if user_input.language == "*" else user_input.language
        triage_minimum, action_minimum = self._shortcut_probabilities()
        result = await async_route_expanded(
            user_input.text, shortcuts, routes, actions,
            self._routing_evaluator(trace, triage_minimum, action_minimum, speaker=speaker),
            prompt=prompt, origin=origin, origin_area=area, history=history,
            tools=tools,
            known_areas=async_expanded_area_names(self.hass) if actions else None,
            triage_min_probability=triage_minimum, min_probability=action_minimum,
        )
        if trace:
            self._record_triage(trace, result)
            selected = result.action or result.route
            trace.step(
                "expanded_decision", name=selected.name if selected else None,
                calls=result.calls, probability=result.probability,
                outcome="selected" if selected else "fallback",
            )
        if result.route is not None:
            response = await async_execute_conversation_route(
                self.hass, user_input, result.route, control_policy=control_policy,
            )
        elif result.action is not None:
            execution = await async_execute_expanded_action(
                self.hass, user_input, result.action,
                value=result.value.value if result.value is not None else None,
                unit=result.value.unit if result.value is not None else None,
                round_ties_up=round_ties_up,
                control_policy=control_policy,
            )
            if isinstance(execution, ActionFailure):
                if trace:
                    self._record_action(trace, execution)
                response = intent.IntentResponse(language)
                response.async_set_error(
                    intent.IntentResponseErrorCode.FAILED_TO_HANDLE,
                    ("Não consegui confirmar a execução." if execution.may_have_run
                     else "Não consegui aplicar essa ação.")
                    if language.lower().startswith("pt") else "I could not confirm the action.",
                )
                return response
            response = intent.IntentResponse(language)
            if result.action.read_only:
                response.response_type = intent.IntentResponseType.QUERY_ANSWER
            response.async_set_speech(execution.speech)
        else:
            return None
        if trace:
            self._record_action(trace, response)
        return response

    async def _async_route(
        self,
        user_input: conversation.ConversationInput,
        routes: tuple[DecisionQuestion, ...],
        evidence: str,
        shortcut_settings: Mapping[str, object],
        configured_shortcuts: tuple[ConversationShortcut, ...],
        llm_apis: str | list[str] | None,
        trace: ConversationTrace | None = None,
        *,
        control_policy: OriginControlPolicy | None = None,
        speaker: SpeakerRecognition | None = None,
    ) -> intent.IntentResponse | ActionFailure | None:
        """Classify against configured choices, then execute only the selected action."""
        try:
            shortcuts = await async_classifiable_shortcuts(
                self.hass,
                shortcut_settings,
                configured_shortcuts,
                user_input.device_id,
                user_input.context.user_id,
                llm_apis,
                text=user_input.text,
            )
        except ValueError:
            shortcuts = ()
        triage_probability, action_probability = self._shortcut_probabilities()
        result = await async_route_request(
            user_input.text,
            shortcuts,
            self._routing_evaluator(trace, triage_probability, action_probability, speaker=speaker),
            custom=routes,
            custom_evidence=evidence,
            shortcut_instructions=(
                await self._async_shortcut_instructions(user_input) if shortcuts else ""
            ),
            shortcut_area=(
                async_origin_area_name(self.hass, user_input.device_id) if shortcuts else None
            ),
            triage_min_probability=triage_probability,
            min_probability=action_probability,
            on_triage=partial(self._record_triage, trace) if trace else None,
        )
        self._record_decision(trace, result)
        if result.route is None:
            return None
        response = await async_execute_conversation_route(
            self.hass, user_input, result.route, control_policy=control_policy,
        )
        if trace:
            self._record_action(trace, response)
        return response

    @staticmethod
    def _record_action(
        trace: ConversationTrace, response: intent.IntentResponse | ActionFailure | None
    ) -> None:
        if isinstance(response, ActionFailure):
            trace.step("action", outcome="error", name=response.action, error=response.reason)
            return
        if response is None:
            outcome = "fallback"
        else:
            outcome = "error" if response.error_code is not None else "handled"
        trace.step("action", outcome=outcome)

    def _routing_evaluator(
        self, trace: ConversationTrace | None, triage_minimum: float, action_minimum: float,
        *, speaker: SpeakerRecognition | None = None,
    ) -> Callable[
        [str, Mapping[str, ai_task.EvaluationQuestion]],
        Awaitable[dict[str, ai_task.EvaluationAnswer]],
    ]:
        async def evaluate(
            text: str, questions: Mapping[str, ai_task.EvaluationQuestion]
        ) -> dict[str, ai_task.EvaluationAnswer]:
            triage = TRIAGE_QUESTION in questions
            return await self._async_get_decision_answers(
                text, questions, skip_refusals=True, trace=trace,
                call_kind="triage" if triage else "action",
                minimum=triage_minimum if triage else action_minimum,
                speaker=speaker,
            )

        return evaluate

    @staticmethod
    def _record_triage(trace: ConversationTrace, result: RoutingResult) -> None:
        trace.step(
            "triage", group=result.triage_choice, group_probability=result.triage_probability,
            calls=result.calls, outcome="selected" if result.group else "fallback",
        )

    @staticmethod
    def _record_decision(trace: ConversationTrace | None, result: RoutingResult) -> None:
        if trace and result.group:
            trace.step(
                "decision",
                name=result.route.name if result.route is not None else None,
                probability=result.probability,
                outcome="selected" if result.route is not None else "fallback",
            )

    async def _async_get_decisions(
        self, text: str, rows: list[dict[str, str]], trace: ConversationTrace | None = None,
        *, speaker: SpeakerRecognition | None = None,
    ) -> dict[str, str | float | None]:
        """Evaluate the current utterance and provide a value for each question."""
        if not text.strip():
            return {}

        questions = self._decision_questions(rows)
        answers = await self._async_get_decision_answers(text, questions, trace=trace, speaker=speaker)
        return decision_values(questions, answers)

    def _decision_questions(
        self, rows: list[dict[str, str]]
    ) -> dict[str, ai_task.EvaluationQuestion]:
        """Load configured prompt questions, with a fallback for invalid entries."""
        try:
            return conversation_questions(rows)
        except ValueError:
            _LOGGER.warning("Invalid Decisions configuration for %s", self.entity_id)
            return {}

    async def _async_get_decision_answers(
        self,
        text: str,
        questions: Mapping[str, ai_task.EvaluationQuestion],
        *,
        skip_refusals: bool = False,
        trace: ConversationTrace | None = None,
        call_kind: str = "prompt",
        minimum: float | None = None,
        speaker: SpeakerRecognition | None = None,
    ) -> dict[str, ai_task.EvaluationAnswer]:
        """Run one bounded Decisions batch for the utterance."""
        if not questions:
            return {}
        if speaker is not None and speaker.name:
            text, questions = with_recognized_speaker(
                text, questions, request=speaker.text, name=speaker.name,
            )
        answers = {}
        outcome = "unanswered"
        estimated = False
        try:
            options = self.subentry.data
            provider = resolve_provider_entry(self.hass, self.entry, options, "decisions")
            estimated = is_deepseek(provider)
            async with asyncio.timeout(8 if estimated else _DECISIONS_TIMEOUT):
                answers = await async_evaluate_provider_questions(
                    provider,
                    options.get(CONF_DECISIONS_MODEL) or default_decision_model(provider),
                    text,
                    questions,
                    skip_refusals=skip_refusals,
                )
            if answers:
                outcome = "ok"
        except (HomeAssistantError, TimeoutError) as err:
            outcome = "timeout" if isinstance(err, TimeoutError) else "error"
            _LOGGER.warning(
                "Decisions evaluation failed for %s (%s)",
                self.entity_id,
                type(err).__name__
                if isinstance(err, TimeoutError)
                else type(err.__cause__ or err).__name__,
            )
        if trace:
            trace_questions = (
                {TRIAGE_QUESTION: questions[TRIAGE_QUESTION], **questions}
                if TRIAGE_QUESTION in questions else questions
            )
            trace.decision_call(call_kind, outcome, trace_questions, answers, minimum, estimated=estimated)
        return answers

    async def _async_classify_shortcuts(
        self,
        user_input: conversation.ConversationInput,
        settings: Mapping[str, object],
        routes: tuple[ConversationShortcut, ...],
        question_rows: list[dict[str, str]] | None,
        llm_apis: str | list[str] | None,
        *,
        control_policy: OriginControlPolicy | None = None,
        trace: ConversationTrace | None = None,
        speaker: SpeakerRecognition | None = None,
    ) -> tuple[intent.IntentResponse | ActionFailure | None, dict[str, str | float | None] | None]:
        """Classify integrated routes and share their triage with prompt questions."""
        shortcuts = await async_classifiable_shortcuts(
            self.hass,
            settings,
            routes,
            user_input.device_id,
            user_input.context.user_id,
            llm_apis,
            text=user_input.text,
        )
        if not shortcuts:
            if trace:
                trace.step("triage", outcome="no_options", calls=0)
            return None, None

        # Share a call with the prompt questions when all questions fit.
        prompt_questions = (
            self._decision_questions(question_rows) if question_rows is not None else {}
        )
        combine_questions = len(prompt_questions) < MAX_DECISIONS_QUESTIONS
        triage_probability, action_probability = self._shortcut_probabilities()
        result = await async_route_request(
            user_input.text,
            shortcuts,
            self._routing_evaluator(trace, triage_probability, action_probability, speaker=speaker),
            prompt_questions=prompt_questions if combine_questions else None,
            shortcut_instructions=await self._async_shortcut_instructions(user_input),
            shortcut_area=async_origin_area_name(self.hass, user_input.device_id),
            triage_min_probability=triage_probability,
            min_probability=action_probability,
            on_triage=partial(self._record_triage, trace) if trace else None,
        )
        self._record_decision(trace, result)
        if trace and combine_questions and prompt_questions:
            trace.step("prompt_questions", count=len(prompt_questions), calls=0)
        if result.route is not None:
            response = await async_execute_conversation_route(
                self.hass, user_input, result.route, control_policy=control_policy,
            )
            if trace:
                self._record_action(trace, response)

        decisions = (
            decision_values(prompt_questions, result.prompt_answers)
            if combine_questions
            else None
        )
        return response, decisions

    def _shortcut_probabilities(self) -> tuple[float, float]:
        options = self.subentry.data
        triage = options.get(CONF_DECISIONS_TRIAGE_CONFIDENCE, DEFAULT_DECISIONS_TRIAGE_CONFIDENCE)
        action = options.get(CONF_DECISIONS_MIN_CONFIDENCE, DEFAULT_DECISIONS_MIN_CONFIDENCE)
        return triage / 100, action / 100

    async def _async_shortcut_instructions(
        self, user_input: conversation.ConversationInput
    ) -> str:
        """Render the pre-prompt and origin rules for shortcut classification."""
        options = self.subentry.data
        user_id = user_input.context.user_id
        user = await self.hass.auth.async_get_user(user_id) if user_id else None
        instructions = self._render_instructions(
            options.get(CONF_PROMPT) or llm.DEFAULT_INSTRUCTIONS_PROMPT,
            user_input.as_llm_context(DOMAIN),
            {},
            user.name if user is not None else None,
        )
        origin = async_origin_instructions(self.hass, options, user_input.device_id)
        return "\n\n".join(filter(None, (instructions, origin)))

    def _render_instructions(
        self,
        prompt: str,
        llm_context: llm.LLMContext,
        decisions: dict[str, str | float | None],
        user_name: str | None,
    ) -> str:
        """Render this turn's instructions with the standard HA variables."""
        try:
            return async_conversation_instructions(
                self.hass,
                prompt,
                llm_context=llm_context,
                user_name=user_name,
                decisions=decisions,
            )
        except TemplateError:
            _LOGGER.warning(
                "Could not render Decisions instructions for %s; using default instructions",
                self.entity_id,
            )
            return async_conversation_instructions(
                self.hass,
                None,
                llm_context=llm_context,
                user_name=user_name,
                decisions=decisions,
            )
