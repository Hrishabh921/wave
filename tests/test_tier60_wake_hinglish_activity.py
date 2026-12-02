"""
tests/test_tier60_wake_hinglish_activity.py — Tier 60: every wake word wakes
Wave, Hindi speech stays Hinglish, and Activity entries can be deleted.

  * voice/commands.py: while asleep, a wake word also counts at the start of
    a later sentence, after a "Oye"/"Suno", and anywhere in a short
    utterance ("Good Dodo."); Whisper's spellings of the newer wake phrases
    count; "Dodo, Dodo, Dodo" is one call, not a command;
  * voice/stt.py: while asleep, speech that isn't for Wave is not held for
    "the rest of the sentence" (that join swallowed a "Dodo." said next),
    and Whisper writing its own prompt back is dropped
    (voice/transcript_filter.py);
  * voice/language.py: English is decoded with the Roman Hinglish prompt
    too, so Hindi speech isn't translated into English;
  * automation/audit.py + database/db_manager.py: one Activity entry can be
    deleted - from memory and from disk, even before its row was written.

Nothing here opens a microphone, plays a sound or touches the network.

    python -m unittest discover -s tests -p "test_tier60_wake_hinglish_activity.py"
"""
import os
import queue
import time
import unittest
from unittest import mock

import _phase4_support as S  # noqa: E402

from settings.config import config  # noqa: E402
from voice import commands as C  # noqa: E402
from voice import transcript_filter as TF  # noqa: E402
from automation import audit as audit_mod  # noqa: E402
from database.db_manager import db  # noqa: E402

WAKE = ("baby", "babu", "dodo", "suar", "hey wave", "hello wave", "wake up")


def setUpModule():
    # Tier 68: written for Whisper detecting the language - Wave's default is
    # Hinglish now (tests/test_tier68_*.py).
    S.pin_config(STT_LANGUAGE_MODE="auto")


def _asleep(text):
    return C.decide(text, "SLEEPING", WAKE, tts_active=False)


class WakeWordTests(unittest.TestCase):
    def test_every_saved_wake_word_wakes_wave_on_its_own(self):
        for phrase in WAKE:
            for text in (phrase, phrase.title() + ".", phrase.upper() + "!"):
                with self.subTest(text=text):
                    self.assertEqual(_asleep(text).action, C.WAKE)

    def test_every_saved_wake_word_carries_a_command(self):
        for phrase in WAKE:
            with self.subTest(phrase=phrase):
                d = _asleep(f"{phrase.title()}, open Notepad")
                self.assertEqual((d.action, d.text), (C.WAKE_AND_COMMAND, "open Notepad"))

    def test_how_whisper_writes_the_wake_words(self):
        for text in ("Suora.", "Suara.", "Doddo.", "Hey way.", "Hello wav.", "Wakeup.", "Wake-up!"):
            with self.subTest(text=text):
                self.assertEqual(_asleep(text).action, C.WAKE)
        d = _asleep("Suora, open Notepad")
        self.assertEqual((d.action, d.text), (C.WAKE_AND_COMMAND, "open Notepad"))

    def test_a_wake_word_after_another_sentence_still_wakes(self):
        self.assertEqual(_asleep("It is raining today. Dodo.").action, C.WAKE)
        d = _asleep("It is raining today. Dodo, open Notepad")
        self.assertEqual((d.action, d.text), (C.WAKE_AND_COMMAND, "open Notepad"))

    def test_a_call_with_a_word_in_front_wakes(self):
        for text in ("Good Dodo.", "Arre baby", "Oye babu!"):
            with self.subTest(text=text):
                self.assertEqual(_asleep(text).action, C.WAKE)
        for text, rest in (("Oye Dodo, Chrome kholo", "Chrome kholo"), ("Suno babu, volume badhao", "volume badhao"),
                           ("It is raining. Arre Dodo, Chrome kholo", "Chrome kholo")):
            with self.subTest(text=text):
                d = _asleep(text)
                self.assertEqual((d.action, d.text), (C.WAKE_AND_COMMAND, rest))

    def test_calling_twice_is_one_call(self):
        for text in ("Dodo, Dodo, Dodo.", "Baby wake up", "Baby, baby please"):
            with self.subTest(text=text):
                self.assertEqual(_asleep(text).action, C.WAKE)
        d = _asleep("Dodo, Dodo, open Chrome")
        self.assertEqual((d.action, d.text), (C.WAKE_AND_COMMAND, "open Chrome"))
        d = _asleep("Baby, wake up the kids at 7")       # "wake up" here is the command, not a second call
        self.assertEqual((d.action, d.text), (C.WAKE_AND_COMMAND, "wake up the kids at 7"))

    def test_a_wake_word_inside_a_longer_sentence_is_not_a_call(self):
        for text in ("The baby next door was crying all night long", "my friend calls his dog babu at home",
                     "Oh, so that is it"):
            with self.subTest(text=text):
                self.assertEqual(_asleep(text).action, C.IGNORE)

    def test_awake_nothing_changes(self):
        d = C.decide("play baby shark", "AWAKE", WAKE, tts_active=False)
        self.assertEqual((d.action, d.text), (C.COMMAND, "play baby shark"))
        text = "It is raining today. Dodo, open Notepad"
        d = C.decide(text, "AWAKE", WAKE, tts_active=False)
        self.assertEqual((d.action, d.text), (C.COMMAND, text))


