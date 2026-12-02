"""Tier 68 - Dodo full screen, a clear cloned voice, Wave in Hinglish.

The owner, after Tier 67:
  * as soon as Wave runs, Dodo should fill the whole screen with just a
    button in the corner that opens the dashboard; then only the dashboard
    shows (with Dodo on it) - the small floating avatar window goes;
  * the cloned voice has a strange noise and sounds cracked ("fati fati") -
    make it clear;
  * make Wave talk in Hinglish, and understand the owner's Hinglish.

All silent and offline: made-up audio built here, fake windows, fake model.
"""
import io
import json
import os
import sys
import types
import unittest
from unittest import mock

import numpy as np

import _phase4_support as S
import test_tier25_voice_clone as t25
from test_tier66_web_avatar_companion import FakeWindow, make_bridge

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RATE = 24000


def voice_like(seconds, noise=0.0, f0=200.0, peak=0.5, seed=0, rate=RATE):
    """A made-up voiced sound: harmonics of f0 (falling 1/k), plus white
    noise `noise` times as strong as the harmonics' peak."""
    t = np.arange(int(seconds * rate)) / rate
    x = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 12))
    x = x / np.max(np.abs(x)) * peak
    if noise:
        x = x + noise * peak * np.random.default_rng(seed).standard_normal(len(t))
    return x.astype(np.float32)


# ----------------------------------------------------------- Dodo full screen
class DodoTakesTurnsWithTheDashboardTests(unittest.TestCase):
    def setUp(self):
        self.bridge, self.bridge_module = make_bridge(self)
        self.main, self.dodo = FakeWindow(), FakeWindow()
        self.bridge._window = self.main
        self.bridge.set_companion(self.dodo)

    def test_the_button_hides_dodo_and_shows_the_dashboard(self):
        self.bridge._window_hidden = True
        self.assertEqual(self.bridge.companion_show_dashboard()["result"], "Dashboard khol diya.")
        self.assertEqual(self.main.calls, ["show", "restore"])
        self.assertEqual(self.dodo.calls, ["hide"])
        self.assertFalse(self.bridge._window_hidden)

    def test_hiding_the_dashboard_brings_dodo_back_first(self):
        order = []
        self.main.hide = lambda: order.append("dashboard hidden")
        self.dodo.show = lambda: order.append("dodo shown")
        self.assertEqual(self.bridge._hide_dashboard(), "Dashboard chhupa diya.")
        self.assertEqual(order, ["dodo shown", "dashboard hidden"])
        self.assertTrue(self.bridge._window_hidden)

    def test_a_closed_dodo_window_is_opened_again_when_the_dashboard_hides(self):
        self.bridge.set_companion(None)
        opened = []
        self.bridge._open_companion = lambda: opened.append(1) or self.bridge.set_companion(FakeWindow())
        with mock.patch.object(self.bridge_module.avatar_rig, "load_manifest", return_value={"width": 1}):
            self.bridge._hide_dashboard()
        self.assertEqual(opened, [1])
        self.assertIsNotNone(self.bridge._companion)

    def test_without_an_avatar_the_dashboard_just_hides(self):
        self.bridge.set_companion(None)
        self.bridge._open_companion = opener = mock.Mock()
        with mock.patch.object(self.bridge_module.avatar_rig, "load_manifest", return_value=None):
            self.bridge._hide_dashboard()
        opener.assert_not_called()
        self.assertEqual(self.main.calls, ["hide"])

    def test_alt_f4_on_dodo_opens_the_dashboard_rather_than_leave_no_window(self):
        self.bridge._window_hidden = True
        self.bridge._companion_closed(self.dodo)
        self.assertIsNone(self.bridge._companion)
        self.assertEqual(self.main.calls, ["show", "restore"])

    def test_dodo_closing_as_wave_quits_or_an_old_window_closing_does_nothing(self):
        self.bridge._window_hidden = True
        self.bridge._companion_closed(FakeWindow())             # not the current one
        self.assertIs(self.bridge._companion, self.dodo)
        self.bridge._shutting_down = True
        self.bridge._companion_closed(self.dodo)
        self.assertEqual(self.main.calls, [])

    def test_ctrl_alt_w_switches_between_them(self):
        self.bridge._window_hidden = True
        self.bridge._toggle_window_visibility()
        self.assertEqual((self.main.calls, self.dodo.calls), (["show", "restore"], ["hide"]))
        self.bridge._toggle_window_visibility()
        self.assertEqual((self.main.calls[-1], self.dodo.calls[-1]), ("hide", "show"))

    def test_the_dashboard_behind_dodo_opens_on_its_dodo_page(self):
        with mock.patch.object(self.bridge, "get_capabilities", return_value={"ok": True}):
            self.assertEqual(self.bridge.get_bootstrap()["start_page"], "home")
            self.bridge._start_on_dodo = True
            self.assertEqual(self.bridge.get_bootstrap()["start_page"], "dodo")


