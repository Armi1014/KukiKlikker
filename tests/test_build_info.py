import tempfile
import unittest
from pathlib import Path

from build_info import BuildInfo, load_build_info, load_changelog_sections, parse_changelog_sections


class BuildInfoTests(unittest.TestCase):
    def test_valid_manifest_and_changelog(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "build_info.json").write_text(
                (
                    "{\n"
                    '  "version": "2.1.0",\n'
                    '  "build": "2026.02.13.9",\n'
                    '  "channel": "stable",\n'
                    '  "released_at": "2026-02-13",\n'
                    '  "notes_source": "CHANGELOG.md"\n'
                    "}\n"
                ),
                encoding="utf-8",
            )
            (root / "CHANGELOG.md").write_text(
                "# Changelog\n\n## v2.1.0\n- Improved UX.\n\n## v2.0.0\n- Initial release.\n",
                encoding="utf-8",
            )

            info = load_build_info(str(root))
            self.assertEqual(info.version, "2.1.0")
            self.assertEqual(info.build, "2026.02.13.9")
            sections = load_changelog_sections(str(root), info.notes_source)
            self.assertEqual(len(sections), 2)
            self.assertEqual(sections[0][0], "v2.1.0")

    def test_missing_files_use_defaults(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            info = load_build_info(temp_dir)
            self.assertIsInstance(info, BuildInfo)
            self.assertEqual(info.version, "0.0.0")
            sections = load_changelog_sections(temp_dir, info.notes_source)
            self.assertEqual(sections, [])

    def test_malformed_json_falls_back(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "build_info.json").write_text("{ bad json", encoding="utf-8")
            info = load_build_info(str(root))
            self.assertEqual(info.version, "0.0.0")
            self.assertEqual(info.build, "local")

    def test_parse_changelog_sections_fallback(self):
        sections = parse_changelog_sections("No markdown headers here.")
        self.assertEqual(len(sections), 1)
        self.assertEqual(sections[0][0], "Notes")


if __name__ == "__main__":
    unittest.main()
