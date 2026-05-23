import unittest
from pathlib import Path


def _main_source() -> str:
    main_path = Path(__file__).resolve().parents[1] / "main.py"
    return main_path.read_text(encoding="utf-8-sig")


class UiPolishContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = _main_source()

    def test_quick_action_labels_and_hint_are_clear(self):
        self.assertIn("QUICK_ACTION_HINT_TEXT = \"Shortcuts: Ctrl+S Save | Ctrl+, Settings | Ctrl+L Leaderboard | Esc Close Dialog\"", self.source)
        self.assertIn('event_button = tk.Button(actions_row_2, text="Events"', self.source)
        self.assertIn('dimensions_button = tk.Button(actions_row_2, text="Dimensions"', self.source)
        self.assertIn('prestige_button = tk.Button(prestige_frame, text="Prestige"', self.source)

    def test_global_keyboard_shortcuts_are_bound(self):
        self.assertIn('root.bind_all("<Control-s>", _handle_shortcut_save, add="+")', self.source)
        self.assertIn('root.bind_all("<Control-comma>", _handle_shortcut_open_settings, add="+")', self.source)
        self.assertIn('root.bind_all("<Control-l>", _handle_shortcut_open_leaderboard, add="+")', self.source)
        self.assertIn('root.bind_all("<F6>", _handle_shortcut_focus_cookie, add="+")', self.source)
        self.assertIn('root.bind_all("<F7>", _handle_shortcut_toggle_compact_ui, add="+")', self.source)
        self.assertIn('root.bind_all("<F8>", _handle_shortcut_toggle_shop_sidebar, add="+")', self.source)

    def test_compact_ui_toggle_contract(self):
        self.assertIn("def set_compact_ui_enabled(enabled, persist=False, announce=False):", self.source)
        self.assertIn("def toggle_compact_ui(persist=False, announce=False):", self.source)
        self.assertIn("Compact UI (show more background)", self.source)
        self.assertIn("activity_ticker_row = tk.Frame(notifications_frame", self.source)
        self.assertIn("activity_ticker_toggle_button = tk.Button(", self.source)
        self.assertIn("text=(\"Collapse\" if compact_activity_expanded else \"Expand\")", self.source)

    def test_shop_sidebar_toggle_contract(self):
        self.assertIn("SHOP_SIDEBAR_EXPANDED_WIDTH = 320", self.source)
        self.assertIn("SHOP_SIDEBAR_COLLAPSED_WIDTH = 54", self.source)
        self.assertIn("def _apply_shop_sidebar_layout(force=False):", self.source)
        self.assertIn("def set_shop_sidebar_collapsed(collapsed, persist=False, announce=False):", self.source)
        self.assertIn("command=lambda: toggle_shop_sidebar(persist=True, announce=True)", self.source)
        self.assertIn("Collapse shop sidebar", self.source)

    def test_modal_shortcut_helper_exists_and_is_used(self):
        self.assertIn("def _bind_modal_shortcuts(window, close_action=None, default_button=None, focus_widget=None):", self.source)
        self.assertIn("_bind_modal_shortcuts(achievements_window", self.source)
        self.assertIn("dimensions_window,", self.source)
        self.assertIn("_bind_modal_shortcuts(\n        dimensions_window,", self.source)
        self.assertIn("_bind_modal_shortcuts(credits_window", self.source)
        self.assertIn("_bind_modal_shortcuts(event_window, close_action=close_window, focus_widget=sync_btn)", self.source)
        self.assertIn("_bind_modal_shortcuts(leaderboard_window, close_action=close_window, focus_widget=leaderboard_tree)", self.source)
        self.assertIn("_bind_modal_shortcuts(settings_window", self.source)
        self.assertIn("_bind_modal_shortcuts(shop_window", self.source)
        self.assertIn("_bind_modal_shortcuts(skin_shop_window", self.source)

    def test_event_window_enter_default_policy_is_explicit(self):
        self.assertIn('event_window.bind("<Return>", lambda _event: "break", add="+")', self.source)
        self.assertIn('event_window.bind("<KP_Enter>", lambda _event: "break", add="+")', self.source)

    def test_settings_mousewheel_binding_is_window_scoped(self):
        self.assertIn("def _settings_pointer_over_canvas():", self.source)
        self.assertIn("def _settings_mousewheel_scoped(event):", self.source)
        self.assertIn('settings_window.bind("<MouseWheel>", _settings_mousewheel_scoped, add="+")', self.source)
        self.assertIn('settings_window.bind("<Button-4>", _settings_mousewheel_scoped, add="+")', self.source)
        self.assertIn('settings_window.bind("<Button-5>", _settings_mousewheel_scoped, add="+")', self.source)
        self.assertNotIn('settings_canvas.bind_all("<MouseWheel>"', self.source)
        self.assertNotIn('settings_canvas.bind_all("<Button-4>"', self.source)
        self.assertNotIn('settings_canvas.bind_all("<Button-5>"', self.source)

    def test_quick_actions_responsive_row2_stacking_exists(self):
        self.assertIn("QUICK_ACTION_ROW2_STACK_THRESHOLD_PX = 1120", self.source)
        self.assertIn("def _apply_quick_actions_responsive_layout(host_width=None):", self.source)
        self.assertIn("compact_mode = int(host_width) < int(QUICK_ACTION_ROW2_STACK_THRESHOLD_PX)", self.source)
        self.assertIn("widget.pack_configure(side=tk.TOP, anchor=\"w\", fill=tk.X", self.source)
        self.assertIn("_apply_quick_actions_responsive_layout()", self.source)

    def test_shops_have_explicit_close_controls(self):
        self.assertIn("close_row = tk.Frame(shop_window)", self.source)
        self.assertIn("close_row = tk.Frame(skin_shop_window)", self.source)
        self.assertIn("shop_window.protocol(\"WM_DELETE_WINDOW\", shop_window.destroy)", self.source)
        self.assertIn("skin_shop_window.protocol(\"WM_DELETE_WINDOW\", skin_shop_window.destroy)", self.source)

    def test_shop_row_buttons_use_standard_width(self):
        self.assertIn('text=f"Buy ({format_cookies(display_skin_price)})",', self.source)
        self.assertIn('text=f"Buy ({format_cookies(display_bg_price)})",', self.source)
        self.assertIn('text=f"Buy ({format_cookies(display_song_price)})",', self.source)
        self.assertIn("width=UI_BUTTON_WIDTH_STANDARD", self.source)

    def test_merchant_not_enough_feedback_includes_missing_amount(self):
        self.assertIn("Not enough cookies for this wager. Need", self.source)
        self.assertIn("missing {format_cookies(missing)}", self.source)

    def test_merchant_wager_hint_text_is_present(self):
        self.assertIn('MERCHANT_WAGER_HINT_TEXT = "Whole number only"', self.source)
        self.assertIn("merchant_amount_hint_label = tk.Label(", self.source)
        self.assertIn("text=MERCHANT_WAGER_HINT_TEXT", self.source)


if __name__ == "__main__":
    unittest.main()