class PromptEchoTests(unittest.TestCase):
    PROMPT = "Baby, Babu, Dodo, Hey Wave. Haan, theek hai. Wave, Chrome kholo. Chrome, YouTube, Spotify, Notepad."

    def test_whisper_writing_its_prompt_back_is_an_echo(self):
        for text in ("Baby, Dodo, Chrome, YouTube, Spotify.", "Dodo, Chrome, YouTube, Notepad, Spotify, Baby."):
            with self.subTest(text=text):
                self.assertTrue(TF.is_prompt_echo(text, self.PROMPT))

    def test_the_style_prompt_said_back_word_for_word_is_an_echo(self):
        import voice.language as L  # noqa: PLC0415
        prompt = "Baby, Dodo. " + L.HINGLISH_PROMPT
        self.assertTrue(TF.is_prompt_echo("Haan, theek hai. Wave, Chrome kholo.", prompt))
        self.assertTrue(TF.is_prompt_echo("Wave, Chrome kholo. Volume badhao. Kal subah yaad dilana.", prompt))
        for text in ("Chrome kholo.", "Wave, Chrome kholo", "Volume badhao.", "Kal subah yaad dilana.",
                     "Haan, theek hai, Chrome kholo.", "Haan theek hai, Chrome kholo aur volume badhao."):
            with self.subTest(text=text):
                self.assertFalse(TF.is_prompt_echo(text, prompt))

    def test_real_speech_is_not(self):
        for text in ("Hey Wave.", "Dodo.", "Baby, play Kesariya on YouTube", "Haan, theek hai, Chrome kholo.",
                     "Dodo, Dodo, Dodo, Dodo.", "Hello, hello, hello, hello.", "9, 2, 3, 4, 5, 6.", ""):
            with self.subTest(text=text):
                self.assertFalse(TF.is_prompt_echo(text, self.PROMPT))
        self.assertFalse(TF.is_prompt_echo("Baby, Dodo, Chrome, YouTube.", None))

    def test_an_echo_never_reaches_the_brain(self):
        import voice.stt as stt_mod  # noqa: PLC0415
        echo = "Baby, Dodo, Chrome, YouTube, Spotify."

        class Seg:
            text, avg_logprob, no_speech_prob, compression_ratio, start, end = echo, -0.2, 0.0, 1.0, 0.0, 1.5

        class Model:
            def transcribe(self, audio, **kw):
                return [Seg()], type("I", (), {"language": "en", "language_probability": 0.9})()

        audio = type("A", (), {"get_raw_data": lambda self, **kw: b"\x00\x00" * 16000})()
        engine = stt_mod.stt_engine
        old = engine.wake_hint
        self.addCleanup(setattr, engine, "wake_hint", old)
        engine.wake_hint = "Baby, Dodo."
        with mock.patch.object(engine, "_get_whisper_model", return_value=Model()), \
                mock.patch.object(stt_mod.vocabulary, "vocabulary_hint", return_value="Chrome, YouTube, Spotify."):
            self.assertEqual(engine._recognize_with_whisper(audio), "")


class _Utt:
    def __init__(self, text):
        self.text = text
        self.pcm = b"\x00\x00" * 160
        self.sample_rate = 16000
        self.speech_end = time.monotonic()
        self.ended_at = time.monotonic()
        self.duration_s = 1.0
        self.snr_db = 20.0
        self.truncated = False


class _Engine:
    """A capture engine whose next utterances are scripted."""

    def __init__(self, parts):
        self.parts = list(parts)
        self.waits = []
        self.speaking = False

    def next_utterance(self, timeout):
        self.waits.append(timeout)
        if self.parts:
            return _Utt(self.parts.pop(0))
        time.sleep(min(timeout, 0.05))
        return None


