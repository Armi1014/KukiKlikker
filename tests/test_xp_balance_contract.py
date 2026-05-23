import ast
import math
import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _function_body(source_text: str, fn_name: str) -> str:
    match = re.search(rf"def {re.escape(fn_name)}\([^\)]*\):(?P<body>.*?)(?:\n\ndef |\Z)", source_text, re.DOTALL)
    if not match:
        raise AssertionError(f"Missing function: {fn_name}")
    return match.group("body")


def _function_source(source_text: str, fn_name: str) -> str:
    match = re.search(rf"(def {re.escape(fn_name)}\([^\)]*\):.*?)(?:\n\ndef |\Z)", source_text, re.DOTALL)
    if not match:
        raise AssertionError(f"Missing function: {fn_name}")
    return match.group(1)


def _module_numeric_constants(source_text: str) -> dict:
    tree = ast.parse(source_text)
    constants = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        try:
            value = ast.literal_eval(node.value)
        except Exception:
            continue
        if isinstance(value, (int, float)):
            constants[node.targets[0].id] = value
    return constants


class XpBalanceContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()
        cls.constants = _module_numeric_constants(cls.source)

    def test_click_xp_is_throttled(self):
        self.assertIn("CLICK_XP_SOURCE_SCALAR", self.constants)
        self.assertLessEqual(float(self.constants["CLICK_XP_SOURCE_SCALAR"]), 0.30)
        body = _function_body(self.source, "increment_clicks")
        self.assertIn("CLICK_XP_SOURCE_SCALAR", body)
        self.assertIn("if xp_gain > 0:", body)

    def test_quest_rewards_are_buffed_for_meta_progression(self):
        self.assertGreaterEqual(float(self.constants.get("QUEST_REWARD_BUFF_MULTIPLIER", 0.0)), 4.0)
        self.assertGreaterEqual(int(self.constants.get("QUEST_REWARD_BASE_FLAT_XP", 0)), 200)
        self.assertGreaterEqual(float(self.constants.get("QUEST_REWARD_TARGET_BONUS_EXP", 0.0)), 0.22)
        self.assertGreaterEqual(int(self.constants.get("QUEST_REWARD_MAX_XP", 0)), 25_000_000)

    def test_level_curve_is_softened_for_level_100(self):
        fn_source = _function_source(self.source, "calculate_xp_for_level")
        namespace = {}
        exec(fn_source, namespace)
        xp_for_level = namespace["calculate_xp_for_level"]
        self.assertLess(xp_for_level(100), 1_500_000)
        self.assertLess(sum(xp_for_level(i) for i in range(1, 101)), 15_000_000)

    def test_dynamic_quest_rewards_remain_high_even_at_early_targets(self):
        fn_source = _function_source(self.source, "_dynamic_quest_xp_reward")
        namespace = {"math": math}
        for key in (
            "QUEST_REWARD_BUFF_MULTIPLIER",
            "QUEST_REWARD_BASE_FLAT_XP",
            "QUEST_REWARD_TARGET_BONUS_EXP",
            "QUEST_REWARD_MAX_XP",
        ):
            namespace[key] = self.constants[key]
        exec(fn_source, namespace)
        dynamic_reward = namespace["_dynamic_quest_xp_reward"]
        self.assertGreaterEqual(dynamic_reward("level", 10, 120, 0), 900)


if __name__ == "__main__":
    unittest.main()
