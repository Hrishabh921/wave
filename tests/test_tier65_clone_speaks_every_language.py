"""Tier 65 - Wave web speaks in the cloned voice: in Hinglish, Hindi and
English, and from the first reply after a start.

- Hinglish: the cloned voice (XTTS-v2) garbled romanized Hindi in either of
  its modes; a Hinglish sentence is now written in Devanagari and read as
  Hindi (voice/hinglish_script.py). Checked with Whisper listening to the
  real clone: heard back as Hindi, word for word.
- The first reply: the clone takes ~20 s to load after a start, and until
  then a sentence went out in the edge-tts voice (Neerja) - which is what
  the owner heard right after starting Wave web. A sentence now waits for it
  (TTS_CLONE_WAIT_WHILE_LOADING_S), and the web bridge starts loading it
  before anything else.
All sentences here are made up.
"""
import concurrent.futures
import hashlib
import os
import threading
import time
import types
import unittest
from unittest import mock

import _phase4_support as S
import test_tier25_voice_clone as t25

from voice import hinglish_script as hs


class ScriptTests(unittest.TestCase):
    def test_common_hinglish_is_written_in_devanagari(self):
        self.assertEqual(hs.to_devanagari("Haan, main theek hoon. Aap kaise ho?"), "हाँ, मैं ठीक हूँ. आप कैसे हो?")
        self.assertEqual(hs.to_devanagari("Kal subah ka reminder set kar diya hai."),
                         "कल सुबह का रिमाइंडर सेट कर दिया है.")

    def test_english_words_are_written_as_an_indian_speaker_says_them(self):
        self.assertEqual(hs.to_devanagari("WhatsApp par message bhej diya"), "व्हाट्सऐप पर मैसेज भेज दिया")

    def test_digits_devanagari_and_punctuation_stay(self):
        self.assertEqual(hs.to_devanagari("मैं 5 baje aaunga!"), "मैं 5 बजे आऊँगा!")

    def test_use_karo_is_the_english_word(self):
        self.assertEqual(hs.to_devanagari("Ye app use karo, aur use bata do."), "ये ऐप यूज़ करो, और उसे बता दो.")

    def test_a_greeting_and_capital_letters(self):
        self.assertEqual(hs.to_devanagari("Hi, AI ready hai"), "हाय, एआई रेडी है")
        self.assertEqual(hs.word_to_devanagari("PDF"), "पीडीएफ़")

    def test_an_unknown_word_by_sound(self):
        self.assertEqual(hs.by_sound("taaza"), "ताज़ा")          # Hindi-looking: dental t
        self.assertEqual(hs.by_sound("token"), "टोकेन")         # English-looking: retroflex t
        self.assertEqual(hs.by_sound("palna"), "पल्ना")         # final a long, consonants joined
        self.assertEqual(hs.word_to_devanagari("kitna"), "कितना")  # a known word: the table's spelling
        self.assertEqual(hs.by_sound("pakka"), "पक्का")


class CloneInputTests(t25._BaseCloneTestCase):
    def test_each_language_reaches_the_clone_the_way_it_reads_best(self):
        lang = self.ttsmod.language
        with self._cfg():
            self.assertEqual(self.engine._clone_input("Kal milte hain", lang.HINGLISH), ("hi", "कल मिलते हैं"))
            self.assertEqual(self.engine._clone_input("कल मिलते हैं", lang.HI), ("hi", "कल मिलते हैं"))
            self.assertEqual(self.engine._clone_input("See you tomorrow", lang.EN), ("en", "See you tomorrow"))

    def test_the_old_romanized_reading_can_be_had_back(self):
        lang = self.ttsmod.language
        with self._cfg(TTS_CLONE_HINGLISH_DEVANAGARI=False):
            self.assertEqual(self.engine._clone_input("Kal milte hain", lang.HINGLISH), ("en", "Kal milte hain"))

    def test_a_kept_phrase_is_keyed_by_what_the_clone_was_given(self):
        lang = self.ttsmod.language
        with self._cfg(TTS_CLONE_CLARITY=False, TTS_CLONE_TEMPERATURE=0.65, TTS_CLONE_TRIM_REFERENCE=True):
            key = self.engine._clone_phrase_key("Kal milte hain", lang.HINGLISH)
            st = os.stat(self.reference_path)
            # Tier 68: and by how the voice is shaped and polished
            raw = (f"{os.path.abspath(self.reference_path)}|{st.st_mtime_ns}|{st.st_size}|hi|कल मिलते हैं"
                   f"|t=0.65|trim=1|clarity=off")
            self.assertEqual(key, hashlib.sha1(raw.encode("utf-8")).hexdigest())


