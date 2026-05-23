import ast
import re
import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


def _extract_function_body(source_text: str, fn_name: str) -> str:
    pattern = rf"def {re.escape(fn_name)}\([^\)]*\):(?P<body>.*?)(?:\n\ndef |\Z)"
    match = re.search(pattern, source_text, re.DOTALL)
    if not match:
        raise AssertionError(f"Missing function: {fn_name}")
    return match.group("body")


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
    namespace = {}
    exec(compile(mod, "<auto_update_helpers>", "exec"), namespace, namespace)
    return {name: namespace[name] for name in names}


class AutoUpdateContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()
        cls.runtime_funcs = _load_functions(
            cls.source,
            {
                "_split_version_tokens",
                "_compare_versions",
                "_normalize_update_manifest",
                "_friendly_update_error_message",
            },
        )

    def test_startup_check_uses_shared_flow(self):
        body = _extract_function_body(self.source, "run_mandatory_startup_update_check")
        self.assertIn("run_auto_update_flow(parent=None, startup=True)", body)
        self.assertNotIn("AUTO_UPDATE_FORCE_ON_STARTUP", body)

    def test_startup_check_is_not_skipped_in_source_mode(self):
        body = _extract_function_body(self.source, "run_auto_update_flow")
        self.assertNotIn("Startup update check skipped in source mode.", body)

    def test_settings_manual_check_uses_shared_flow(self):
        self.assertRegex(
            self.source,
            r"def check_updates_now\(\):\s+run_auto_update_flow\(parent=settings_window, startup=False\)",
        )

    def test_compare_versions_handles_prerelease_suffix(self):
        compare = self.runtime_funcs["_compare_versions"]
        self.assertGreater(compare("1.2.0", "1.1.9"), 0)
        self.assertEqual(compare("v1.5.0", "1.5.0"), 0)
        self.assertGreater(compare("1.0.0", "1.0.0-beta"), 0)

    def test_normalize_manifest_validates_and_normalizes(self):
        normalize = self.runtime_funcs["_normalize_update_manifest"]
        result = normalize(
            {
                "version": "v1.6.0",
                "exe_url": "https://example.com/KukiKlikker.exe",
                "sha256": "A" * 64,
                "size_bytes": "2048",
                "min_version": "v1.2.0",
                "notes_url": "https://example.com/notes",
                "release_page": "https://example.com/release",
            }
        )
        self.assertEqual("1.6.0", result["version"])
        self.assertEqual("a" * 64, result["sha256"])
        self.assertEqual(2048, result["size_bytes"])
        self.assertEqual("1.2.0", result["min_version"])

    def test_friendly_error_message_for_checksum(self):
        friendly = self.runtime_funcs["_friendly_update_error_message"]
        text = friendly("Update checksum mismatch. Download was aborted.")
        self.assertIn("integrity verification", text.lower())


if __name__ == "__main__":
    unittest.main()
