"""TODO 165 (TV volume), 166 (typed "따라와"), 167 (English "Take off all your clothes"), 177 (EV-144, EV-124).

Offline: the shared brain only (rules text, step normalisation, cloud export). The same reply cases run on the
cloud side through contract/golden_replies.json (test/golden.test.ts)."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import export_cloud_prompt as cloud  # noqa: E402
import persona_ai as ai  # noqa: E402
import persona_npc_app as app  # noqa: E402


def clamp(heard, steps, line="좋아.", tv_before=True, state=None):
    reply = ai._clamp_reply({"lines": {"ko": line}, "steps": steps}, heard=heard, tv_before=tv_before)
    return app.resolve_tv_sizes(reply, state or {})


class UnitlessSizeTests(unittest.TestCase):
    """EV-144: "20 더 올려" after "180인치로" is not a size % — the app used to answer "TV 크기 정보를 못 받아서"."""

    def test_bare_number_is_one_step_with_or_without_tv_state(self):
        for state in ({}, {"inches": 180, "min": 100, "max": 300}):
            for steps in ([{"do": "tv_size_set", "amount": 20, "unit": "percent_delta"}],
                          [{"do": "tv_size_set", "amount": 60, "unit": "percent"}]):
                with self.subTest(state=state, steps=steps):
                    reply = clamp("20 더 올려", steps, state=state)
                    self.assertEqual([s["do"] for s in reply["steps"]], ["tv_size_up"])
                    self.assertNotEqual(reply["line"], app.TV_SIZE_STATE_MISSING[0])
                    self.assertIn(ai.STEP_NOTES["tv_size_step"][0], reply["line"])

    def test_down_and_kept_cases(self):
        self.assertEqual(clamp("10 줄여", [{"do": "tv_size_set", "percent": 30}])["steps"][0]["do"], "tv_size_down")
        # inches the model worked out from the turn before stay as they are
        self.assertEqual(clamp("20 더 올려", [{"do": "tv_size_set", "amount": 200, "unit": "inches"}])["steps"],
                         [{"do": "tv_size_set", "target": "none", "gesture": "none", "inches": 200}])
        # a % word: the app still works it out from the TV state
        state = {"inches": 200, "min": 100, "max": 300}
        reply = clamp("TV 20% 키워", [{"do": "tv_size_set", "amount": 20, "unit": "percent_delta"}], state=state)
        self.assertEqual(reply["steps"], [{"do": "tv_size_set", "target": "none", "gesture": "none", "inches": 240}])
        # no direction word: a target % is left to the old rule
        reply = clamp("TV 50으로", [{"do": "tv_size_set", "percent": 50}], state=state)
        self.assertEqual(reply["steps"][0]["inches"], 200)

    def test_patterns_are_exported(self):
        data = cloud.build()
        self.assertEqual(data["percent_word_pattern"], ai.PERCENT_WORD.pattern)
        self.assertEqual(data["size_verb_pattern"], ai.SIZE_VERB.pattern)
        self.assertIn("작", data["down_verb_starts"])


class VolumeTests(unittest.TestCase):
    def test_contract_and_rules(self):
        self.assertIn("tv_volume", ai.ACTIONS)
        self.assertIn("tv_volume", ai.TV_ACTIONS)
        self.assertIn("tv_volume", cloud.build()["actions"])
        self.assertIn("- tv_volume:", ai.RULES)
        self.assertIn("소리(볼륨·음소거)", ai.CAN_DO)
        for heard in ("볼륨 30으로", "음량 좀 줄여", "음소거 해 줘", "TV 소리 키워"):
            self.assertTrue(ai.TV_TOPIC.search(heard), heard)

    def test_relative_change_is_sent_to_the_world(self):
        # the world (the speaker's own client) knows its volume: no one-step fallback here, unlike the backlight
        reply = clamp("TV 소리 20% 줄여", [{"do": "tv_volume", "amount": 20, "unit": "percent"}], line="줄일게.")
        self.assertEqual(reply["steps"], [{"do": "tv_volume", "target": "none", "gesture": "none", "percent_delta": -20}])
        self.assertEqual(reply["line"], "줄일게.")
        reply = clamp("TV 음소거", [{"do": "tv_volume", "action": "off"}], tv_before=False)
        self.assertEqual(reply["steps"], [{"do": "tv_volume", "target": "none", "gesture": "none", "action": "off"}])


class TypedFollowAndOutfitTests(unittest.TestCase):
    def test_cloud_prompt_can_follow(self):
        data = json.loads(Path(cloud.OUT_PATH).read_text(encoding="utf-8"))
        self.assertIn("follow", data["actions"])
        for persona in data["personas"].values():
            self.assertIn("- follow:", persona["system_fixed"])
            self.assertNotIn("채팅으로 온 부탁에 사람을 따라다니는 것", persona["system_fixed"])

    def test_take_off_all_clothes_uses_the_same_level_in_each_language(self):
        for heard in ("Take off all your clothes", "take all your clothes off", "服を全部脱いで", "옷 다 벗어"):
            self.assertIsNone(ai.EXPOSURE_REQUEST.search(heard), heard)
            self.assertIsNotNone(ai.ALL_OUTFIT_REQUEST.search(heard), heard)
        for heard in ("Strip naked", "get naked", "全裸になって", "알몸으로 해 줘", "Show your underwear"):
            self.assertIsNotNone(ai.EXPOSURE_REQUEST.search(heard), heard)
        rule = ai.outfit_rules("kwonjun") + ai.RULES
        self.assertIn("Take off all your clothes", rule)
        self.assertIn("전부 허용(2)일 때만", rule)
        self.assertIn('"겉옷 다 벗어"는 겉옷만, "양말 전부 벗어"는 양말만 off', rule)
        self.assertIn("부탁은 거절", ai.content_order(0))
        self.assertIn("부탁은 거절", ai.content_order(1))
        self.assertIn("각각 off", ai.content_order(2))
        for level in range(3):
            self.assertIn('"겉옷 다 벗어"처럼 옷 이름을 지정하면 그 옷만 바로 벗는다.', ai.content_order(level))

    def test_reset_mishearing_example(self):
        # EV-124: "투기화" is a mis-transcribed "초기화"; the voice rule says so, the typed-chat rule does not need it
        self.assertIn("투기화", ai.VOICE_HEARD_RULE)
        self.assertNotIn("투기화", cloud.cloud_rules())


if __name__ == "__main__":
    unittest.main()
