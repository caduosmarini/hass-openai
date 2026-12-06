"""AI Task integration for OpenAI."""

import base64
from json import JSONDecodeError
import logging
from pathlib import Path
from typing import TYPE_CHECKING, override

from openai.types.decision_input_message_param import DecisionInputMessageParam
from openai.types.decision_input_part_union_param import DecisionInputPartUnionParam
from openai.types.responses.response_output_item import ImageGenerationCall

from homeassistant.components import ai_task, conversation
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.json import json_dumps
from homeassistant.util.json import json_loads

from .chat_completions import supports_chat_attachments
from .const import (
    CONF_CHAT_MODEL,
    CONF_IMAGE_MODEL,
    DEEPSEEK_DEFAULT_MODEL,
    RECOMMENDED_CHAT_MODEL,
    RECOMMENDED_IMAGE_MODEL,
    UNSUPPORTED_IMAGE_MODELS,
)
from .decisions import async_evaluate_provider_questions
from .entity import OpenAIBaseLLMEntity
from .providers import default_decision_model, is_deepseek, resolve_provider_entry, uses_chat_completions

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigSubentry

    from . import OpenAIConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: OpenAIConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up AI Task entities."""
    for subentry in config_entry.subentries.values():
        if subentry.subentry_type == "ai_task_data":
            try:
                provider = resolve_provider_entry(
                    hass, config_entry, subentry.data, "model", require_loaded=False
                )
            except HomeAssistantError:
                chat_compatible = False
                deepseek = False
                vision = False
            else:
                deepseek = is_deepseek(provider)
                chat_compatible = uses_chat_completions(provider)
                vision = supports_chat_attachments(
                    provider, subentry.data.get(CONF_CHAT_MODEL) or DEEPSEEK_DEFAULT_MODEL
                )
            entity: ai_task.AITaskEntity = OpenAITaskEntity(
                config_entry, subentry, text_connection=chat_compatible or deepseek, vision=vision
            )
        elif subentry.subentry_type == "ai_task_evaluate":
            entity = OpenAIEvaluationEntity(config_entry, subentry)
        else:
            continue

        async_add_entities(
            [entity],
            config_subentry_id=subentry.subentry_id,
        )


class OpenAITaskEntity(
    ai_task.AITaskEntity,
    OpenAIBaseLLMEntity,
):
    """OpenAI AI Task entity."""

    def __init__(
        self, entry: OpenAIConfigEntry, subentry: ConfigSubentry, *,
        text_connection: bool = False, vision: bool = False
    ) -> None:
        """Initialize the entity."""
        super().__init__(entry, subentry)
        self._attr_supported_features = ai_task.AITaskEntityFeature.GENERATE_DATA
        if vision or not text_connection:
            self._attr_supported_features |= ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
        if not text_connection:
            model = self.subentry.data.get(CONF_CHAT_MODEL, RECOMMENDED_CHAT_MODEL)
            if not model.startswith(tuple(UNSUPPORTED_IMAGE_MODELS)):
                self._attr_supported_features |= ai_task.AITaskEntityFeature.GENERATE_IMAGE

    @override
    async def _async_generate_data(
        self,
        task: ai_task.GenDataTask,
        chat_log: conversation.ChatLog,
    ) -> ai_task.GenDataTaskResult:
        """Handle a generate data task."""
        await self._async_handle_chat_log(
            chat_log, task.name, task.structure, max_iterations=1000
        )

        if not isinstance(chat_log.content[-1], conversation.AssistantContent):
            raise HomeAssistantError(
                "Last content in chat log is not an AssistantContent"
            )

        text = chat_log.content[-1].content or ""

        if not task.structure:
            return ai_task.GenDataTaskResult(
                conversation_id=chat_log.conversation_id,
                data=text,
            )
        try:
            data = json_loads(text)
        except JSONDecodeError as err:
            # pylint: disable-next=home-assistant-log-and-raise
            _LOGGER.error(
                "Failed to parse JSON response: %s. Response: %s",
                err,
                text,
            )
            raise HomeAssistantError("Error with OpenAI structured response") from err

        return ai_task.GenDataTaskResult(
            conversation_id=chat_log.conversation_id,
            data=data,
        )

    @override
    async def _async_generate_image(
        self,
        task: ai_task.GenImageTask,
        chat_log: conversation.ChatLog,
    ) -> ai_task.GenImageTaskResult:
        """Handle a generate image task."""
        await self._async_handle_chat_log(chat_log, task.name, force_image=True)

        if not isinstance(chat_log.content[-1], conversation.AssistantContent):
            raise HomeAssistantError(
                "Last content in chat log is not an AssistantContent"
            )

        image_call: ImageGenerationCall | None = None
        for content in reversed(chat_log.content):
            if not isinstance(content, conversation.AssistantContent):
                break
            if isinstance(content.native, ImageGenerationCall):
                if image_call is None or image_call.result is None:
                    image_call = content.native
                else:  # Remove image data from chat log to save memory
                    content.native.result = None

        if image_call is None or image_call.result is None:
            raise HomeAssistantError("No image returned")

        image_data = base64.b64decode(image_call.result)
        image_call.result = None

        if hasattr(image_call, "output_format") and (
            output_format := image_call.output_format
        ):
            mime_type = f"image/{output_format}"
        else:
            mime_type = "image/png"

        if size := image_call.size:
            width, height = tuple(size.split("x"))
        else:
            width, height = None, None

        return ai_task.GenImageTaskResult(
            image_data=image_data,
            conversation_id=chat_log.conversation_id,
            mime_type=mime_type,
            width=int(width) if width else None,
            height=int(height) if height else None,
            model=self.subentry.data.get(CONF_IMAGE_MODEL, RECOMMENDED_IMAGE_MODEL),
            revised_prompt=image_call.revised_prompt
            if hasattr(image_call, "revised_prompt")
            else None,
        )


def _read_image_base64(path: Path) -> str:
    """Read and encode an image off the event loop."""
    return base64.b64encode(path.read_bytes()).decode("ascii")


class OpenAIEvaluationEntity(ai_task.AITaskEntity, OpenAIBaseLLMEntity):
    """OpenAI decision task entity."""

    _attr_supported_features = (
        ai_task.AITaskEntityFeature.EVALUATE
        | ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
    )

    @override
    async def _async_evaluate(
        self, task: ai_task.EvaluationTask
    ) -> ai_task.EvaluationTaskResult:
        """Evaluate questions using the Decisions API."""
        state = task.state
        state_text = state if isinstance(state, str) else json_dumps(state)
        decision_input: str | list[DecisionInputMessageParam] = state_text
        if task.attachments:
            content: list[DecisionInputPartUnionParam] = []
            if state is not None:
                content.append({"type": "input_text", "text": state_text})
            for attachment in task.attachments:
                mime_type = attachment.mime_type.partition(";")[0].strip().lower()
                if mime_type == "image/jpg":
                    mime_type = "image/jpeg"
                if mime_type not in (
                    "image/png",
                    "image/jpeg",
                    "image/webp",
                    "image/gif",
                ):
                    raise HomeAssistantError(
                        "OpenAI decisions only support JPEG, PNG, WebP, and GIF "
                        f"image attachments; received {attachment.mime_type}"
                    )
                try:
                    encoded = await self.hass.async_add_executor_job(
                        _read_image_base64, attachment.path
                    )
                except OSError as err:
                    raise HomeAssistantError(
                        "Unable to read evaluation attachment"
                    ) from err
                content.append(
                    {
                        "type": "input_image",
                        "image_url": f"data:{mime_type};base64,{encoded}",
                    }
                )
            decision_input = [{"role": "user", "content": content}]

        provider = resolve_provider_entry(self.hass, self.entry, self.subentry.data, "evaluation")
        answers = await async_evaluate_provider_questions(
            provider,
            self.subentry.data.get(CONF_CHAT_MODEL) or default_decision_model(provider),
            decision_input,
            task.questions,
        )
        return ai_task.EvaluationTaskResult(answers=answers)
