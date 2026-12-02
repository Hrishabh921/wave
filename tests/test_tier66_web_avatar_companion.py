"""Tier 66 - the floating avatar comes to Wave web.

The desktop UI (wave_start.pyw) had one feature Wave web lacked: the
floating, always-on-top avatar (avatar/window.py) - the face visible when
Wave starts, with the dashboard hidden behind it until asked for, a
right-click menu (Show Wave UI / Hide avatar / Quit Wave), and the brain's
"dashboard dikhao / UI chhupao" skills (brain/handlers/avatar.py), which in
Wave web only said the web UI didn't have it. Wave web is the main Wave now
(the owner, 2026-12-01), so it has them: a second pywebview window
(static/companion.html) showing the same avatar as the Dodo page.

Tier 68 (the owner's ask) made that window Dodo full screen - the window Wave
starts with - and the dashboard and it take turns instead of showing
together; the assertions that changed say so.
"""
import json
import os
import sys
import types
import unittest
from unittest import mock

import _phase4_support as S

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Event(list):
    def __iadd__(self, fn):
        self.append(fn)
        return self


class FakeWindow:
    def __init__(self, **kw):
        self.kw, self.calls, self.scripts = kw, [], []
        self.events = types.SimpleNamespace(closed=_Event(), closing=_Event())

    def evaluate_js(self, script):
        self.scripts.append(script)

    def show(self):
        self.calls.append("show")

    def hide(self):
        self.calls.append("hide")

    def restore(self):
        self.calls.append("restore")

    def destroy(self):
        self.calls.append("destroy")


def make_bridge(test, settings=None):
    import webui.bridge as bridge_module
    from database.db_manager import db
    tmp = S.make_tmpdir(test)
    path = os.path.join(tmp, "wave_settings.json")
    if settings is not None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f)
    old_db = db.db_path
    db.db_path = os.path.join(tmp, "t.db")
    db.init_db()
    test.addCleanup(setattr, db, "db_path", old_db)
    patcher = mock.patch.object(bridge_module, "SETTINGS_FILE", path)
    patcher.start()
    test.addCleanup(patcher.stop)
    bridge = bridge_module.WaveWebBridge(brain=object())
    test.addCleanup(bridge._reminder_worker.stop)
    test.addCleanup(bridge.set_companion, None)
    return bridge, bridge_module


class StartupPlanTests(unittest.TestCase):
    def _plan(self, settings, manifest):
        bridge, bridge_module = make_bridge(self, settings)
        with mock.patch.object(bridge_module.avatar_rig, "load_manifest", return_value=manifest):
            return bridge.avatar_startup_plan()

    def test_no_avatar_built_means_no_floating_avatar_and_the_dashboard_shows(self):
        plan = self._plan({}, None)
        self.assertEqual((plan["companion"], plan["dashboard_hidden"]), (False, False))

    def test_a_built_avatar_shows_and_the_dashboard_waits_behind_it(self):
        plan = self._plan({}, {"frames": {}, "width": 1280, "height": 720})
        self.assertEqual((plan["companion"], plan["dashboard_hidden"]), (True, True))

    def test_the_dashboard_on_startup_setting_starts_on_the_dashboard_alone(self):
        # Tier 68: the two windows don't show together any more
        plan = self._plan({"avatar_show_dashboard_on_startup": True}, {"width": 1, "height": 1})
        self.assertEqual((plan["companion"], plan["dashboard_hidden"]), (False, False))

    def test_the_avatar_turned_off_at_start(self):
        plan = self._plan({"avatar_show_on_startup": False}, {"width": 1, "height": 1})
        self.assertEqual((plan["companion"], plan["dashboard_hidden"]), (False, False))


class CompanionBridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge, self.bridge_module = make_bridge(self)
        self.main, self.companion = FakeWindow(), FakeWindow()
        self.bridge._window = self.main
        self.bridge.set_companion(self.companion)

    def test_avatar_events_reach_the_floating_avatar_and_chat_doesnt(self):
        self.bridge._push("avatar_state", {"state": "speaking"})
        self.bridge._push("chat_chunk", {"text": "made up"})
        self.assertEqual(len(self.main.scripts), 2)
        self.assertEqual(len(self.companion.scripts), 1)
        self.assertIn('"avatar_state"', self.companion.scripts[0])

    def test_the_right_click_menu(self):
        self.bridge._window_hidden = True
        self.assertEqual(self.bridge.companion_show_dashboard()["result"], "Dashboard khol diya.")
        self.assertEqual(self.main.calls, ["show", "restore"])
        self.assertFalse(self.bridge._window_hidden)
        self.assertEqual(self.companion.calls, ["hide"])           # Tier 68: Dodo full screen goes
        self.assertFalse(hasattr(self.bridge, "companion_hide"))   # Tier 68: no "Hide avatar" - Wave would vanish
        self.bridge.quit_wave()
        self.assertEqual(self.main.calls[-1], "destroy")

    def test_the_brain_shows_and_hides_the_dashboard(self):
        from brain.handlers import avatar as skills
        self.bridge.register_dashboard_controller()
        self.addCleanup(self.bridge.register_dashboard_controller, False)
        self.assertEqual(skills._skill_hide_ui(None, {}), "Dashboard chhupa diya.")
        self.assertEqual(skills._skill_show_ui(None, {}), "Dashboard khol diya.")
        self.assertEqual(self.main.calls, ["hide", "show", "restore"])
        self.assertEqual(self.companion.calls, ["show", "hide"])   # Tier 68: they take turns
        self.bridge.register_dashboard_controller(False)
        self.assertEqual(skills._skill_show_ui(None, {}), skills._NO_CONTROLLER_MESSAGE)

    def test_the_hint_shows_once_when_the_dashboard_started_hidden(self):
        self.bridge._window_hidden = False
        self.assertEqual(self.bridge.companion_hint()["text"], "")
        self.bridge._window_hidden = True
        self.assertIn("Dashboard button", self.bridge.companion_hint()["text"])
        self.assertEqual(self.bridge.companion_hint()["text"], "")

    def test_a_new_avatar_reaches_the_floating_one(self):
        self.bridge._push = mock.Mock()
        with mock.patch.object(self.bridge_module.avatar_rig, "build_rig"), \
                mock.patch.object(self.bridge, "render_avatar_live", create=True, return_value={}):
            self.bridge.build_avatar(os.path.join(REPO, "made_up_photo.jpg"))
        self.bridge._push.assert_any_call("avatar_rebuilt", {})

    def test_a_first_avatar_does_not_cover_the_dashboard(self):
        # Tier 68: Dodo full screen would cover the dashboard being used - she
        # shows on its Dodo page, and full screen from the next start
        self.bridge.set_companion(None)
        opener = mock.Mock()
        self.bridge._open_companion = opener
        with mock.patch.object(self.bridge_module.avatar_rig, "build_rig"), \
                mock.patch.object(self.bridge, "render_avatar_live", create=True, return_value={}):
            self.bridge.build_avatar(os.path.join(REPO, "made_up_photo.jpg"))
        opener.assert_not_called()


class AppWindowsTests(unittest.TestCase):
    def _run(self, plan):
        created = []

        def create_window(title, **kw):
            w = FakeWindow(title=title, **kw)
            created.append(w)
            return w

        fake_webview = types.ModuleType("webview")
        fake_webview.create_window = create_window
        fake_webview.screens = [types.SimpleNamespace(width=1920, height=1080)]
        fake_webview.start = lambda *a, **k: [fn() for fn in created[0].events.closing]

        class FakeBridge:
            def __init__(self):
                self._reminder_worker = mock.Mock()
                self._companion = None

            def avatar_startup_plan(self):
                return dict(plan)

            def set_window(self, w):
                self._window = w

            def set_companion(self, w):
                self._companion = w

            def register_dashboard_controller(self, on=True):
                self._controller_on = on

            cancel_reply = _shutdown_services = lambda self: None

        import webui.app as app
        import webui.bridge as bridge_module
        # a 1920x1080 screen at 125%: 1536x864 logical, the taskbar 38 of it
        with mock.patch.dict(sys.modules, {"webview": fake_webview}), \
                mock.patch.object(bridge_module, "WaveWebBridge", FakeBridge), \
                mock.patch.object(app, "_work_area", return_value=(0.0, 0.0, 1536.0, 825.6)):
            app.run()
        return created

    def test_the_avatar_window_opens_beside_a_hidden_dashboard_and_closes_with_it(self):
        created = self._run({"companion": True, "dashboard_hidden": True})
        main, companion = created
        self.assertTrue(main.kw["hidden"])
        self.assertTrue(companion.kw["url"].endswith("companion.html"))
        # Tier 68: full screen, not floating - not on top, not draggable, focused
        self.assertTrue(companion.kw["fullscreen"])
        self.assertTrue(companion.kw["frameless"])
        self.assertFalse(companion.kw["easy_drag"])
        self.assertFalse(companion.kw.get("on_top", False))
        self.assertTrue(companion.kw.get("focus", True))
        self.assertIn("destroy", companion.calls)                 # the dashboard closed: Wave quit

    def test_no_avatar_window_without_an_avatar(self):
        created = self._run({"companion": False, "dashboard_hidden": False})
        self.assertEqual(len(created), 1)
        self.assertFalse(created[0].kw["hidden"])


class CompanionPageTests(unittest.TestCase):
    def test_the_page_builds_the_avatar_and_has_the_desktop_menu(self):
        with open(os.path.join(REPO, "webui", "static", "companion.html"), encoding="utf-8") as f:
            html = f.read()
        with open(os.path.join(REPO, "webui", "static", "js", "companion.js"), encoding="utf-8") as f:
            js = f.read()
        scripts = [line.strip() for line in html.splitlines() if "<script" in line]
        self.assertEqual(scripts, ['<script src="js/bridge.js"></script>', '<script src="js/avatar.js"></script>',
                                   '<script src="js/companion.js"></script>'])
        for label in ("Open dashboard", "Quit Wave"):              # Tier 68: no "Hide avatar"
            self.assertIn(label, html)
        self.assertNotIn("Hide avatar", html)
        self.assertIn('{ show: "companion_show_dashboard", quit: "quit_wave" }', js)
        self.assertIn("WaveAvatar.build(mount)", js)


if __name__ == "__main__":
    unittest.main()
