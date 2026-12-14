"""Regression coverage for control boundaries and guarded tool dispatch."""

from collections.abc import Iterable
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import DATA_EXPOSED_ENTITIES
from homeassistant.const import CONF_LLM_HASS_API
from homeassistant.core import Context, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm

from custom_components.hass_openai import control_policy
from custom_components.hass_openai.const import (
    CONF_DECISIONS_ENABLED,
    CONF_EXPANDED_DECISIONS,
    CONF_ORIGIN_CONTROL_POLICY,
    CONF_PRELOAD_ASSIST_ENTITIES,
)
from custom_components.hass_openai.conversation import OpenAIConversationEntity
from custom_components.hass_openai.control_policy import (
    ControlPermittedTarget,
    ListPermittedTargets,
    OriginControlPolicy,
    ScopedControlAPI,
    TargetRule,
)
from custom_components.hass_openai.conversation_shortcuts import async_execute_shortcut
from custom_components.hass_openai.decision_routes import async_execute_decision_route
from custom_components.hass_openai.speaker_recognition import SpeakerRecognition


def rule(mode="allow", *, entities=(), devices=(), areas=()):
    return TargetRule(mode, frozenset(entities), frozenset(devices), frozenset(areas))


class ControlPolicyTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.states = {}
        self.entries = {}
        self.devices = {}
        self.device_areas = {"speaker": "kitchen", "kitchen_device": "kitchen"}
        self.services = SimpleNamespace(has_service=lambda *_: True, async_call=AsyncMock())
        self.exposed = set()
        self.hass = SimpleNamespace(
            auth=SimpleNamespace(async_get_user=AsyncMock()),
            config=SimpleNamespace(language="pt-BR"),
            data={
                DATA_EXPOSED_ENTITIES: SimpleNamespace(
                    async_get_should_expose=lambda _, entity_id: entity_id in self.exposed
                )
            },
            states=SimpleNamespace(get=self.states.get, async_all=self._all_states),
            services=self.services,
        )
        entry_registry = SimpleNamespace(async_get=self.entries.get)
        device_registry = SimpleNamespace(async_get=self.devices.get)
        area_registry = SimpleNamespace(async_get_area=lambda key: SimpleNamespace(name=key))
        self.enterContext(patch.object(control_policy.er, "async_get", return_value=entry_registry))
        self.enterContext(patch.object(control_policy.dr, "async_get", return_value=device_registry))
        self.enterContext(patch.object(control_policy.ar, "async_get", return_value=area_registry))
        self.enterContext(patch.object(
            control_policy, "async_origin_area_id", side_effect=lambda _, key: self.device_areas.get(key)
        ))
        self.add("light.counter", device="kitchen_device")
        self.add("light.hall", area="hall", device="kitchen_device")
        self.add("light.second", area="kitchen")
        self.context = llm.LLMContext(
            platform="hass_openai", context=Context(), language="pt-BR",
            assistant="conversation", device_id="speaker",
        )

    def _all_states(self, domains: Iterable[str]):
        return [state for state in self.states.values() if state.domain in domains]

    def add(self, entity_id, *, area=None, device=None, platform="mqtt", attributes=None):
        self.states[entity_id] = State(entity_id, "off", attributes)
        self.entries[entity_id] = SimpleNamespace(
            area_id=area, device_id=device, platform=platform, disabled=False,
            entity_category=None, aliases=set(),
        )
        self.exposed.add(entity_id)

    async def execute(self, policy, entity_id, operation="turn_on", **extra):
        tool = ControlPermittedTarget(policy)
        return await tool.async_call(
            self.hass, llm.ToolInput(tool.name, {
                "entity_id": entity_id, "operation": operation, **extra
            }), self.context
        )

    async def test_opt_in_and_origin_match(self):
        settings = {CONF_ORIGIN_CONTROL_POLICY: {"enabled": False, "rules": [
            {"source_devices": ["one"], "mode": "deny", "areas": ["hall"]},
            {"source_areas": ["kitchen"], "mode": "allow", "areas": ["kitchen"]},
        ]}}
        self.assertIsNone(OriginControlPolicy.for_origin(self.hass, settings, "speaker"))
        settings[CONF_ORIGIN_CONTROL_POLICY]["enabled"] = True
        self.assertIsNone(OriginControlPolicy.for_origin(self.hass, settings, "other"))
        self.assertIsNone(OriginControlPolicy.for_origin(self.hass, settings, None))
        policy = OriginControlPolicy.for_origin(self.hass, settings, "speaker")
        self.assertTrue(policy.allows_direct(self.hass, "light.counter"))
        self.assertFalse(policy.allows_direct(self.hass, "light.hall"))
        denied = OriginControlPolicy.for_origin(self.hass, settings, "one")
        self.assertFalse(denied.allows_direct(self.hass, "light.hall"))
        self.assertTrue(denied.allows_direct(self.hass, "light.counter"))

    async def test_service_check_deny_precedence_and_allow_intersection(self):
        policy = OriginControlPolicy((
            rule(areas=["kitchen"]), rule(entities=["light.counter", "light.second"]),
            rule("deny", entities=["light.second"]),
        ))
        await self.execute(policy, "light.counter", "set_brightness", value=35)
        self.services.async_call.assert_awaited_once_with(
            "light", "turn_on", {"entity_id": ["light.counter"], "brightness_pct": 35},
            blocking=True, context=self.context.context,
        )
        for entity_id in ("light.second", "light.hall", "light.*", "all", "light.missing"):
            with self.subTest(entity_id=entity_id), self.assertRaises(HomeAssistantError):
                await self.execute(policy, entity_id)
        with self.assertRaises(HomeAssistantError):
            await self.execute(policy, "light.counter", "set_brightness", value=200)
        with self.assertRaises(HomeAssistantError):
            await self.execute(OriginControlPolicy((rule(),)), "light.counter")
        self.assertEqual(self.services.async_call.await_count, 1)

    async def test_voice_destinations_belong_to_one_rule_and_keep_blocks(self):
        self.add("cover.curtain", area="hall", attributes={"device_class": "curtain"})
        self.add("cover.gate", area="hall", attributes={"device_class": "gate"})
        self.add("switch.relay", area="hall")
        settings = {CONF_ORIGIN_CONTROL_POLICY: {"enabled": True, "rules": [{
            "name": "Recepção",
            "source_devices": ["speaker"],
            "mode": "allow",
            "areas": ["kitchen"],
            "speaker_exceptions": [{
                "speaker_id": "cadu", "speaker_source": "server-1", "areas": ["hall"],
            }],
        }]}}
        rules = settings[CONF_ORIGIN_CONTROL_POLICY]["rules"]
        known = SpeakerRecognition("liga a luz", "cadu", "Cadu", speaker_source="server-1")
        for speaker in (None, SpeakerRecognition("liga a luz", "cadu", "Cadu", speaker_source="server-2")):
            policy = OriginControlPolicy.for_origin(self.hass, settings, "speaker", speaker)
            self.assertTrue(policy.allows_direct(self.hass, "light.counter"))
            self.assertFalse(policy.allows_direct(self.hass, "light.hall"))
            self.assertFalse(policy.speaker_rule_names)

        policy = OriginControlPolicy.for_origin(self.hass, settings, "speaker", known)
        self.assertEqual(policy.speaker_rule_names, ("Recepção",))
        self.assertTrue(policy.allows_direct(self.hass, "light.hall"))
        self.assertTrue(policy.allows_direct(self.hass, "cover.curtain"))
        self.assertFalse(policy.allows_direct(self.hass, "cover.gate"))
        self.assertFalse(policy.allows_direct(self.hass, "switch.relay"))
        self.exposed.remove("light.hall")
        with self.assertRaises(HomeAssistantError):
            await self.execute(policy, "light.hall")
        rules.append({"source_devices": ["speaker"], "mode": "allow", "areas": ["kitchen"]})
        self.assertFalse(OriginControlPolicy.for_origin(
            self.hass, settings, "speaker", known,
        ).allows_direct(self.hass, "light.hall"))
        rules[-1].update(mode="deny", areas=["hall"])
        self.assertFalse(OriginControlPolicy.for_origin(
            self.hass, settings, "speaker", known,
        ).allows_direct(self.hass, "light.hall"))

    async def test_native_group_checked_before_dispatch(self):
        self.add("light.group", area="kitchen", platform="group",
                 attributes={"entity_id": ["light.counter", "light.hall"]})
        policy = OriginControlPolicy((rule(areas=["kitchen"]),))
        with self.assertRaises(HomeAssistantError):
            await self.execute(policy, "light.group")
        self.services.async_call.assert_not_awaited()
        self.states["light.group"] = State(
            "light.group", "off", {"entity_id": ["light.counter", "light.second"]}
        )
        await self.execute(policy, "light.group")
        self.assertEqual(self.services.async_call.await_args.args[2]["entity_id"],
                         ["light.counter", "light.second"])
        self.states["light.group"] = State("light.group", "off", {"entity_id": ["light.group"]})
        with self.assertRaises(HomeAssistantError):
            await self.execute(policy, "light.group")

    async def test_no_opaque_actions_or_unrestricted_tools(self):
        policy = OriginControlPolicy((rule("deny", areas=["hall"]),))
        self.add("switch.virtual", area="kitchen", platform="template")
        self.add("media_player.group", area="kitchen", platform="music_assistant")
        self.add("scene.party", area="kitchen", platform="homeassistant")
        self.add("script.party", area="kitchen", platform="script")
        self.devices["zigbee_group"] = SimpleNamespace(model="Group")
        self.add("light.zigbee_group", area="kitchen", device="zigbee_group")
        for entity_id in (
            "switch.virtual", "media_player.group", "scene.party", "script.party", "light.zigbee_group",
        ):
            with self.subTest(entity_id=entity_id), self.assertRaises(HomeAssistantError):
                await self.execute(policy, entity_id)
        api = ScopedControlAPI(self.hass, policy, True)
        instance = await api.async_get_api_instance(self.context)
        self.assertEqual({tool.name for tool in instance.tools},
                         {"ListPermittedTargets", "ControlPermittedTarget"})
        disabled = await ScopedControlAPI(self.hass, policy, False).async_get_api_instance(self.context)
        self.assertFalse(disabled.tools)
        self.services.async_call.assert_not_awaited()

    async def test_main_conversation_uses_fresh_scoped_api_only_for_matched_origin(self):
        policy_settings = {
            "enabled": True, "rules": [
                {"mode": "allow", "source_devices": ["speaker"], "areas": ["kitchen"]},
            ],
        }
        options = {
            CONF_ORIGIN_CONTROL_POLICY: policy_settings,
            CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
        }
        agent = SimpleNamespace(
            hass=self.hass, subentry=SimpleNamespace(data=options, subentry_id="agent"), entry=None,
            _async_handle_chat_log=AsyncMock(),
        )
        user_input = SimpleNamespace(
            text="liga a luz", device_id="speaker", satellite_id=None, extra_system_prompt=None,
            as_llm_context=lambda _: self.context,
        )
        chat_log = SimpleNamespace(
            hass=self.hass, content=[SimpleNamespace(content="normal prompt")], llm_api=object(),
            async_provide_llm_data=AsyncMock(),
        )
        with (
            patch("custom_components.hass_openai.conversation.async_voice_conversation_instructions",
                  return_value=""),
            patch("custom_components.hass_openai.conversation.conversation.async_get_result_from_chat_log"),
        ):
            await OpenAIConversationEntity._async_process_message(agent, user_input, chat_log)
            first_api = chat_log.async_provide_llm_data.await_args.args[1]
            self.assertIsInstance(first_api, ScopedControlAPI)
            self.assertIsNone(chat_log.llm_api)

            policy_settings["rules"][0]["areas"] = ["hall"]
            chat_log.llm_api = await first_api.async_get_api_instance(self.context)
            await OpenAIConversationEntity._async_process_message(agent, user_input, chat_log)
            updated_api = chat_log.async_provide_llm_data.await_args.args[1]
            self.assertTrue(updated_api.policy.allows_direct(self.hass, "light.hall"))
            self.assertFalse(updated_api.policy.allows_direct(self.hass, "light.counter"))
            self.assertIsNone(chat_log.llm_api)

            user_input.device_id = "other"
            self.context.device_id = "other"
            await OpenAIConversationEntity._async_process_message(agent, user_input, chat_log)
            self.assertEqual(chat_log.async_provide_llm_data.await_args.args[1], [llm.LLM_API_ASSIST])

    async def test_existing_exposure_and_user_permissions_are_still_required(self):
        policy = OriginControlPolicy((rule(areas=["kitchen"]),))
        self.exposed.remove("light.second")
        with self.assertRaises(HomeAssistantError):
            await self.execute(policy, "light.second")
        self.context.context = Context(user_id="user")
        self.hass.auth.async_get_user.return_value = SimpleNamespace(
            is_active=True, permissions=SimpleNamespace(check_entity=lambda *_: False)
        )
        with self.assertRaises(HomeAssistantError):
            await self.execute(policy, "light.counter")
        tool = ListPermittedTargets(policy)
        result = await tool.async_call(self.hass, llm.ToolInput(tool.name, {}), self.context)
        self.assertEqual(result.data["entities"], [])
        self.services.async_call.assert_not_awaited()

    async def test_expanded_decisions_and_conversation_share_system_context(self):
        text = "liga a luz"
        options = {
            CONF_LLM_HASS_API: [llm.LLM_API_ASSIST],
            CONF_PRELOAD_ASSIST_ENTITIES: True,
            CONF_EXPANDED_DECISIONS: {CONF_DECISIONS_ENABLED: True},
        }
        agent = SimpleNamespace(
            hass=self.hass, subentry=SimpleNamespace(data=options, subentry_id="agent"), entry=None,
            _render_instructions=lambda *_: "Rendered Jinja",
            _async_get_decision_answers=AsyncMock(),
            _async_expanded_route=AsyncMock(return_value=None),
            _async_handle_chat_log=AsyncMock(),
        )
        user_input = SimpleNamespace(
            text=text, device_id="speaker", satellite_id=None, extra_system_prompt="Extra context",
            as_llm_context=lambda _: self.context,
        )
        chat_log = SimpleNamespace(hass=self.hass, conversation_id="test", content=[
            conversation.SystemContent(content=""),
            conversation.UserContent(content="A pergunta anterior"),
            conversation.UserContent(content=text),
        ], llm_api=None)

        async def provide_context(context, api, template, extra):
            chat_log.content[0] = conversation.SystemContent(
                content=f"{template}\nNative Assist context\n{extra}",
            )
            chat_log.llm_api = SimpleNamespace(api_prompt="Native Assist context", tools=[])

        chat_log.async_provide_llm_data = provide_context
        with (
            patch("custom_components.hass_openai.conversation.async_voice_conversation_instructions",
                  return_value="Origin voice context"),
            patch("custom_components.hass_openai.conversation.async_assist_snapshot",
                  return_value="Preloaded Assist inventory"),
            patch("custom_components.hass_openai.conversation.conversation.async_get_result_from_chat_log"),
        ):
            await OpenAIConversationEntity._async_process_message(agent, user_input, chat_log)

        decisions = agent._async_expanded_route.await_args
        model = agent._async_handle_chat_log.await_args.kwargs
        self.assertEqual(decisions.args[5], model["system_prompt"])
        self.assertEqual(decisions.args[6], model["origin_instructions"])
        for expected in ("Rendered Jinja", "Native Assist context", "Extra context", "Preloaded Assist inventory"):
            self.assertIn(expected, model["system_prompt"])
        self.assertEqual([item["content"] for item in decisions.kwargs["history"]], ["A pergunta anterior"])

    async def test_decision_scripts_and_scene_shortcuts_are_refused(self):
        policy = OriginControlPolicy((rule("deny", areas=["hall"]),))
        user_input = SimpleNamespace(language="pt-BR", context=Context())
        decision = SimpleNamespace(action="script", entity_id="script.test")
        scene = SimpleNamespace(kind="scene", entity_id="input_select.test")
        for handler, candidate in (
            (async_execute_decision_route, decision),
            (async_execute_shortcut, scene),
        ):
            result = await handler(self.hass, user_input, candidate, control_policy=policy)
            self.assertIsNotNone(result.error_code)
        self.services.async_call.assert_not_awaited()
