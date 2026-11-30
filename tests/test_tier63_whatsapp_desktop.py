"""Tier 63 - a WhatsApp message goes only into the chat it is meant for.

A confirmed "send it" came back "couldn't confirm their chat actually
opened": WhatsApp had been closed, Wave opened it and typed the name into its
splash screen. Wave now reads WhatsApp Desktop through UI Automation - it
waits for the chat search to exist, opens the chat, reads the open chat's
name from the message box's own label ("Type a message to <name>"), and
presses Enter only after reading the message back from the box.

Every test here drives a fake WhatsApp (FakeWhatsApp); _phase4_support keeps
the real one out of reach (no test reads or types into the owner's app).
All names and messages are made up.
"""
import os
import unittest
from unittest import mock

import _phase4_support as S
import _ac_scenarios  # noqa: F401  (a pyautogui stand-in where the real one can't import)

from automation import audit as audit_mod
from automation.audit import Audit, MemoryStore
from automation.backends import whatsapp_desktop as wd
from automation.backends.base import NotDone
from automation.backends.windows import WindowsBackend

SEARCH, COMPOSE = "search box", "message box"


class FakeKeys:
    def __init__(self, app):
        self.app, self.events = app, []

    def hotkey(self, *keys):
        self.events.append(("hotkey",) + keys)
        self.app.on_hotkey(keys)

    def press(self, key):
        self.events.append(("press", key))
        self.app.on_press(key)

    def type_text(self, text):
        self.events.append(("type", text))
        self.app.on_type(text)


class FakeWhatsApp:
    """WhatsApp Desktop as send_message sees it, with the ways it can go wrong."""

    def __init__(self, chats=(), open_chat=None, loading_reads=0, window=True, drafts=None,
                 refuse_front=False, label="Type a message to {}", search_hits=None,
                 drop_last_typed=False, keeps_text=False, leave_front_after_typing=False,
                 unreadable=False, search_ignores_typing=False):
        self.chats, self.open_chat = list(chats), open_chat
        self.loading_reads, self.window = loading_reads, window
        self.boxes = dict(drafts or {})
        self.refuse_front, self.label, self.search_hits = refuse_front, label, search_hits or {}
        self.drop_last_typed, self.keeps_text = drop_last_typed, keeps_text
        self.leave_front_after_typing, self.unreadable = leave_front_after_typing, unreadable
        self.search_ignores_typing = search_ignores_typing
        self.reads = 0
        self.first_key_at_read = None
        self.foreground = False
        self.focused = None
        self.search_text, self.selected_all, self.highlighted = "", False, None
        self.sent, self.typed_elsewhere = [], []
        self.keys = FakeKeys(self)

    # -- what send_message reads --
    def snapshot(self):
        self.reads += 1
        if not self.window:
            return wd.Snapshot()
        if self.reads <= self.loading_reads:            # the splash screen: no page yet
            return wd.Snapshot(True)
        compose = COMPOSE if self.open_chat else None
        label = self.label.format(self.open_chat) if self.open_chat else ""
        return wd.Snapshot(True, SEARCH, compose, label)

    def bring_to_front(self):
        if self.refuse_front:
            return False
        self.foreground = True
        return True

    def is_foreground(self):
        return self.foreground

    def focus(self, element):
        if element == SEARCH or (element == COMPOSE and self.open_chat):
            self.focused, self.selected_all = element, False
            return True
        return False

    def text_of(self, element):
        if self.unreadable:
            return None
        if element == SEARCH:
            return self.search_text
        return (self.boxes.get(self.open_chat, "") or "") + "\n"   # an empty box reads "\n"

    # -- what the keyboard does to it --
    def _key(self):
        if self.first_key_at_read is None:
            self.first_key_at_read = self.reads

    def on_hotkey(self, keys):
        self._key()
        if self.foreground and keys == ("ctrl", "a"):
            self.selected_all = True

    def on_type(self, text):
        self._key()
        if not self.foreground:
            self.typed_elsewhere.append(text)
            return
        if self.focused == SEARCH:
            if self.search_ignores_typing:        # the keys went to the frame around the page
                return
            self.search_text = text if self.selected_all else self.search_text + text
            self.selected_all = False
        elif self.focused == COMPOSE:
            typed = text[:-1] if self.drop_last_typed else text
            self.boxes[self.open_chat] = self.boxes.get(self.open_chat, "") + typed
            if self.leave_front_after_typing:
                self.foreground = False

    def _results(self):
        if self.search_text in self.search_hits:
            return self.search_hits[self.search_text]
        return [c for c in self.chats if self.search_text.lower() in c.lower()]

    def on_press(self, key):
        self._key()
        if not self.foreground:
            self.typed_elsewhere.append(key)
            return
        if key == "down" and self.focused == SEARCH:
            results = self._results()
            self.highlighted = results[0] if results else None
        elif key == "enter" and self.focused == SEARCH and self.highlighted:
            self.open_chat, self.focused = self.highlighted, COMPOSE
        elif key == "enter" and self.focused == COMPOSE:
            text = self.boxes.get(self.open_chat, "")
            if text.strip() and not self.keeps_text:
                self.sent.append((self.open_chat, text))
                self.boxes[self.open_chat] = ""


