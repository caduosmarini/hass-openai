"""Shared OpenAI Decisions API evaluation."""

import re
from collections.abc import Mapping

import openai
from homeassistant.components import ai_task
from homeassistant.const import CONF_NAME
from homeassistant.exceptions import HomeAssistantError
from openai.types.decision_create_params import Question
from openai.types.decision_input_message_param import DecisionInputMessageParam

from .const import CONF_DECISION_CHOICES, CONF_ORIGIN_TEXT

MAX_DECISIONS_QUESTIONS = 400


def conversation_questions(
    rows: list[dict[str, str]],
) -> dict[str, ai_task.EvaluationQuestion]:
    """Convert configured rows to questions usable by the Decisions API."""
    questions: dict[str, ai_task.EvaluationQuestion] = {}
    if not 1 <= len(rows) <= MAX_DECISIONS_QUESTIONS:
        raise ValueError(f"Expected between 1 and {MAX_DECISIONS_QUESTIONS} questions")

    for row in rows:
        name = row.get(CONF_NAME, "").strip()
        instructions = row.get(CONF_ORIGIN_TEXT, "").strip()
        if (
            not re.fullmatch(r"[a-z][a-z0-9_]*", name)
            or hasattr(dict, name)
            or name in questions
            or not instructions
        ):
            raise ValueError("Expected a unique variable name and a question")

        choices: dict[str, str] = {}
        for line in row.get(CONF_DECISION_CHOICES, "").splitlines():
            if not line.strip():
                continue
            value, _, description = (part.strip() for part in line.partition(":"))
            if (
                not re.fullmatch(r"[a-z][a-z0-9_]*", value)
                or not description
                or value in choices
            ):
                raise ValueError("Expected unique choices as name: description")
            choices[value] = description

        if len(choices) == 1:
            raise ValueError("Expected at least two choices")
        if choices:
            questions[name] = {
                "type": "choice",
                "instructions": instructions,
                "criteria": choices,
            }
        else:
            questions[name] = {"type": "noul", "instructions": instructions}

    return questions


async def async_evaluate_questions(
    client: openai.AsyncOpenAI,
    model: str,
    decision_input: str | list[DecisionInputMessageParam],
    evaluation_questions: Mapping[str, ai_task.EvaluationQuestion],
    *,
    skip_refusals: bool = False,
) -> dict[str, ai_task.EvaluationAnswer]:
    """Send a batch of evaluation questions and return the answers."""
    questions: list[Question] = []
    for question_id, question in evaluation_questions.items():
        if question["type"] == "noul":
            questions.append(
                {
                    "type": "predicate",
                    "name": question_id,
                    "instructions": question["instructions"],
                }
            )
        elif question["type"] == "choice":
            questions.append(
                {
                    "type": "choice",
                    "name": question_id,
                    "instructions": question["instructions"],
                    "choices": [
                        {"value": option, "description": description}
                        for option, description in question["criteria"].items()
                    ],
                }
            )
        else:
            questions.append(
                {
                    "type": "score",
                    "name": question_id,
                    "instructions": question["instructions"],
                    "levels": [
                        {"label": str(index), "description": description}
                        for index, description in enumerate(question["criteria"])
                    ],
                }
            )

    try:
        response = await client.decisions.create(
            model=model, input=decision_input, questions=questions
        )
    except openai.OpenAIError as err:
        raise HomeAssistantError(f"Error evaluating OpenAI task: {err}") from err

    response_answers = getattr(response, "answers", None)
    if not isinstance(response_answers, list):
        raise HomeAssistantError("OpenAI returned an invalid evaluation response")

    answers: dict[str, ai_task.EvaluationAnswer] = {}
    for answer in response_answers:
        if skip_refusals and answer.type == "refusal":
            continue
        if answer.name is None:
            raise HomeAssistantError("OpenAI returned an unnamed answer")
        question_id = answer.name
        if question_id not in evaluation_questions or question_id in answers:
            raise HomeAssistantError("OpenAI returned an unexpected question name")
        if answer.type == "refusal":
            raise HomeAssistantError(
                f"OpenAI refused evaluation question {question_id}"
            )
        if answer.type == "predicate":
            answers[question_id] = ai_task.NoulAnswer(noul=answer.probability)
        elif answer.type == "choice":
            if not isinstance(answer.choice, str) or any(
                not isinstance(option.value, str) for option in answer.probabilities
            ):
                raise HomeAssistantError("OpenAI returned an invalid choice")
            probabilities = {
                str(option.value): option.probability for option in answer.probabilities
            }
            if len(probabilities) != len(answer.probabilities):
                raise HomeAssistantError(
                    "OpenAI returned duplicate choice probabilities"
                )
            answers[question_id] = ai_task.ChoiceAnswer(
                choice=answer.choice, probabilities=probabilities
            )
        elif answer.type == "score":
            levels = sorted(answer.probabilities, key=lambda level: level.value)
            if [level.value for level in levels] != list(range(len(levels))):
                raise HomeAssistantError("OpenAI returned invalid score levels")
            answers[question_id] = ai_task.ScoreAnswer(
                score=answer.score,
                probabilities=[level.probability for level in levels],
            )
        else:
            raise HomeAssistantError("OpenAI returned an unsupported answer type")
    return answers
