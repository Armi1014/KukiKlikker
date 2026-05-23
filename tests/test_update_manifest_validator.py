import importlib.util
import unittest
from pathlib import Path


def _load_validator_module():
    root = Path(__file__).resolve().parents[1]
    module_path = root / "scripts" / "validate_update_manifest.py"
    spec = importlib.util.spec_from_file_location("validate_update_manifest", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load validate_update_manifest module.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UpdateManifestValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.validator = _load_validator_module()

    def test_accepts_valid_manifest_payload(self):
        payload = {
            "version": "v1.5.6",
            "exe_url": "https://example.com/KukiKlikker.exe",
            "sha256": "A" * 64,
            "size_bytes": 12345,
        }
        normalized = self.validator.validate_manifest_payload(payload)
        self.assertEqual("1.5.6", normalized["version"])
        self.assertEqual("https://example.com/KukiKlikker.exe", normalized["exe_url"])
        self.assertEqual("a" * 64, normalized["sha256"])
        self.assertEqual(12345, normalized["size_bytes"])

    def test_rejects_empty_exe_url(self):
        payload = {
            "version": "1.5.6",
            "exe_url": "",
            "sha256": "a" * 64,
            "size_bytes": 10,
        }
        with self.assertRaises(ValueError):
            self.validator.validate_manifest_payload(payload)

    def test_rejects_invalid_sha256(self):
        payload = {
            "version": "1.5.6",
            "exe_url": "https://example.com/KukiKlikker.exe",
            "sha256": "abc123",
            "size_bytes": 10,
        }
        with self.assertRaises(ValueError):
            self.validator.validate_manifest_payload(payload)

    def test_rejects_non_positive_size(self):
        payload = {
            "version": "1.5.6",
            "exe_url": "https://example.com/KukiKlikker.exe",
            "sha256": "a" * 64,
            "size_bytes": 0,
        }
        with self.assertRaises(ValueError):
            self.validator.validate_manifest_payload(payload)


if __name__ == "__main__":
    unittest.main()
