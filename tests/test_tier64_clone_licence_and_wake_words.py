"""Tier 64 - the cloned voice starts outside the Claude app, and the Wake
Word picker shows every wake word in use.

The cloned voice: XTTS-v2's licence agreement (coqui's tos_agreed.txt) had
been written from inside the Claude desktop app - an MSIX package - so
Windows put it in that package's private copy of AppData, where Wave,
started by its owner, never saw it; the voice-clone process asked again
with input() and died ("EOFError"). Wave now keeps its own copy of an
agreement and starts the process with COQUI_TOS_AGREED=1.

The picker said "Custom..." while custom wake words were in use, and its
list held only the presets. Every folder, word and file name here is made
up; nothing reads the real AppData, registry or settings.
"""
import os
import sys
import types
import unittest
from unittest import mock

import _phase4_support as S

from voice import clone_licence as cl

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"
DIR = "tts_models--multilingual--multi-dataset--xtts_v2"


def write(path, text="I have read, understood and agreed to the Terms and Conditions."):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class LicenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = S.make_tmpdir(self)
        self.local = os.path.join(self.tmp, "home", "AppData", "Local")
        self.data = os.path.join(self.tmp, "wave_data")
        self.where = {"env": {"LOCALAPPDATA": self.local}, "registry_local": "", "home": os.path.join(self.tmp, "home")}

    def test_the_folder_name_is_coquis(self):
        self.assertEqual(cl.coqui_dir_name(MODEL), DIR)
        self.assertEqual(cl.coqui_dir_name(""), "")

    def test_never_accepted_means_no_agreement_and_nothing_written(self):
        self.assertIsNone(cl.accepted(MODEL, self.data, **self.where))
        self.assertFalse(os.path.exists(os.path.join(self.data, cl.RECORD_DIR)))

    def test_an_agreement_where_coqui_keeps_it_is_copied_into_waves_folder(self):
        write(os.path.join(self.local, "tts", DIR, "tos_agreed.txt"))
        found = cl.accepted(MODEL, self.data, **self.where)
        self.assertEqual(found, cl.own_record(DIR, self.data))
        self.assertTrue(os.path.isfile(found))

    def test_an_agreement_in_an_app_packages_private_appdata_counts(self):
        """The owner's case: written from inside a packaged (MSIX) app."""
        write(os.path.join(self.local, "Packages", "SomeApp_abc123", "LocalCache", "Local", "tts", DIR,
                           "tos_agreed.txt"))
        found = cl.accepted(MODEL, self.data, **self.where)
        self.assertEqual(found, cl.own_record(DIR, self.data))

    def test_waves_own_copy_is_enough_once_made(self):
        write(cl.own_record(DIR, self.data))
        self.assertEqual(cl.accepted(MODEL, self.data, **self.where), cl.own_record(DIR, self.data))

    def test_another_models_agreement_doesnt_count(self):
        write(os.path.join(self.local, "tts", "tts_models--en--ljspeech--vits", "tos_agreed.txt"))
        self.assertIsNone(cl.accepted(MODEL, self.data, **self.where))

    def test_coquis_own_overrides_are_looked_at_first(self):
        env = {"TTS_HOME": os.path.join(self.tmp, "tts_home"), "XDG_DATA_HOME": os.path.join(self.tmp, "xdg"),
               "LOCALAPPDATA": self.local}
        folders = cl.agreement_folders(DIR, env, "", os.path.join(self.tmp, "home"))
        self.assertEqual(folders[:3], [os.path.join(self.tmp, "tts_home", "tts", DIR),
                                       os.path.join(self.tmp, "xdg", "tts", DIR),
                                       os.path.join(self.local, "tts", DIR)])
        self.assertEqual(len(folders), len(set(os.path.normcase(f) for f in folders)))   # no folder twice

    def test_when_the_copy_cant_be_made_the_agreement_found_still_counts(self):
        found = write(os.path.join(self.local, "tts", DIR, "tos_agreed.txt"))
        with mock.patch.object(cl.shutil, "copyfile", side_effect=OSError("read-only")):
            self.assertEqual(cl.accepted(MODEL, self.data, **self.where), found)


class WorkerStartTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_client
        self.cc = clone_client

    def test_an_accepted_licence_reaches_the_voice_clone_process(self):
        with mock.patch.object(self.cc.clone_licence, "accepted", return_value="C:/made/up/tos_agreed.txt"), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COQUI_TOS_AGREED", None)
            self.assertEqual(self.cc.worker_environment(MODEL).get("COQUI_TOS_AGREED"), "1")

    def test_without_one_the_process_gets_no_agreement(self):
        with mock.patch.object(self.cc.clone_licence, "accepted", return_value=None), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COQUI_TOS_AGREED", None)
            self.assertNotIn("COQUI_TOS_AGREED", self.cc.worker_environment(MODEL))

    def test_the_real_worker_is_started_with_that_environment(self):
        tmp = S.make_tmpdir(self)
        proc = self.cc.CloneVoiceProcess(MODEL, os.path.join(tmp, "voice.wav"),
                                         log_path=os.path.join(tmp, "wave_voice_clone.log"))
        with mock.patch.object(self.cc.clone_licence, "accepted", return_value="C:/made/up/tos_agreed.txt"), \
                mock.patch.object(self.cc.subprocess, "Popen", side_effect=OSError("simulated")) as popen:
            with self.assertRaises(self.cc.CloneProcessError):
                proc.start(timeout=1)
        self.assertEqual(popen.call_args[1]["env"]["COQUI_TOS_AGREED"], "1")

    def test_a_tests_own_command_keeps_the_tests_environment(self):
        tmp = S.make_tmpdir(self)
        proc = self.cc.CloneVoiceProcess(MODEL, "voice.wav", command=[sys.executable, "-c", "pass"],
                                         log_path=os.path.join(tmp, "wave_voice_clone.log"))
        with mock.patch.object(self.cc.clone_licence, "accepted") as accepted, \
                mock.patch.object(self.cc.subprocess, "Popen", side_effect=OSError("simulated")) as popen:
            with self.assertRaises(self.cc.CloneProcessError):
                proc.start(timeout=1)
        accepted.assert_not_called()
        self.assertIsNone(popen.call_args[1]["env"])


