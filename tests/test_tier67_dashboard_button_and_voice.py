"""Tier 67 - the floating avatar opens on the screen, has a Dashboard button,
and "open dashboard" opens the dashboard.

The owner, after Tier 66: the avatar window doesn't open; give it a button
in the bottom corner that opens the dashboard; saying "open dashboard"
should open it too.

- It did open - off the screen. On the owner's 125%-scaled laptop
  pywebview's screens list gives physical pixels at scale 1.0, while it
  multiplies a window's position by the real scale (1.25): placed from
  1920x1080, the avatar landed at x 1881, y 985 - almost all of it past
  the screen's edges. Positions now come from the work area in logical
  pixels.
- "open dashboard" / "dashboard kholo" went to open_app as an app called
  "dashboard"; they reach show_ui now, before open_app - and show_ui works
  whether or not the avatar window is open.
"""
import ctypes
import os
import sys
import types
import unittest
from unittest import mock

import _phase4_support as S  # noqa: F401
from test_tier66_web_avatar_companion import FakeWindow, make_bridge

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class GeometryTests(unittest.TestCase):
    def setUp(self):
        import webui.app as app
        self.app = app

    def test_the_avatar_sits_in_the_bottom_right_of_the_logical_work_area(self):
        with mock.patch.object(self.app, "_work_area", return_value=(0.0, 0.0, 1536.0, 825.6)):
            self.assertEqual(self.app._companion_geometry(None, 16 / 9), (391, 220, 1121, 581))
            self.assertEqual(self.app._initial_size(None), (1443, 743))

    def test_never_left_of_or_above_the_work_area(self):
        with mock.patch.object(self.app, "_work_area", return_value=(0.0, 0.0, 300.0, 200.0)):
            width, height, x, y = self.app._companion_geometry(None, 16 / 9)
        self.assertEqual((x, y), (0, 0))

    def test_no_work_area_lets_pywebview_place_it(self):
        with mock.patch.object(self.app, "_work_area", return_value=None):
            self.assertEqual(self.app._companion_geometry(None, 1.0)[2:], (None, None))

    @unittest.skipUnless(sys.platform == "win32", "Windows' work area")
    def test_the_work_area_is_divided_by_the_display_scale(self):
        def work_area(action, param, ref, flags):
            rect = ref._obj
            rect.left, rect.top, rect.right, rect.bottom = 0, 0, 1920, 1032
            return 1
        with mock.patch.object(ctypes.windll.user32, "SystemParametersInfoW", work_area), \
                mock.patch.object(self.app, "_display_scale", return_value=1.25):
            self.assertEqual(self.app._work_area(), (0.0, 0.0, 1536.0, 825.6))


class VoiceTests(unittest.TestCase):
    def test_dashboard_phrases_reach_the_dashboard_not_an_app(self):
        from brain import intent_router as r
        for text in ("Open dashboard.", "open the dashboard", "Dashboard kholo", "wave ka dashboard dikhao",
                     "dashboard open karo", "डैशबोर्ड खोलो"):
            with self.subTest(text):
                self.assertEqual(r.route(text).skill, "show_ui")
        for text in ("close the dashboard", "Dashboard band karo", "dashboard chhupao"):
            with self.subTest(text):
                self.assertEqual(r.route(text).skill, "hide_ui")

    def test_apps_and_questions_are_unchanged(self):
        from brain import intent_router as r
        self.assertEqual((r.route("open chrome").skill, r.route("open chrome").args), ("open_app", {"app_name": "chrome"}))
        self.assertEqual(r.route("chrome kholo").skill, "open_app")
        self.assertEqual(r.route("close chrome").skill, "close_app")
        self.assertIsNone(r.route("is the dashboard open?"))

    def test_open_dashboard_works_without_the_avatar_window(self):
        from avatar.registry import set_active_controller
        from brain.handlers import avatar as skills
        bridge, _ = make_bridge(self)
        main = FakeWindow()
        bridge._window = main
        bridge._window_hidden = True
        self.assertIsNone(bridge._companion)
        bridge.register_dashboard_controller()
        self.addCleanup(set_active_controller, None)
        self.assertEqual(skills._skill_show_ui(None, {}), "Dashboard khol diya.")
        self.assertEqual(main.calls, ["show", "restore"])
        self.assertFalse(bridge._window_hidden)


class ButtonTests(unittest.TestCase):
    def test_the_bottom_corner_button_opens_the_dashboard(self):
        with open(os.path.join(REPO, "webui", "static", "companion.html"), encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(REPO, "webui", "static", "js", "companion.js"), encoding="utf-8") as f:
            js = f.read()
        with open(os.path.join(REPO, "webui", "static", "css", "main.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn('id="open-dashboard"', html)
        self.assertIn('openBtn.addEventListener("click", () => wave.call("companion_show_dashboard"));', js)
        self.assertIn('el.addEventListener("mousedown", (e) => e.stopPropagation())', js)  # a click isn't a drag
        self.assertIn(".companion-open { position: fixed; right: 10px; bottom: 10px;", css)

    def test_the_hint_names_the_button_and_the_voice_command(self):
        bridge, _ = make_bridge(self)
        bridge._window_hidden = True
        text = bridge.companion_hint()["text"]
        self.assertIn("Dashboard button", text)
        self.assertIn("open dashboard", text)


if __name__ == "__main__":
    unittest.main()