class AppStartTests(unittest.TestCase):
    def test_dodo_opens_full_screen_and_the_dashboard_waits_on_her_page(self):
        created = []

        def create_window(title, **kw):
            w = FakeWindow(title=title, **kw)
            created.append(w)
            return w

        fake_webview = types.ModuleType("webview")
        fake_webview.create_window = create_window
        fake_webview.screens = []
        seen = {}

        class FakeBridge:
            def __init__(self):
                self._reminder_worker = mock.Mock()
                self._companion = None
                seen["bridge"] = self

            def avatar_startup_plan(self):
                return {"companion": True, "dashboard_hidden": True}

            def set_window(self, w):
                self._window = w

            def set_companion(self, w):
                self._companion = w

            def register_dashboard_controller(self, on=True):
                pass

            cancel_reply = _shutdown_services = lambda self: None

        def start(*a, **k):
            bridge = seen["bridge"]
            seen["start_on_dodo"] = bridge._start_on_dodo
            for fn in created[0].events.closing:
                fn()
            seen["shutting_down_before_dodo_closed"] = bridge._shutting_down and "destroy" in created[1].calls

        fake_webview.start = start
        import webui.app as app
        import webui.bridge as bridge_module
        with mock.patch.dict(sys.modules, {"webview": fake_webview}), \
                mock.patch.object(bridge_module, "WaveWebBridge", FakeBridge), \
                mock.patch.object(app, "_work_area", return_value=(0.0, 0.0, 1536.0, 825.6)):
            app.run()
        dashboard, dodo = created
        self.assertTrue(dashboard.kw["hidden"])
        self.assertTrue(dodo.kw["fullscreen"])
        self.assertTrue(seen["start_on_dodo"])
        self.assertTrue(seen["shutting_down_before_dodo_closed"])


class DodoPageTests(unittest.TestCase):
    def _read(self, *parts):
        with open(os.path.join(REPO, "webui", "static", *parts), encoding="utf-8") as f:
            return f.read()

    def test_esc_opens_the_dashboard_after_closing_an_open_menu(self):
        js = self._read("js", "companion.js")
        self.assertIn('if (e.key !== "Escape") return;', js)
        self.assertIn('if (!menu.classList.contains("hidden")) closeMenu();\n        else openDashboard();', js)

    def test_the_corner_button_says_what_it_does(self):
        self.assertIn(">Open Dashboard</button>", self._read("companion.html"))

    def test_the_dashboard_page_starts_where_the_bridge_says(self):
        self.assertIn('stack.index = b && b.start_page === "dodo" ? IDX.DODO : IDX.HOME;', self._read("js", "app.js"))