class NoJoinWhileAsleepTests(unittest.TestCase):
    def setUp(self):
        import voice.stt as stt_mod  # noqa: PLC0415
        self.stt_mod = stt_mod
        self.stt = stt_mod.stt_engine
        for p in (mock.patch.object(config, "STT_CONTINUATION_WAIT_S", 0.3),
                  mock.patch.object(config, "STT_CONTINUATION", True),
                  mock.patch.object(self.stt, "wake_phrases", list(WAKE))):
            p.start()
            self.addCleanup(p.stop)

    def _first(self, text):
        t = self.stt_mod.Transcript(text, engine="whisper")
        t.confidence = 0.9
        return t

    def test_speech_that_is_not_for_wave_is_not_held(self):
        engine = _Engine(["Dodo."])
        with mock.patch.object(self.stt, "_gate_and_recognize") as recognize:
            out = self.stt._continue_unfinished(engine, self._first("It is raining today and"))
        self.assertEqual(str(out), "It is raining today and")
        self.assertEqual(engine.waits, [])            # nothing waited for: "Dodo." arrives on its own
        recognize.assert_not_called()

    def test_a_sentence_for_wave_still_gets_its_rest(self):
        def recognize(audio, wake_gate, tts_overlap, timing, audio_s=None, snr_db=None):
            t = self.stt_mod.Transcript("call the bank.", engine="whisper")
            t.confidence = 0.8
            return t
        with mock.patch.object(self.stt, "_gate_and_recognize", side_effect=recognize):
            out = self.stt._continue_unfinished(_Engine(["part 2"]), self._first("Dodo, remind me to"))
        self.assertEqual(str(out), "Dodo, remind me to call the bank.")

    def test_when_the_wake_word_model_fired_the_rest_is_joined(self):
        def recognize(audio, wake_gate, tts_overlap, timing, audio_s=None, snr_db=None):
            return self.stt_mod.Transcript("call the bank.", engine="whisper")
        first = self.stt_mod.Transcript("remind me to", wake_detected=True, engine="whisper")
        with mock.patch.object(self.stt, "_gate_and_recognize", side_effect=recognize):
            out = self.stt._continue_unfinished(_Engine(["part 2"]), first)
        self.assertEqual(str(out), "remind me to call the bank.")

    def test_awake_everything_unfinished_is_still_joined(self):
        def recognize(audio, wake_gate, tts_overlap, timing, audio_s=None, snr_db=None):
            return self.stt_mod.Transcript("call the bank.", engine="whisper")
        with mock.patch.object(self.stt, "wake_phrases", None), \
                mock.patch.object(self.stt, "_gate_and_recognize", side_effect=recognize):
            out = self.stt._continue_unfinished(_Engine(["part 2"]), self._first("remind me to"))
        self.assertEqual(str(out), "remind me to call the bank.")


class HinglishPromptTests(unittest.TestCase):
    def setUp(self):
        import voice.language as L  # noqa: PLC0415
        self.L = L

    def test_english_gets_the_roman_hinglish_prompt_too(self):
        tr = self.L.LanguageTracker()
        self.assertEqual(tr.initial_prompt(), self.L.HINGLISH_PROMPT)        # nothing heard yet
        tr.observe("please read me the news today")
        self.assertEqual(tr.current, self.L.EN)
        self.assertEqual(tr.initial_prompt(), self.L.HINGLISH_PROMPT)
        self.assertEqual(tr.whisper_language(), "en")
        tr.observe("मुझे कल याद दिलाना")
        self.assertEqual(tr.initial_prompt(), self.L.HINDI_PROMPT)

    def test_the_setting_turns_it_off_for_english_only(self):
        tr = self.L.LanguageTracker()
        with mock.patch.object(config, "STT_HINGLISH_PROMPT", False):
            self.assertIsNone(tr.initial_prompt())
            tr.observe("volume badhao yaar")
            self.assertEqual(tr.initial_prompt(), self.L.HINGLISH_PROMPT)    # Hinglish itself keeps it

    def test_whisper_is_told_english_with_the_hinglish_prompt(self):
        import voice.stt as stt_mod  # noqa: PLC0415
        captured = {}

        class Seg:
            text, avg_logprob, no_speech_prob, compression_ratio, start, end = "Kya kar rahe ho?", -0.2, 0.0, 1.0, 0.0, 1.5

        class Model:
            def transcribe(self, audio, **kw):
                captured.update(kw)
                return [Seg()], type("I", (), {"language": "en", "language_probability": 1.0})()

        audio = type("A", (), {"get_raw_data": lambda self, **kw: b"\x00\x00" * 16000})()
        engine = stt_mod.stt_engine
        tracker = stt_mod.language.tracker
        tracker.reset()
        self.addCleanup(tracker.reset)
        old = engine.wake_hint
        self.addCleanup(setattr, engine, "wake_hint", old)
        engine.wake_hint = None
        tracker.observe("please read me the news today")
        with mock.patch.object(engine, "_get_whisper_model", return_value=Model()), \
                mock.patch.object(stt_mod.vocabulary, "vocabulary_hint", return_value=""):
            self.assertEqual(engine._recognize_with_whisper(audio), "Kya kar rahe ho?")
        self.assertEqual((captured["language"], captured["initial_prompt"]), ("en", stt_mod.language.HINGLISH_PROMPT))