class FakeClock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def __call__(self):
        return self.now


def send(app, contact, message, **kw):
    clock = FakeClock()
    return wd.send_message(app, app.keys, contact, message, sleep=clock.sleep, clock=clock, **kw), clock


class NamesTests(unittest.TestCase):
    def test_case_emoji_and_dots_dont_make_a_different_name(self):
        self.assertEqual(wd.normalize_name("Test Friend 🙂"), "test friend")
        self.assertEqual(wd.normalize_name("Dr. Rao"), wd.normalize_name("dr rao"))
        self.assertEqual(wd.normalize_name("माँ"), "माँ")          # vowel signs are part of the name

    def test_only_the_whole_name_is_an_exact_match(self):
        self.assertEqual(wd.name_match("Test Friend", "test friend 🙂"), "exact")
        self.assertEqual(wd.name_match("Asha", "Asha Verma"), "partial")
        self.assertEqual(wd.name_match("Asha", "Ashara"), "none")      # part of a word is no match
        self.assertEqual(wd.name_match("Asha", None), "none")

    def test_the_open_chat_is_read_from_the_message_box_label(self):
        self.assertEqual(wd.chat_title_from_compose("Type a message to  Asha   Verma"), "Asha Verma")
        self.assertIsNone(wd.chat_title_from_compose("Type a message"))
        self.assertIsNone(wd.chat_title_from_compose(""))

    def test_the_read_back_tolerates_emoji_but_not_a_missing_letter(self):
        self.assertTrue(wd.same_text("running late 🙂\n", "running late :)"))
        self.assertFalse(wd.same_text("running lat", "running late"))
        self.assertTrue(wd.is_blank("\n"))

    def test_hindi_and_emoji_become_key_events_whole(self):
        self.assertEqual(wd.unicode_key_events("a"), [(97, 4), (97, 6)])
        self.assertEqual(len(wd.unicode_key_events("🙂")), 4)          # two UTF-16 units, down and up
        self.assertEqual(len(wd.unicode_key_events("मैं")), 6)
        import ctypes
        self.assertEqual(ctypes.sizeof(wd._INPUT), 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


class SendFlowTests(unittest.TestCase):
    def test_the_splash_screen_is_waited_out_before_any_key(self):
        """The 2026-11-28 failure: keys went into WhatsApp's splash screen."""
        app = FakeWhatsApp(chats=["Asha Verma", "Test Friend"], loading_reads=6)
        reply, clock = send(app, "Test Friend", "running late")
        self.assertEqual(reply, "Sent your message to Test Friend on WhatsApp.")
        self.assertNotIsInstance(reply, NotDone)
        self.assertEqual(app.sent, [("Test Friend", "running late")])
        self.assertGreater(app.first_key_at_read, 6)                  # nothing typed while it loaded
        self.assertGreaterEqual(clock.sleeps.count(wd.POLL_S), 6)

    def test_never_loading_sends_and_types_nothing(self):
        app = FakeWhatsApp(chats=["Test Friend"], loading_reads=10 ** 6)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("hadn't finished loading", reply)
        self.assertEqual((app.keys.events, app.sent), ([], []))

    def test_keys_go_in_only_once_whatsapp_is_in_front(self):
        app = FakeWhatsApp(chats=["Test Friend"], refuse_front=True)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("didn't come to the front", reply)
        self.assertEqual((app.keys.events, app.sent), ([], []))

    def test_search_opens_the_chat_and_the_message_is_read_back_before_enter(self):
        app = FakeWhatsApp(chats=["Asha Verma", "Test Friend"])
        reply, _ = send(app, "test friend", "running late")
        self.assertEqual(app.sent, [("Test Friend", "running late")])
        self.assertEqual(app.keys.events, [("hotkey", "ctrl", "a"), ("type", "test friend"), ("press", "down"),
                                           ("press", "enter"), ("type", "running late"), ("press", "enter")])
        self.assertIn("Test Friend", reply)

    def test_a_name_that_never_reached_the_search_box_stops_before_enter(self):
        """Seen live: the focus was in WhatsApp's page but Windows' keyboard
        focus on the frame around it - the typed name went nowhere."""
        app = FakeWhatsApp(chats=["Test Friend"], search_ignores_typing=True)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("chat search", reply)
        self.assertNotIn(("press", "down"), app.keys.events)
        self.assertNotIn(("press", "enter"), app.keys.events)
        self.assertEqual(app.sent, [])

    def test_an_open_chat_with_that_name_is_not_searched_again(self):
        app = FakeWhatsApp(chats=["Test Friend"], open_chat="Test Friend")
        send(app, "Test Friend", "running late")
        self.assertEqual(app.keys.events, [("type", "running late"), ("press", "enter")])
        self.assertEqual(app.sent, [("Test Friend", "running late")])

    def test_a_longer_name_is_not_sent_to(self):
        app = FakeWhatsApp(chats=["Asha Verma"])
        reply, _ = send(app, "Asha", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("'Asha Verma', which isn't exactly that name", reply)
        self.assertEqual(app.sent, [])
        self.assertNotIn(("type", "running late"), app.keys.events)

    def test_no_matching_chat_says_so(self):
        for open_chat in (None, "Asha Verma"):
            with self.subTest(open_chat=open_chat):
                app = FakeWhatsApp(chats=["Asha Verma"], open_chat=open_chat)
                reply, _ = send(app, "Nobody Here", "running late")
                self.assertIsInstance(reply, NotDone)
                self.assertIn("couldn't find a chat named 'Nobody Here'", reply)
                self.assertEqual(app.sent, [])

    def test_a_different_chat_that_opened_is_named_and_not_sent_to(self):
        # the first search result was a chat where the name came up in a message
        app = FakeWhatsApp(chats=["Asha Verma", "Test Friend"], search_hits={"Riya": ["Asha Verma"]})
        reply, _ = send(app, "Riya", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("opened the chat 'Asha Verma' instead", reply)
        self.assertEqual(app.sent, [])

    def test_a_draft_left_in_the_chat_is_not_typed_over(self):
        app = FakeWhatsApp(chats=["Test Friend"], drafts={"Test Friend": "half written"})
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("unsent draft", reply)
        self.assertEqual((app.boxes["Test Friend"], app.sent), ("half written", []))

    def test_a_message_that_came_out_wrong_is_not_sent(self):
        app = FakeWhatsApp(chats=["Test Friend"], drop_last_typed=True)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("didn't come out exactly right", reply)
        self.assertEqual(app.sent, [])
        self.assertEqual(app.boxes["Test Friend"], "running lat")      # left there for the user to check

    def test_enter_is_not_pressed_once_whatsapp_lost_the_front(self):
        app = FakeWhatsApp(chats=["Test Friend"], leave_front_after_typing=True)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("press Enter there", reply)
        self.assertEqual((app.sent, app.typed_elsewhere), ([], []))
        self.assertEqual(app.keys.events[-1], ("type", "running late"))

    def test_a_message_still_in_the_box_after_enter_is_not_called_sent(self):
        app = FakeWhatsApp(chats=["Test Friend"], keeps_text=True)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("still in the message box", reply)

    def test_a_chat_whose_name_cant_be_read_is_not_sent_to(self):
        app = FakeWhatsApp(chats=["Test Friend"], label="Type a message")
        reply, _ = send(app, "Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("couldn't read which one", reply)
        self.assertEqual(app.sent, [])

    def test_an_unreadable_box_still_sends_but_says_it_couldnt_check(self):
        app = FakeWhatsApp(chats=["Test Friend"], unreadable=True)
        reply, _ = send(app, "Test Friend", "running late")
        self.assertEqual(app.sent, [("Test Friend", "running late")])
        self.assertIn("couldn't double-check", reply)
        self.assertNotIsInstance(reply, NotDone)

    def test_a_hindi_message_is_typed_whole(self):
        # pyautogui.write() skipped every character a US keyboard can't type
        app = FakeWhatsApp(chats=["Test Friend"])
        send(app, "Test Friend", "मैं थोड़ा लेट हूँ 🙂")
        self.assertEqual(app.sent, [("Test Friend", "मैं थोड़ा लेट हूँ 🙂")])

    def test_a_line_break_doesnt_send_half_the_message(self):
        app = FakeWhatsApp(chats=["Test Friend"])
        send(app, "Test Friend", "running late\nsee you soon")
        self.assertEqual(app.sent, [("Test Friend", "running late see you soon")])

    def test_a_dry_run_stops_before_enter(self):
        app = FakeWhatsApp(chats=["Test Friend"])
        reply, _ = send(app, "Test Friend", "running late", press_send=False)
        self.assertIsInstance(reply, NotDone)
        self.assertEqual((app.sent, app.boxes["Test Friend"]), ([], "running late"))

    def test_no_name_or_no_message_does_nothing(self):
        for contact, message in (("", "running late"), ("🙂", "running late"), ("Test Friend", "  \n ")):
            with self.subTest(contact=contact, message=message):
                app = FakeWhatsApp(chats=["Test Friend"])
                reply, _ = send(app, contact, message)
                self.assertIsInstance(reply, NotDone)
                self.assertEqual((app.reads, app.keys.events), (0, []))


class WindowsBackendTests(unittest.TestCase):
    def setUp(self):
        self.audit = Audit(store=MemoryStore())
        saved = audit_mod.audit
        audit_mod.audit = self.audit
        self.addCleanup(lambda: setattr(audit_mod, "audit", saved))

    def _send(self, app, installed=True, system=None):
        backend = WindowsBackend()
        with mock.patch.object(WindowsBackend, "_whatsapp_desktop", lambda s: app), \
                mock.patch.object(WindowsBackend, "_whatsapp_keys", lambda s: app.keys), \
                mock.patch("automation.backends.windows._is_whatsapp_desktop_installed", return_value=installed), \
                mock.patch("os.system", side_effect=system or (lambda cmd: 0)) as os_system, \
                mock.patch("webbrowser.open") as web, mock.patch("time.sleep"):
            reply = backend.send_whatsapp_message("Test Friend", "running late")
        return reply, os_system, web

    def test_no_ui_automation_means_nothing_is_sent(self):
        # the test support's default: no real WhatsApp to read
        with mock.patch("time.sleep"):
            reply = WindowsBackend().send_whatsapp_message("Test Friend", "running late")
        self.assertIsInstance(reply, NotDone)
        self.assertIn("didn't send anything", reply)

    def test_a_closed_whatsapp_is_started_then_waited_for(self):
        app = FakeWhatsApp(chats=["Test Friend"], window=False, loading_reads=3)

        def start(cmd):
            app.window = True                  # its window shows up - the splash screen first
            return 0
        reply, os_system, web = self._send(app, system=start)
        os_system.assert_called_once_with("start whatsapp:")
        web.assert_not_called()
        self.assertEqual(app.sent, [("Test Friend", "running late")])
        self.assertEqual(reply, "Sent your message to Test Friend on WhatsApp.")

    def test_whatsapp_that_never_opens_sends_nothing(self):
        app = FakeWhatsApp(chats=["Test Friend"], window=False)
        reply, os_system, _ = self._send(app)
        self.assertIsInstance(reply, NotDone)
        self.assertIn("didn't open in time", reply)
        self.assertEqual((app.keys.events, app.sent), ([], []))

    def test_without_the_desktop_app_whatsapp_web_opens_and_nothing_is_sent(self):
        app = FakeWhatsApp(chats=["Test Friend"], window=False)
        reply, os_system, web = self._send(app, installed=False)
        os_system.assert_not_called()
        web.assert_called_once_with("https://web.whatsapp.com")
        self.assertIsInstance(reply, NotDone)
        self.assertNotIn("running late", reply)

    def test_an_unsent_message_is_recorded_as_failed_not_sent(self):
        from automation.app_control import AppController
        app = FakeWhatsApp(chats=["Asha Verma"])
        with mock.patch.object(WindowsBackend, "_whatsapp_desktop", lambda s: app), \
                mock.patch.object(WindowsBackend, "_whatsapp_keys", lambda s: app.keys), \
                mock.patch("time.sleep"):
            from automation import backends
            backends.set_backend(WindowsBackend())
            self.addCleanup(backends.set_backend, None)
            AppController.send_whatsapp_message("Asha", "running late")
        row = self.audit.recent(1)[0]
        self.assertEqual((row.tool, row.status), ("send_whatsapp_message", "failed"))
        self.assertNotIn("running late", row.result)

    def test_the_store_app_counts_as_installed(self):
        """The current WhatsApp Desktop has no folder under LOCALAPPDATA and no
        Uninstall entry - only its whatsapp: link. It was "not installed"."""
        from automation.backends import windows as windows_mod

        class Registry:
            HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "HKCU", "HKLM"
            keys = {("HKCU", r"Software\Classes\whatsapp")}

            @classmethod
            def OpenKey(cls, hive, path):
                if (hive, path) in cls.keys:
                    return mock.MagicMock()
                raise FileNotFoundError(path)

            @staticmethod
            def EnumKey(*a):
                raise OSError("empty")

        with mock.patch.multiple(windows_mod, winreg=Registry, HAS_WINREG=True, create=True), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(S._TEST_DATA, "no-local-appdata")}):
            self.assertTrue(windows_mod._is_whatsapp_desktop_installed())
            Registry.keys = set()
            self.assertFalse(windows_mod._is_whatsapp_desktop_installed())


class NoTestReachesTheRealWhatsAppTests(unittest.TestCase):
    def test_the_real_window_and_keyboard_are_out_of_reach(self):
        self.assertIsNone(wd.DesktopWhatsApp.connect())
        # checked before typing anything: were the stand-in missing, the line
        # below would type into whatever window is in front
        self.assertEqual(getattr(wd.type_unicode, "__module__", None), "_phase4_support")
        before = len(S.PYAUTOGUI_CALLS)
        wd.DesktopKeys().type_text("never typed")
        self.assertEqual(S.PYAUTOGUI_CALLS[before:], [("type_unicode", ("never typed",), {})])


if __name__ == "__main__":
    unittest.main()