# ------------------------------------------------------------ a clear voice
class MeasuringTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_clarity
        self.cc = clone_clarity

    def test_noise_makes_a_voice_measure_rougher(self):
        clean = self.cc.voicing_hnr(voice_like(2.0), RATE)
        rough = self.cc.voicing_hnr(voice_like(2.0, noise=0.6), RATE)
        self.assertGreater(clean, rough + 3)
        self.assertTrue(np.isnan(self.cc.voicing_hnr(np.zeros(RATE), RATE)))

    def test_the_rough_ends_of_a_sample_are_left_out(self):
        x = np.concatenate([voice_like(3, noise=0.8, seed=1), voice_like(15), voice_like(3, noise=0.8, seed=2)])
        self.assertEqual(self.cc.clearest_parts(x, RATE), [(3 * RATE, 18 * RATE)])

    def test_an_even_or_short_sample_is_kept_whole(self):
        even = voice_like(21)
        self.assertEqual(self.cc.clearest_parts(even, RATE), [(0, len(even))])
        short = np.concatenate([voice_like(3, noise=0.8), voice_like(5)])
        self.assertEqual(self.cc.clearest_parts(short, RATE), [(0, len(short))])

    def test_at_least_keep_s_seconds_stay(self):
        x = np.concatenate([voice_like(6), voice_like(6, noise=0.8, seed=3)])      # 6 s clear: too little
        self.assertEqual(self.cc.clearest_parts(x, RATE, keep_s=9.0), [(0, 9 * RATE)])


