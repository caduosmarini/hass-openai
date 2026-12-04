"""Conversation support for OpenAI."""

import asyncio
import logging
from typing import Literal, cast, override

from homeassistant.components import ai_task, conversation
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_LLM_HASS_API, CONF_PROMPT, MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm, template
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OpenAIConfigEntry
from .const import (
    CONF_AREA_INSTRUCTIONS,
    CONF_CONVERSATION_DECISIONS,
    CONF_DECISION_QUESTIONS,
    CONF_DECISIONS_ENABLED,
    CONF_DEVICE_INSTRUCTIONS,
    CONF_ORIGIN_RULES,
    CONF_ORIGIN_TARGET,
    CONF_ORIGIN_TEXT,
    DOMAIN,
    RECOMMENDED_DECISION_MODEL,
)
from .decisions import async_evaluate_questions, conversation_questions
from .entity import OpenAIBaseLLMEntity

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)
_DECISIONS_TIMEOUT = 3
_TURN_PROMPT_PLACEHOLDER = "__HASS_OPENAI_TURN_INSTRUCTIONS__"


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
        options = self.subentry.data
        llm_context = user_input.as_llm_context(DOMAIN)
        decision_options = options.get(CONF_CONVERSATION_DECISIONS, {})
        evaluate = decision_options.get(CONF_DECISIONS_ENABLED, False)
        question_rows = decision_options.get(CONF_DECISION_QUESTIONS, [])
        render_per_turn = evaluate or bool(question_rows)
        prompt = options.get(CONF_PROMPT) or llm.DEFAULT_INSTRUCTIONS_PROMPT

        # Core can reuse the system prompt when tools are enabled. Keep a stable
        # placeholder in that cache and replace it only in the provider request.
        cached_prompt = cast(conversation.SystemContent, chat_log.content[0]).content
        if cached_prompt.startswith(_TURN_PROMPT_PLACEHOLDER) != render_per_turn:
            chat_log.llm_api = None

        try:
            await chat_log.async_provide_llm_data(
                llm_context,
                options.get(CONF_LLM_HASS_API),
                _TURN_PROMPT_PLACEHOLDER
                if render_per_turn
                else "{% set decisao = {} %}" + prompt,
                user_input.extra_system_prompt,
            )
        except conversation.ConverseError as err:
            return err.as_conversation_result()

        system_prompt = None
        if render_per_turn:
            decisions = (
                await self._async_get_decisions(user_input.text, question_rows)
                if evaluate
                else {}
            )
            instructions = await self._async_render_instructions(
                prompt, llm_context, decisions
            )
            core_prompt = cast(conversation.SystemContent, chat_log.content[0]).content
            system_prompt = instructions + core_prompt.removeprefix(
                _TURN_PROMPT_PLACEHOLDER
            )

        await self._async_handle_chat_log(
            chat_log,
            origin_instructions=self._origin_instructions(user_input.device_id),
            system_prompt=system_prompt,
        )

        return conversation.async_get_result_from_chat_log(user_input, chat_log)

    async def _async_get_decisions(
        self, text: str, rows: list[dict[str, str]]
    ) -> dict[str, str | float | None]:
        """Evaluate the current utterance and provide a value for each question."""
        if not text.strip():
            return {}

        try:
            questions = conversation_questions(rows)
        except ValueError:
            _LOGGER.warning("Invalid Decisions configuration for %s", self.entity_id)
            return {}

        decisions: dict[str, str | float | None] = dict.fromkeys(questions)
        try:
            async with asyncio.timeout(_DECISIONS_TIMEOUT):
                answers = await async_evaluate_questions(
                    self.entry.runtime_data.with_options(max_retries=0),
                    RECOMMENDED_DECISION_MODEL,
                    text,
                    questions,
                )
        except (HomeAssistantError, TimeoutError) as err:
            _LOGGER.warning(
                "Decisions evaluation failed for %s (%s)",
                self.entity_id,
                type(err).__name__
                if isinstance(err, TimeoutError)
                else type(err.__cause__ or err).__name__,
            )
            return decisions

        for name, answer in answers.items():
            if isinstance(answer, ai_task.ChoiceAnswer):
                decisions[name] = answer.choice
            elif isinstance(answer, ai_task.NoulAnswer):
                decisions[name] = answer.noul
        return decisions

    async def _async_render_instructions(
        self,
        prompt: str,
        llm_context: llm.LLMContext,
        decisions: dict[str, str | float | None],
    ) -> str:
        """Render this turn's instructions with the standard HA variables."""
        user_name = None
        if llm_context.context and llm_context.context.user_id:
            user = await self.hass.auth.async_get_user(llm_context.context.user_id)
            if user is not None:
                user_name = user.name

        variables = {
            "ha_name": self.hass.config.location_name,
            "user_name": user_name,
            "llm_context": llm_context,
            "decisao": decisions,
        }
        try:
            return template.Template(prompt, self.hass).async_render(
                variables, parse_result=False
            )
        except TemplateError:
            _LOGGER.warning(
                "Could not render Decisions instructions for %s; using default instructions",
                self.entity_id,
            )
            return template.Template(
                llm.DEFAULT_INSTRUCTIONS_PROMPT, self.hass
            ).async_render(variables, parse_result=False)

    def _origin_instructions(self, device_id: str | None) -> str:
        """Select instructions for the current device and its effective area."""
        if not device_id:
            return ""

        options = self.subentry.data
        area_rules = options.get(CONF_AREA_INSTRUCTIONS, {}).get(CONF_ORIGIN_RULES, [])
        device_rules = options.get(CONF_DEVICE_INSTRUCTIONS, {}).get(
            CONF_ORIGIN_RULES, []
        )
        area_id = None
        if area_rules and (device := dr.async_get(self.hass).async_get(device_id)):
            area_id = dr.async_get_effective_area_id(self.hass, device)

        area_instructions = [
            rule[CONF_ORIGIN_TEXT].strip()
            for rule in area_rules
            if area_id and rule[CONF_ORIGIN_TARGET] == area_id
        ]
        device_instructions = [
            rule[CONF_ORIGIN_TEXT].strip()
            for rule in device_rules
            if rule[CONF_ORIGIN_TARGET] == device_id
        ]
        return "\n\n".join(filter(None, (*area_instructions, *device_instructions)))
