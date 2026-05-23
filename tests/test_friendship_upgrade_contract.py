import ast
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _load_function(source_text: str, function_name: str):
    tree = ast.parse(source_text)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == function_name:
            mod = ast.Module(body=[node], type_ignores=[])
            ast.fix_missing_locations(mod)
            namespace = {}
            exec(compile(mod, "<friendship_upgrade_contract>", "exec"), namespace, namespace)
            return namespace
    raise AssertionError(f"Missing function for test harness: {function_name}")


class FriendshipUpgradeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runtime = _load_function(_main_source(), "get_merchant_win_chance")
        cls.runtime = runtime

    def _chance_with_level(self, level: int) -> float:
        runtime = self.runtime
        runtime["MERCHANT_WIN_CHANCE"] = 0.47
        runtime["PRESTIGE_SHOP_UPGRADES"] = {
            "friendship_upgrade": {
                "step": 0.01,
                "max_chance": 0.55,
            }
        }
        runtime["get_prestige_shop_level"] = lambda _upgrade_id: int(level)
        return float(runtime["get_merchant_win_chance"]())

    def test_friendship_upgrade_starts_at_base_win_rate(self):
        self.assertAlmostEqual(0.47, self._chance_with_level(0), places=8)

    def test_friendship_upgrade_adds_one_percentage_point_per_level(self):
        self.assertAlmostEqual(0.50, self._chance_with_level(3), places=8)

    def test_friendship_upgrade_caps_merchant_win_rate_at_55_percent(self):
        self.assertAlmostEqual(0.55, self._chance_with_level(99), places=8)


if __name__ == "__main__":
    unittest.main()