class ClearestPartsOfALongSampleTests(unittest.TestCase):
    """Tier 69: a long sample - the owner's whole voice note - gives the
    clone its clearest stretches from anywhere in it, not just its middle."""

    def setUp(self):
        from voice import clone_clarity
        self.cc = clone_clarity

    def test_the_clearest_stretches_up_to_want_s_in_time_order(self):
        rough = lambda seed: voice_like(6, noise=0.8, seed=seed)               # noqa: E731
        x = np.concatenate([voice_like(6), rough(1), voice_like(6), rough(2), voice_like(6)])
        runs = self.cc.clearest_parts(x, RATE, want_s=12.0)
        self.assertEqual(sum(b - a for a, b in runs), 12 * RATE)
        self.assertEqual(runs, sorted(runs))
        clear = [(0, 6 * RATE), (12 * RATE, 18 * RATE), (24 * RATE, 30 * RATE)]
        for a, b in runs:
            self.assertTrue(any(lo <= a and b <= hi for lo, hi in clear), (a / RATE, b / RATE))

    def test_never_more_than_want_s(self):
        runs = self.cc.clearest_parts(voice_like(60), RATE, want_s=24.0)
        self.assertEqual(sum(b - a for a, b in runs), 24 * RATE)

    def test_the_stretches_join_without_a_click(self):
        x = np.concatenate([np.full(RATE, 0.5, dtype=np.float32), np.full(RATE, -0.5, dtype=np.float32)])
        joined = self.cc.assemble(x, [(0, RATE // 2), (RATE + RATE // 2, 2 * RATE)], RATE, fade_s=0.02)
        self.assertEqual(len(joined), RATE - int(0.02 * RATE))
        self.assertLess(float(np.max(np.abs(np.diff(joined)))), 0.06)              # a ramp, not a jump
        np.testing.assert_array_equal(self.cc.assemble(x, [(0, len(x))], RATE), x)

    def test_a_band_of_harmonics_is_voice_and_a_band_of_hiss_is_not(self):
        x = voice_like(3.0, noise=0.05)                 # harmonics stop at 2.2 kHz
        p = self.cc.band_periodicity(x, RATE, [500, 5000])
        self.assertGreater(p[500], 0.8)
        self.assertLess(p[5000], 0.3)


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_clarity
        self.cc = clone_clarity
        self.flat = dict(clone_clarity.SPEECH_SPECTRUM)

    def test_normal_speech_is_left_alone(self):
        gains = self.cc.correction(self.flat, {c: 0.9 for c in self.flat})
        self.assertTrue(all(abs(g) < 0.01 for g in gains.values()), gains)

    def test_a_boomy_peak_is_cut_but_a_low_dip_never_filled(self):
        levels = dict(self.flat)
        levels[250] += 15
        levels[160] -= 15
        gains = self.cc.correction(levels, {c: 0.9 for c in self.flat})
        self.assertLess(gains[250], -4)
        self.assertGreaterEqual(min(gains.values()), -self.cc.MAX_CUT_DB - 1e-9)
        self.assertLessEqual(gains[160], 0.0)

    def test_a_dip_is_lifted_only_as_far_as_the_band_is_voice(self):
        levels = dict(self.flat)
        levels[3150] -= 12
        voiced = {c: 0.9 for c in self.flat}
        voice = self.cc.correction(levels, voiced)
        hiss = self.cc.correction(levels, dict(voiced) | {3150: 0.15})
        self.assertGreater(voice[3150], 4)
        self.assertLessEqual(voice[3150], self.cc.MAX_BOOST_DB)
        self.assertLess(hiss[3150], 1)

    def test_a_profile_without_gains_changes_no_tone(self):
        self.assertIsNone(self.cc.Profile({}).fir(RATE))
        self.assertEqual(len(self.cc.Profile({1000: -3.0, 3150: 4.0}).fir(RATE)), self.cc.FIR_TAPS)


class PolishTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_clarity
        self.cc = clone_clarity

    def test_one_steady_level_with_the_peaks_held_under_the_ceiling(self):
        for peak in (0.99, 0.1):
            y = self.cc.polish(voice_like(2.0, peak=peak), RATE, self.cc.Profile({1000: -6.0, 2500: 3.0}))
            self.assertEqual(y.dtype, np.float32)
            self.assertLessEqual(float(np.max(np.abs(y))), self.cc.PEAK_CEILING + 1e-6)
            level = 20 * np.log10(np.sqrt(np.mean(self.cc._voiced(y.astype(np.float64), RATE) ** 2)))
            self.assertAlmostEqual(level, self.cc.TARGET_DBFS, delta=2.0)

    def test_no_click_at_either_end(self):
        y = self.cc.polish(voice_like(1.0, peak=0.9), RATE)
        self.assertLess(abs(float(y[0])), 1e-3)
        self.assertLess(abs(float(y[-1])), 1e-3)

    def test_rumble_below_the_high_pass_is_gone(self):
        t = np.arange(RATE) / RATE
        x = (0.3 * np.sin(2 * np.pi * 40 * t) + voice_like(1.0, peak=0.3)).astype(np.float32)
        y = self.cc.polish(x, RATE)
        spec_in, spec_out = np.abs(np.fft.rfft(x)), np.abs(np.fft.rfft(y))
        freqs = np.fft.rfftfreq(len(x), 1 / RATE)
        low = (freqs > 30) & (freqs < 50)
        self.assertLess(spec_out[low].sum() / spec_out.sum(), 0.25 * spec_in[low].sum() / spec_in.sum())

    def test_tiny_clips_and_silence_pass_through(self):
        tiny = np.array([0.0, 0.5, -0.5, 1.0, -1.0], dtype=np.float32)
        np.testing.assert_array_equal(self.cc.polish(tiny, RATE), tiny)
        silence = np.zeros(RATE, dtype=np.float32)
        np.testing.assert_array_equal(self.cc.polish(silence, RATE), silence)


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_clarity
        self.cc = clone_clarity
        self.tmp = S.make_tmpdir(self)
        self.path = os.path.join(self.tmp, "clarity.json")

    def test_it_learns_from_the_clones_own_voice_and_keeps_it(self):
        cal = self.cc.Calibration(self.path, "voice A")
        chunks = [voice_like(2.0, seed=i) for i in range(7)]
        results = [cal.add(c, RATE) for c in chunks]
        self.assertTrue(all(r is None for r in results[:5]))              # 10 s of voice: not yet
        self.assertIsInstance(results[6], self.cc.Profile)
        with open(self.path, encoding="utf-8") as f:
            kept = json.load(f)
        self.assertEqual((kept["version"], kept["signature"]), (self.cc.VERSION, "voice A"))
        again = self.cc.Calibration(self.path, "voice A")
        self.assertEqual(again.profile.gains, cal.profile.gains)
        self.assertEqual(again.profile_id, cal.profile_id)
        self.assertIsNone(self.cc.Calibration(self.path, "voice B").profile)

    def test_tiny_clips_teach_it_nothing(self):
        cal = self.cc.Calibration(self.path, "voice A")
        for _ in range(100):
            self.assertIsNone(cal.add(np.ones(5, dtype=np.float32), RATE))
        self.assertFalse(os.path.exists(self.path))


class CloneSpeaksClearTests(t25._BaseCloneTestCase):
    def _engine_saying(self, samples):
        class _Engine:
            alive = True
            reference_path = self.reference_path

            def synthesize(self, text, lang):
                return samples, RATE
        return _Engine()

    def _render(self, samples, **cfg):
        tmp = S.make_tmpdir(self)
        with self._cfg(**cfg), \
                mock.patch.object(self.engine, "_get_clone_engine", return_value=self._engine_saying(samples)), \
                mock.patch.object(self.engine, "_clone_phrase_dir", return_value=tmp):
            return self.engine._clone_render("Theek hai", self.ttsmod.language.HINGLISH, self.engine._interrupt_gen)

    def test_each_sentence_is_polished(self):
        from voice import clone_clarity
        pcm, rate = self._render(voice_like(1.5, peak=0.99))
        self.assertEqual(rate, RATE)
        self.assertLessEqual(int(np.max(np.abs(pcm))), int(clone_clarity.PEAK_CEILING * 32767) + 1)

    def test_the_setting_turns_it_off(self):
        pcm, _ = self._render(voice_like(1.5, peak=0.99), TTS_CLONE_CLARITY=False)
        self.assertGreater(int(np.max(np.abs(pcm))), int(0.98 * 32767))

    def test_after_enough_speech_the_learned_filter_is_used_and_kept_phrases_change_key(self):
        from voice import clone_clarity
        tmp = S.make_tmpdir(self)
        lang = self.ttsmod.language.HINGLISH
        with self._cfg(), mock.patch.object(clone_clarity, "CALIBRATION_SECONDS", 1.0), \
                mock.patch.object(self.engine, "_clone_phrase_dir", return_value=tmp), \
                mock.patch.object(self.engine, "_get_clone_engine", return_value=self._engine_saying(voice_like(1.5))):
            before = self.engine._clone_phrase_key("Theek hai", lang)
            self.engine._clone_render("Theek hai", lang, self.engine._interrupt_gen)
            self.assertIsNotNone(self.engine._clarity.profile)
            self.assertNotEqual(self.engine._clone_phrase_key("Theek hai", lang), before)
            self.assertTrue(any(name.startswith("clarity_") for name in os.listdir(tmp)))

    def test_the_clone_process_gets_the_voice_settings(self):
        with self._cfg(TTS_CLONE_TEMPERATURE=0.0, TTS_CLONE_TRIM_REFERENCE=False):
            self.assertEqual(self.engine._clone_voice_settings(), {"temperature": None, "trim_reference": False})
        with self._cfg(TTS_CLONE_TEMPERATURE=0.65, TTS_CLONE_TRIM_REFERENCE=True):
            self.assertEqual(self.engine._clone_voice_settings(), {"temperature": 0.65, "trim_reference": True})


class CloneProcessTests(unittest.TestCase):
    def test_the_worker_is_told_the_settings_and_runs_below_normal_priority(self):
        from voice import clone_client
        proc = clone_client.CloneVoiceProcess("xtts_v2", "voice.wav", device="cpu", temperature=0.65,
                                              trim_reference=True, log_path=os.path.join(S.make_tmpdir(self), "l.log"))
        with mock.patch.object(clone_client.clone_licence, "accepted", return_value=None), \
                mock.patch.object(clone_client.subprocess, "Popen", side_effect=OSError("simulated")) as popen:
            with self.assertRaises(clone_client.CloneProcessError):
                proc.start(timeout=1)
        command = popen.call_args[0][0]
        self.assertEqual(command[-3:], ["--temperature", "0.65", "--trim-reference"])
        if sys.platform == "win32":
            self.assertTrue(popen.call_args[1]["creationflags"] & clone_client.subprocess.BELOW_NORMAL_PRIORITY_CLASS)

    def test_the_worker_hands_them_to_the_voice_before_it_learns_the_sample(self):
        from voice import clone_worker
        seen = {}

        class _Voice:
            device, sample_rate, temperature, trim_reference = "cpu", RATE, None, False

            def set_reference(self, path):
                seen.update(temperature=self.temperature, trim=self.trim_reference)

        out = io.BytesIO()
        code = clone_worker.main(["--model", "xtts", "--reference", "voice.wav", "--device", "cpu",
                                  "--temperature", "0.65", "--trim-reference"],
                                 stdin=io.BytesIO(b""), stdout=out, load=lambda name, device: _Voice())
        self.assertEqual(code, 0)
        self.assertEqual(seen, {"temperature": 0.65, "trim": True})


class _FakeXtts:
    def __init__(self):
        self.config = types.SimpleNamespace(max_ref_len=30, sound_norm_refs=False, gpt_cond_len=30,
                                            gpt_cond_chunk_len=4, temperature=0.75, length_penalty=1.0,
                                            repetition_penalty=5.0, top_k=50, top_p=0.85)
        self.lengths, self.calls = [], []

    def get_speaker_embedding(self, audio, sample_rate):
        self.lengths.append(audio.shape[1])
        return "speaker"

    def get_gpt_cond_latents(self, audio, sample_rate, length, chunk_length):
        return "gpt"

    def inference(self, text, language, gpt, speaker, **kw):
        self.calls.append(kw)
        return {"wav": np.zeros(3, dtype=np.float32)}


class XttsVoiceTests(unittest.TestCase):
    def setUp(self):
        from voice import clone_xtts
        tmp = S.make_tmpdir(self)
        self.sample = os.path.join(tmp, "voice.wav")
        with open(self.sample, "wb") as f:
            f.write(b"RIFF")
        self.model = _FakeXtts()
        rate = clone_xtts.COND_SAMPLE_RATE
        audio = np.concatenate([voice_like(3, noise=0.8, seed=5, rate=rate), voice_like(15, rate=rate),
                                voice_like(3, noise=0.8, seed=6, rate=rate)])[None, :]
        self.voice = clone_xtts.XttsVoice(self.model, RATE, "cpu", loader=lambda path, r: audio)

    def test_the_temperature_replaces_the_models_own(self):
        self.voice.temperature = 0.65
        self.voice.set_reference(self.sample)
        self.voice.synthesize("Kal milte hain", "en")
        self.assertEqual(self.model.calls[0]["temperature"], 0.65)
        self.assertEqual(self.model.calls[0]["top_p"], 0.85)

    def test_the_rough_ends_are_left_out_of_what_the_voice_is_learned_from(self):
        from voice import clone_xtts
        self.voice.trim_reference = True
        self.voice.set_reference(self.sample)
        self.assertEqual(self.model.lengths, [15 * clone_xtts.COND_SAMPLE_RATE])


class AudioOutputTests(unittest.TestCase):
    def test_a_device_running_dry_is_counted_and_logged(self):
        from voice import audio_out
        out = audio_out.PersistentOutput(mock.Mock(), samplerate=RATE)
        buf = np.zeros((480, 1), dtype=np.int16)
        out._callback(buf, 480, None, types.SimpleNamespace(output_underflow=True))
        out._callback(buf, 480, None, None)
        self.assertEqual(out.underflows, 1)


# ---------------------------------------------------------------- Hinglish
class ReplyLanguageTests(unittest.TestCase):
    def setUp(self):
        from brain import reply_language
        from settings.config import config
        self.rl, self.config = reply_language, config

    def _pref(self, value):
        return mock.patch.object(self.config, "REPLY_LANGUAGE", value)

    def test_hinglish_is_the_default_whatever_the_request_was_in(self):
        with self._pref("hinglish"):
            self.assertEqual([self.rl.for_turn(x) for x in ("en", "hi", "hinglish")], ["hinglish"] * 3)
        with self._pref("something else"):
            self.assertEqual(self.rl.preference(), "hinglish")

    def test_match_answers_in_the_requests_own_language(self):
        with self._pref("match"):
            self.assertEqual([self.rl.for_turn(x) for x in ("en", "hi", "hinglish", "")],
                             ["en", "hi", "hinglish", "en"])

    def test_the_system_prompt_asks_for_hinglish_even_for_english(self):
        from brain import style_profile as sp
        profile = sp.StyleProfile(path=os.path.join(S.make_tmpdir(self), "style.json"))
        with self._pref("hinglish"):
            line = profile.style_lines("what is the capital of France?")
            self.assertIn("Reply in Hinglish", line)
            self.assertIn("never in Devanagari", line)
            self.assertIn("Reply in Hinglish", profile.style_lines("आज मौसम कैसा है"))
        with self._pref("english"):
            self.assertIn("Reply in English", profile.style_lines("mujhe kal yaad dilana"))
        with self._pref("match"):
            self.assertEqual(profile.style_lines("what is the capital of France?"), "")

    def test_the_tool_results_pass_follows_the_style_section(self):
        from brain import groq_core
        self.assertIn("the language the STYLE section above asks for", groq_core.TOOL_RESULT_GUIDANCE)

    def test_exact_answers_and_the_confirmation_question_speak_hinglish(self):
        from brain import exact_answers
        from brain.confirm_gate import pending_message
        from brain.groq_core import WaveBrain
        with self._pref("hinglish"):
            self.assertEqual(exact_answers.answer("what is 15% of 2400?"), "2400 ka 15 percent 360 hai.")
            fake = types.SimpleNamespace(_route_tls=types.SimpleNamespace(language="en"))
            lang = WaveBrain._turn_language(fake)
            self.assertEqual(lang, "hinglish")
            self.assertIn("haan", pending_message("delete_file", {"filename": "notes.txt"}, lang).lower())
        with self._pref("match"):
            self.assertEqual(exact_answers.answer("what is 15% of 2400?"), "15% of 2400 is 360.")


class SpeechIsWrittenInRomanLettersTests(unittest.TestCase):
    def setUp(self):
        from settings.config import config
        from voice import language
        self.L, self.config = language, config

    def _mode(self, value):
        return mock.patch.object(self.config, "STT_LANGUAGE_MODE", value)

    def test_hinglish_mode_decodes_roman_from_the_first_word_and_stays_there(self):
        tracker = self.L.LanguageTracker()
        with self._mode("hinglish"):
            self.assertEqual(tracker.whisper_language(), "en")
            self.assertEqual(tracker.initial_prompt(), self.L.HINGLISH_PROMPT)
            tracker.observe("क्या हुआ है मुझे बताओ")              # what got a session stuck in Hindi
            self.assertEqual(tracker.whisper_language(), "en")
            self.assertEqual(tracker.initial_prompt(), self.L.HINGLISH_PROMPT)
            self.assertEqual(tracker.google_language("hi-IN"), "en-IN")

    def test_auto_mode_is_tier_13s_detect_then_follow(self):
        tracker = self.L.LanguageTracker()
        with self._mode("auto"):
            self.assertIsNone(tracker.whisper_language())
            tracker.observe("आज मौसम कैसा है")
            self.assertEqual(tracker.whisper_language(), "hi")
            self.assertEqual(tracker.initial_prompt(), self.L.HINDI_PROMPT)

    def test_hinglish_is_the_default_mode(self):
        with self._mode("nonsense"):
            self.assertEqual(self.L.language_mode(), "hinglish")


if __name__ == "__main__":
    unittest.main()