class WaitForTheCloneTests(t25._BaseCloneTestCase):
    def _loading(self, ready_after=None):
        """A clone start-up under way, finishing after `ready_after` seconds (never if None)."""
        future = concurrent.futures.Future()

        def finish():
            time.sleep(ready_after)
            self.engine._clone_engine = types.SimpleNamespace(alive=True, reference_path=self.reference_path)
            future.set_result(True)
        if ready_after is not None:
            threading.Thread(target=finish, daemon=True).start()
        return mock.patch.object(self.engine, "warm_up_clone", return_value=future)

    def _wait(self, text="Kal milte hain", **cfg):
        values = {"TTS_CLONE_WAIT_WHILE_LOADING_S": 5}
        values.update(cfg)
        started = time.monotonic()
        with self._cfg(**values), mock.patch.object(self.ttsmod, "HAS_COQUI_TTS", True):
            self.engine._wait_for_clone_start(text)
        return time.monotonic() - started

    def test_a_sentence_waits_for_the_clone_that_is_loading(self):
        with self._loading(ready_after=0.3):
            took = self._wait()
        self.assertGreaterEqual(took, 0.25)
        self.assertLess(took, 3)
        self.assertIsNotNone(self.engine._clone_engine)          # it waited until the clone was up
        self.assertEqual(self.engine._clone_speech_waiting, 0)

    def test_not_past_the_limit(self):
        with self._loading(ready_after=None):
            took = self._wait(TTS_CLONE_WAIT_WHILE_LOADING_S=0.3)
        self.assertLess(took, 2)

    def test_a_stop_ends_the_wait(self):
        threading.Timer(0.2, self.engine.stop).start()
        with self._loading(ready_after=None):
            took = self._wait()
        self.assertLess(took, 2)

    def test_nothing_waits_when_there_is_nothing_to_wait_for(self):
        cases = {"limit 0": {"TTS_CLONE_WAIT_WHILE_LOADING_S": 0}, "no voice sample": {"TTS_CLONE_REFERENCE_PATH": ""}}
        for name, cfg in cases.items():
            with self.subTest(name), self._loading(ready_after=None) as warm:
                self.assertLess(self._wait(**cfg), 0.2)
                warm.assert_not_called()
        self.engine._clone_load_failed = True
        with self._loading(ready_after=None) as warm:
            self.assertLess(self._wait(), 0.2)
            warm.assert_not_called()

    def test_a_clone_already_up_is_not_waited_for(self):
        self.engine._clone_engine = types.SimpleNamespace(alive=True, reference_path=self.reference_path)
        with self._loading(ready_after=None) as warm:
            self.assertLess(self._wait(), 0.2)
            warm.assert_not_called()

    def test_waiting_happens_before_the_watchdog_and_the_playback_lock(self):
        order = []
        with mock.patch.object(self.engine, "_wait_for_clone_start", side_effect=lambda t: order.append("wait")), \
                mock.patch.object(self.engine, "_run_utterance", side_effect=lambda t: order.append(
                    "play, lock held" if self.engine._playback_lock.locked() else "play")):
            self.engine._speak_task("Kal milte hain")
        self.assertEqual(order, ["wait", "play, lock held"])

    def test_fixed_phrases_step_aside_for_a_waiting_sentence(self):
        self.engine._clone_speech_waiting = 1
        with self._cfg(TTS_CLONE_PREWARM=True), mock.patch.object(self.engine, "_clone_render") as render, \
                mock.patch.object(self.engine, "_clone_phrase_cached", return_value=None):
            self.engine._prewarm_clone_phrases()
        render.assert_not_called()


class WebStartTests(unittest.TestCase):
    def test_the_cloned_voice_starts_loading_before_the_brain_is_built(self):
        import webui.bridge as bridge_module
        from database.db_manager import db
        tmp = S.make_tmpdir(self)
        old_db = db.db_path
        db.db_path = os.path.join(tmp, "t.db")
        db.init_db()
        self.addCleanup(setattr, db, "db_path", old_db)
        order = []

        class FakeBrain:
            def __init__(self):
                order.append("brain")

        with mock.patch.object(bridge_module, "SETTINGS_FILE", os.path.join(tmp, "wave_settings.json")), \
                mock.patch.object(bridge_module, "WaveBrain", FakeBrain), \
                mock.patch.object(bridge_module.WaveWebBridge, "_restore_voice_reference",
                                  lambda self, settings: order.append("voice")):
            bridge = bridge_module.WaveWebBridge()
        self.addCleanup(bridge._reminder_worker.stop)
        self.assertEqual(order, ["voice", "brain"])


if __name__ == "__main__":
    unittest.main()
