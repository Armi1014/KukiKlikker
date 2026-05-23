import ast
import math
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _load_functions(source_text: str, names: set[str]) -> dict:
    tree = ast.parse(source_text)
    selected = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            selected.append(node)
    if len(selected) != len(names):
        missing = names.difference({fn.name for fn in selected})
        raise AssertionError(f"Missing functions for test harness: {sorted(missing)}")

    mod = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(mod)
    namespace = {"math": math}
    exec(compile(mod, "<crit_chance_helpers>", "exec"), namespace, namespace)
    return {name: namespace[name] for name in names}


class CritChanceHardCapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()
        cls.runtime_funcs = _load_functions(
            cls.source,
            {"get_crit_chance_cap", "_crit_chance_effective_cap_level", "_crit_chance_level_has_effect"},
        )
        globals_map = cls.runtime_funcs["_crit_chance_effective_cap_level"].__globals__
        globals_map.update(
            {
                "CRIT_CLICK_CHANCE": 0.07,
                "CRIT_CHANCE_STEP": 0.005,
                "CRIT_CHANCE_CAP": 0.35,
                "get_upgrade_level_cap": lambda _upgrade_id: 86,
            }
        )

    def test_scaled_cap_uses_level_cap_hint(self):
        get_cap = self.runtime_funcs["get_crit_chance_cap"]
        self.assertAlmostEqual(0.35, get_cap(56), places=6)
        self.assertAlmostEqual(0.50, get_cap(86), places=6)

    def test_effective_cap_level_matches_scaled_hint(self):
        cap_level = self.runtime_funcs["_crit_chance_effective_cap_level"]()
        self.assertEqual(86, cap_level)

    def test_effective_cap_level_respects_max_hint(self):
        cap_level = self.runtime_funcs["_crit_chance_effective_cap_level"](40)
        self.assertEqual(40, cap_level)

    def test_next_level_has_no_effect_after_cap(self):
        has_effect = self.runtime_funcs["_crit_chance_level_has_effect"]
        self.assertTrue(has_effect(85))
        self.assertFalse(has_effect(86))
        self.assertFalse(has_effect(95))


if __name__ == "__main__":
    unittest.main()
