import unittest


class ModuleSmokeTests(unittest.TestCase):
    def test_core_refactor_modules_import(self):
        import dimensions  # noqa: F401
        import event_window  # noqa: F401
        import game_context  # noqa: F401
        import playfab_sync  # noqa: F401
        import save_state  # noqa: F401
        import updater  # noqa: F401


if __name__ == "__main__":
    unittest.main()
