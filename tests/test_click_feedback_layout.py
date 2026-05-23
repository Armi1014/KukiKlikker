import unittest

from click_feedback import compute_floating_text_layout, format_click_feedback_text


class ClickFeedbackLayoutTests(unittest.TestCase):
    def test_format_click_feedback_text(self):
        value_text, badge = format_click_feedback_text(12345, is_crit=False)
        self.assertEqual(value_text, "+12,345")
        self.assertIsNone(badge)

        crit_value_text, crit_badge = format_click_feedback_text(800, is_crit=True)
        self.assertEqual(crit_value_text, "+800")
        self.assertEqual(crit_badge, "CRIT!")

    def test_side_alternation_for_normal_clicks(self):
        state = {}
        first = compute_floating_text_layout(
            is_crit=False,
            side_hint=None,
            origin=None,
            canvas_width=600,
            canvas_height=400,
            center_x=300,
            center_y=200,
            button_half_width=80,
            button_half_height=80,
            text_length=6,
            state=state,
        )
        state.update(first["state_updates"])
        second = compute_floating_text_layout(
            is_crit=False,
            side_hint=None,
            origin=None,
            canvas_width=600,
            canvas_height=400,
            center_x=300,
            center_y=200,
            button_half_width=80,
            button_half_height=80,
            text_length=6,
            state=state,
        )
        self.assertEqual(first["side_sign"] * -1, second["side_sign"])

    def test_lane_spread_with_cooldown_on_same_side(self):
        state = {}
        lanes = []
        for _ in range(4):
            layout = compute_floating_text_layout(
                is_crit=True,
                side_hint=1,
                origin=None,
                canvas_width=700,
                canvas_height=420,
                center_x=330,
                center_y=210,
                button_half_width=80,
                button_half_height=80,
                text_length=9,
                state=state,
            )
            lanes.append(layout["lane_index"])
            state.update(layout["state_updates"])
        self.assertGreaterEqual(len(set(lanes)), 3)

    def test_bounds_clamping(self):
        state = {}
        layout = compute_floating_text_layout(
            is_crit=False,
            side_hint=-1,
            origin=(5, 5),
            canvas_width=140,
            canvas_height=90,
            center_x=70,
            center_y=45,
            button_half_width=45,
            button_half_height=45,
            text_length=20,
            state=state,
        )
        self.assertGreaterEqual(layout["x"], 0)
        self.assertLessEqual(layout["x"], 140)
        self.assertGreaterEqual(layout["y"], 0)
        self.assertLessEqual(layout["y"], 90)


if __name__ == "__main__":
    unittest.main()