class _ManualWriter:
    """BackgroundDbWriter stand-in that runs the queued jobs only when told."""

    def __init__(self):
        self.jobs = []

    def submit(self, job):
        self.jobs.append(job)

    def submit_and_wait(self, job, timeout=5.0):
        self.run()
        job()

    def run(self):
        while self.jobs:
            self.jobs.pop(0)()

    def flush(self, timeout=5.0):
        self.run()
        return True

    def start(self):
        pass

    def stop(self):
        pass

    def is_alive(self):
        return True


class ActivityDeleteTests(unittest.TestCase):
    def setUp(self):
        old = db.db_path
        db.db_path = os.path.join(S.make_tmpdir(self), "t.db")
        db.init_db()
        self.addCleanup(setattr, db, "db_path", old)
        self.writer = _ManualWriter()
        self.audit = audit_mod.Audit(store=audit_mod.DbStore(dbm=db, writer=self.writer), persist_enabled=lambda: True)
        self.events = []
        self.audit.add_listener(lambda event, rec: self.events.append((event, rec.tool if rec else None)))

    def _record(self, tool, result):
        with self.audit.action(tool, {"name": tool}, source="ui") as act:
            act.ok(result)

    def _on_disk(self):
        return [r["result"] for r in db.get_recent_actions(50)]

    def test_one_entry_goes_from_the_list_and_from_disk(self):
        for n in (1, 2, 3):
            self._record("create_folder", f"made folder {n}")
        self.writer.run()
        middle = next(r for r in self.audit.recent() if r.result == "made folder 2")
        self.assertGreater(middle.id, 0)
        self.assertTrue(self.audit.delete(middle.id))
        self.writer.run()
        self.assertEqual([r.result for r in self.audit.recent()], ["made folder 3", "made folder 1"])
        self.assertEqual(self._on_disk(), ["made folder 3", "made folder 1"])
        self.assertIn(("deleted", "create_folder"), self.events)

    def test_an_entry_deleted_before_its_row_was_written_does_not_come_back(self):
        self._record("open_app", "opened notepad")
        rec = self.audit.recent()[0]
        self.assertLess(rec.id, 0)                       # its INSERT is still queued
        self.assertTrue(self.audit.delete(rec.id))
        self.writer.run()                                # INSERT, then the DELETE behind it
        self.assertEqual(self._on_disk(), [])
        reloaded = audit_mod.Audit(store=audit_mod.DbStore(dbm=db, writer=_ManualWriter()))
        self.assertEqual(reloaded.recent(), [])

    def test_deleting_works_with_history_saving_off(self):
        self._record("create_folder", "made folder a")
        self.writer.run()
        off = audit_mod.Audit(store=audit_mod.DbStore(dbm=db, writer=self.writer), persist_enabled=lambda: False)
        rec = off.recent()[0]
        self.assertTrue(off.delete(rec.id))
        self.writer.run()
        self.assertEqual(self._on_disk(), [])

    def test_an_unknown_id_is_refused(self):
        self.assertFalse(self.audit.delete(12345))
        self.assertNotIn("deleted", [e for e, _ in self.events])

    def test_its_undo_goes_with_it(self):
        with self.audit.action("delete_file", {"path": "x.txt"}, source="ui") as act:
            act.set_undo("restore_file", {"trash_id": "t1"}, label="Restore 'x.txt'")
            act.ok("Deleted x.txt")
        rec = self.audit.last_reversible()
        self.assertIsNotNone(rec)
        self.audit.delete(rec.id)
        self.assertIsNone(self.audit.last_reversible())
        self.assertIsNone(self.audit.get(rec.id))

    def test_the_memory_store_deletes_too(self):
        audit = audit_mod.Audit(store=audit_mod.MemoryStore())
        with audit.action("open_app", {"name": "x"}, source="ui") as act:
            act.ok("opened x")
        rec = audit.recent()[0]
        self.assertTrue(audit.delete(rec.id))
        self.assertEqual(audit.recent(), [])


if __name__ == "__main__":
    unittest.main()