class WebPickerTests(unittest.TestCase):
    """webui/static/js/pages2.js - read as text, like test_tier30's checks."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(REPO, "webui", "static", "js", "pages2.js"), encoding="utf-8") as f:
            cls.js = f.read()
        with open(os.path.join(REPO, "webui", "static", "js", "widgets.js"), encoding="utf-8") as f:
            cls.widgets = f.read()
        with open(os.path.join(REPO, "webui", "static", "css", "main.css"), encoding="utf-8") as f:
            cls.css = f.read()

    def test_the_words_in_use_head_the_list_and_show_whole(self):
        self.assertIn("function syncWakeCombo()", self.js)
        self.assertIn("if (!preset && phrases.length) items.unshift(wakeSetLabel(phrases));", self.js)
        self.assertIn('(label) => onWakeWordChange(label), { wrap: true });', self.js)
        self.assertIn('this.wrap = !!(opts && opts.wrap);', self.widgets)
        self.assertIn(".combo.wrap-text { white-space: normal;", self.css)
        self.assertIn(".combo-popup.wrap-text .opt { white-space: normal; }", self.css)

    def test_cancelling_custom_keeps_the_words(self):
        self.assertIn("if (phrases === null) { syncWakeCombo(); return; }", self.js)
        self.assertNotIn('if (phrases === null) phrases = ["hey wave"];', self.js)

    def test_the_saved_label_is_still_a_preset_name_or_custom(self):
        self.assertIn('wake_word_label: wakePreset(App.state.wakePhrases) || "Custom..."', self.js)


try:
    import PyQt6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@unittest.skipUnless(HAVE_QT, "PyQt6 isn't installed")
class DesktopPickerTests(unittest.TestCase):
    """ui/settings_panel.py with a real QComboBox (never shown)."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(["wave-tests"])
        import ui.settings_panel as sp
        cls.sp = sp

    def _panel(self, words):
        from PyQt6.QtWidgets import QComboBox, QLabel
        P = self.sp.SettingsPanel
        panel = P.__new__(P)
        panel._main = types.SimpleNamespace(wake_phrases=list(words) if words is not None else None, mic_worker=None)
        panel.wake_status_lbl = QLabel()
        panel.wake_status_text = lambda: "listening"
        panel.wake_combo = QComboBox()
        # a lambda: Qt doesn't call a method of this never-initialised widget
        panel.wake_combo.currentTextChanged.connect(lambda text: panel._on_wake_word_change(text))
        panel.sync_wake_combo()
        self.addCleanup(panel.wake_combo.deleteLater)
        return panel

    def _settle(self):
        from PyQt6.QtTest import QTest
        QTest.qWait(30)

    def _items(self, panel):
        return [panel.wake_combo.itemText(i) for i in range(panel.wake_combo.count())]

    def test_custom_words_are_what_the_picker_shows(self):
        panel = self._panel(["test word", "second word", "hey wave", "wake up"])
        self.assertEqual(panel.wake_combo.currentText(), "test word (main), second word, hey wave, wake up")
        self.assertEqual(self._items(panel)[0], "test word (main), second word, hey wave, wake up")
        self.assertEqual(self._items(panel)[1:], ["Hey Wave", "Hello Wave", "Okay Wave", "Wave", "Custom..."])
        self.assertEqual(panel.wake_preset(panel._main.wake_phrases), None)

    def test_a_preset_shows_by_its_name(self):
        panel = self._panel(["okay wave", "ok wave", "wake up"])
        self.assertEqual(panel.wake_combo.currentText(), "Okay Wave")
        self.assertEqual(self._items(panel), ["Hey Wave", "Hello Wave", "Okay Wave", "Wave", "Custom..."])

    def test_cancelling_custom_keeps_the_words_and_shows_them(self):
        panel = self._panel(["test word", "wake up"])
        with mock.patch.object(self.sp, "QInputDialog") as dialog:
            dialog.getText.return_value = ("", False)
            panel.wake_combo.setCurrentText("Custom...")
            self._settle()
        self.assertEqual(dialog.getText.call_args.kwargs["text"], "test word")
        self.assertEqual(panel._main.wake_phrases, ["test word", "wake up"])
        self.assertEqual(panel.wake_combo.currentText(), "test word (main), wake up")

    def test_several_custom_words_at_once(self):
        panel = self._panel(["hey wave", "wake up"])
        with mock.patch.object(self.sp, "QInputDialog") as dialog:
            dialog.getText.return_value = ("Alpha ; beta,, Gamma  Ray\nalpha", True)
            panel.wake_combo.setCurrentText("Custom...")
            self._settle()
        self.assertEqual(panel._main.wake_phrases, ["alpha", "beta", "gamma ray", "wake up"])
        self.assertEqual(panel.wake_combo.currentText(), "alpha (main), beta, gamma ray, wake up")

    def test_picking_a_preset_drops_the_custom_entry(self):
        panel = self._panel(["test word", "wake up"])
        panel.wake_combo.setCurrentText("Hello Wave")
        self._settle()
        self.assertEqual(panel._main.wake_phrases, ["hello wave", "wake up"])
        self.assertEqual(panel.wake_combo.currentText(), "Hello Wave")
        self.assertNotIn("test word (main), wake up", self._items(panel))

    def test_no_words_at_all_and_cancel_is_hey_wave_as_before(self):
        panel = self._panel(None)
        with mock.patch.object(self.sp, "QInputDialog") as dialog:
            dialog.getText.return_value = ("", False)
            panel.wake_combo.setCurrentText("Custom...")
            self._settle()
        self.assertEqual(panel._main.wake_phrases, ["hey wave", "wake up"])

    def test_the_words_parse_like_the_web_page(self):
        self.assertEqual(self.sp.parse_wake_words("  Alpha ;beta,, Gamma  Ray\nalpha"), ["alpha", "beta", "gamma ray"])
        self.assertEqual(self.sp.parse_wake_words(" , ;"), ["hey wave"])


if __name__ == "__main__":
    unittest.main()
