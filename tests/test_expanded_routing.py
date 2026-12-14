"""Regression coverage for ambiguous light targets in expanded Decisions."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from homeassistant.components.ai_task import ChoiceAnswer

from custom_components.hass_openai import expanded_routing
from custom_components.hass_openai.expanded_actions import ExpandedAction
from custom_components.hass_openai.routing_choices import FALLBACK_CHOICE, TRIAGE_QUESTION


class ExpandedLightRoutingTest(IsolatedAsyncioTestCase):
    async def test_routes_single_light_only_with_a_clear_lead(self):
        local = ExpandedAction(
            "local", "light", "turn_off", "light.local", "Luz da sala do Cadu",
            "sala_cadu", "Sala do Cadu", origin_match=True,
        )
        unassigned = ExpandedAction(
            "unassigned", "light", "turn_off", "light.unassigned", "Luz outra",
            None, None,
        )
        cases = (
            ("clear", "desliga luz", "action_1", {"action_1": 0.87, "action_2": 0.02}, local),
            ("minimum lead", "desliga luz", "action_1", {"action_1": 0.58, "action_2": 0.33}, local),
            ("close", "desliga luz", "action_1", {"action_1": 0.60, "action_2": 0.40}, None),
            ("missing score", "desliga luz", "action_1", {"action_1": 0.87}, None),
            ("plural", "desliga todas as luzes", "action_1", {"action_1": 0.87, "action_2": 0.02}, None),
            ("ask", "desliga luz", "need_clarification", {
                "action_1": 0.35, "action_2": 0.05, "need_clarification": 0.60,
            }, None),
            ("close to ask", "desliga luz", "action_1", {
                "action_1": 0.60, "action_2": 0.02, "need_clarification": 0.38,
            }, None),
        )

        for label, request, choice, scores, expected in cases:
            with self.subTest(label=label):
                async def evaluate(_, questions):
                    if TRIAGE_QUESTION in questions:
                        return {TRIAGE_QUESTION: ChoiceAnswer(
                            choice="light", probabilities={"light": 0.66, FALLBACK_CHOICE: 0.34},
                        )}
                    question = next(iter(questions))
                    return {question: ChoiceAnswer(choice=choice, probabilities={
                        "need_clarification": 0.05, FALLBACK_CHOICE: 0.06, **scores,
                    })}

                result = await expanded_routing.async_route_expanded(
                    request, (), (), (local, unassigned), evaluate,
                    prompt="", origin="", triage_min_probability=0.51, min_probability=0.51,
                )
                self.assertEqual(result.calls, 2)
                self.assertEqual(result.action, expected)
                self.assertEqual(result.probability, scores[choice] if expected else None)

    async def test_does_not_compare_targets_scored_in_separate_questions(self):
        actions = tuple(
            ExpandedAction(name, "light", "turn_off", f"light.{name}", name, None, None)
            for name in ("first", "second")
        )

        async def evaluate(_, questions):
            if TRIAGE_QUESTION in questions:
                return {TRIAGE_QUESTION: ChoiceAnswer(choice="light", probabilities={"light": 0.66})}
            first, second = questions
            return {
                first: ChoiceAnswer(choice="action_1", probabilities={"action_1": 0.87}),
                second: ChoiceAnswer(choice=FALLBACK_CHOICE, probabilities={
                    "action_2": 0.02, FALLBACK_CHOICE: 0.98,
                }),
            }

        with patch.object(expanded_routing, "_MAX_OPTIONS", 1):
            result = await expanded_routing.async_route_expanded(
                "desliga luz", (), (), actions, evaluate,
                prompt="", origin="", triage_min_probability=0.51, min_probability=0.51,
            )

        self.assertIsNone(result.action)
