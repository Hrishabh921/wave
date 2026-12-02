"""
tests/test_tier62_confirm_and_backup.py — Tier 62: when Groq's free minute
runs out in the middle of a turn, the Gemini backup answers instead of
"The AI service is busy", and a confirm-gated action asks its question
plainly.

Seen live (2026-11-28): a request to message a friend on WhatsApp was
answered with just "yes" - the model, asked to pass on the gate's question
("reply 'yes' to go ahead or 'no' to cancel"), answered it itself - and the
owner's next try ended in "busy": both Groq models were rate-limited, and
Gemini refused the request with HTTP 400 because the tool calls in it,
made by Groq, carried no thought signature.

  * brain/llm_provider.py: every tool call sent to Gemini carries a thought
    signature (Google's documented placeholder for history made by another
    model); an event stream is read as UTF-8 (Gemini's has no charset);
  * brain/groq_core.py: the tool loop stops at a gated tool and the gate's
    own fixed question is the reply - in Hinglish for a Hinglish request;
    Gemini's Flash-Lite answers before Flash unless the owner named a model;
  * brain/confirm_gate.py: more ways to say yes or no ("karo", "bhej do",
    "to karo, message bhej do", "mat bhejo usko").

Nothing here makes a real request: the "providers" are tests/_fake_openai.py
servers on 127.0.0.1, and every name and message is made up.

    python -m unittest discover -s tests -p "test_tier62_confirm_and_backup.py"
"""
import json
import os
import time
import unittest
from unittest import mock

import _phase4_support as S  # noqa: E402,F401
from _fake_openai import (FakeOpenAI, Reply, completion, error_body, sse_body, sse_chunk,  # noqa: E402
                          sse_tool_call_delta, tool_call)
from test_phase7_confirm_gate import ConfirmGateBase  # noqa: E402

import brain.groq_core as gc  # noqa: E402
from brain import confirm_gate  # noqa: E402
from brain import llm_provider as lp  # noqa: E402
from brain.groq_core import WaveBrain  # noqa: E402
from database.db_manager import db  # noqa: E402

FRIEND = {"contact_name": "Test Friend", "message": "running late"}


def setUpModule():
    # Tier 68: written for answering in each request's own language - Wave's default is
    # Hinglish now (tests/test_tier68_*.py).
    S.pin_config(REPLY_LANGUAGE="match")


# =============================================================================
# brain/confirm_gate.py
# =============================================================================
class ConfirmWordsTests(unittest.TestCase):
    def test_more_ways_to_say_yes(self):
        for text in ("karo", "Karo.", "ji haan", "bilkul", "bhej do", "karo na", "करो", "भेज दो",
                     "To karo, message bhej do.", "haan bhej do usko", "Yes, send it to him.", "ok send it now",
                     "go ahead and send it", "haan theek hai, kar do", "usko message kar do"):
            self.assertEqual(confirm_gate.classify_reply(text), "yes", text)

    def test_more_ways_to_say_no(self):
        for text in ("na", "na karo", "mat bhejo", "Mat bhejo usko.", "don't send it", "do not send it",
                     "no, don't", "nahi nahi", "मत भेजो"):
            self.assertEqual(confirm_gate.classify_reply(text), "no", text)

    def test_anything_more_is_still_a_new_message(self):
        for text in ("go away", "message", "to", "usko", "kal karo", "usko dusra message bhejo",
                     "haan, mat bhejo", "yes but also open chrome", "send it to someone else",
                     "message karo ki main late hoon", "to karo, message bhej do aur chrome kholo",
                     "ok wait actually no don't"):
            self.assertIsNone(confirm_gate.classify_reply(text), text)


class QuestionLanguageTests(unittest.TestCase):
    def test_the_english_question_is_unchanged(self):
        msg = confirm_gate.pending_message("send_whatsapp_message", FRIEND)
        self.assertTrue(msg.startswith('Before I send a WhatsApp message to Test Friend saying "running late", '
                                       "I need you to confirm"), msg)

    def test_a_hinglish_or_hindi_request_is_asked_in_hinglish(self):
        for language in ("hinglish", "hi"):
            msg = confirm_gate.pending_message("send_whatsapp_message", FRIEND, language)
            self.assertTrue(msg.startswith('Test Friend ko WhatsApp par "running late" bhejne se pehle aapki haan '
                                           "chahiye"), msg)
            self.assertIn("'haan'", msg)
            self.assertIn("'nahi'", msg)
        msg = confirm_gate.pending_message("delete_file", {"file_name": "notes.txt"}, "hinglish")
        self.assertTrue(msg.startswith("File 'notes.txt' delete karne se pehle"), msg)

    def test_every_described_action_has_a_hinglish_phrase(self):
        self.assertEqual(set(confirm_gate._FRIENDLY_ACTIONS), set(confirm_gate._FRIENDLY_ACTIONS_HINGLISH))
        self.assertIn("'some future tool' chalane se pehle",
                      confirm_gate.pending_message("some_future_tool", {}, "hinglish"))


# =============================================================================
# brain/groq_core.py - the tool loop stops at the gate's question
# =============================================================================
class GateQuestionIsTheReplyTests(ConfirmGateBase):
    def test_the_gates_question_is_the_reply_with_no_second_model_call(self):
        self.srv.script = [Reply(200, completion(None, [tool_call("send_whatsapp_message", FRIEND)])),
                           Reply(200, completion("yes"))]           # what the model answered live
        reply = self.brain.think("Open WhatsApp and message Test Friend that I am running late")
        self.assertEqual(reply, confirm_gate.pending_message("send_whatsapp_message", FRIEND))
        self.assertEqual(len(self.srv.posts()), 1)
        self.assertEqual(self.brain.pending_action["tool"], "send_whatsapp_message")
        self.assertEqual(self.audit.recent(1)[0].status, "blocked")

    def test_a_hinglish_request_hears_the_question_in_hinglish(self):
        self.srv.script = [Reply(200, completion(None, [tool_call("send_whatsapp_message", FRIEND)]))]
        reply = self.brain.think("Test Friend ko WhatsApp pe message karo ki main kal nahi aaunga")
        self.assertEqual(reply, confirm_gate.pending_message("send_whatsapp_message", FRIEND, "hinglish"))

    def test_streaming_turns_ask_the_same_way(self):
        stream = sse_body(sse_chunk({"role": "assistant", "tool_calls": [sse_tool_call_delta(
            0, id="call_1", name="send_whatsapp_message", arguments=json.dumps(FRIEND))]}),
            sse_chunk({}, finish_reason="tool_calls"))
        self.srv.script = [Reply(200, stream), Reply(200, sse_body(sse_chunk({"content": "yes"}, "stop")))]
        reply = "".join(self.brain.think_stream("Open WhatsApp and message Test Friend that I am running late"))
        question = confirm_gate.pending_message("send_whatsapp_message", FRIEND)
        self.assertEqual(reply, question)
        self.assertEqual(len(self.srv.posts()), 1)
        self.assertEqual(tuple(db.get_chat_history(limit=1)[-1]), ("assistant", question))   # what history keeps

    def test_nothing_else_runs_ahead_of_the_answer(self):
        self.srv.script = [Reply(200, completion(None, [
            tool_call("send_whatsapp_message", FRIEND, id="call_1"),
            tool_call("create_folder", {"folder_name": "AfterTheGate"}, id="call_2")]))]
        self.brain.think("message Test Friend that I am running late and make a folder AfterTheGate")
        self.assertFalse(os.path.isdir(os.path.join(self.desktop, "AfterTheGate")))
        self.assertEqual(self.brain.pending_action["tool"], "send_whatsapp_message")

    def test_a_few_words_yes_runs_the_waiting_action(self):
        target = os.path.join(self.desktop, "old_draft.txt")
        open(target, "w").close()
        self.srv.script = [Reply(200, completion(None, [tool_call("delete_file", {"file_name": "old_draft.txt"})]))]
        self.brain.think("delete old_draft.txt")
        self.srv.requests.clear()
        reply = self.brain.think("Haan, kar do usko.")
        self.assertIn("Deleted", reply)
        self.assertFalse(os.path.exists(target))
        self.assertEqual(self.srv.posts(), [])                                   # no model call for the answer

    def test_a_denied_action_is_still_worded_by_the_model(self):
        """Only an armed question ends the loop - a refusal ("I won't ...")
        has nothing to answer, so the model words it as before."""
        self.srv.script = [Reply(200, completion(None, [tool_call("send_whatsapp_message", FRIEND)])),
                           Reply(200, completion("I won't send that one."))]
        with mock.patch.object(WaveBrain, "_guard",
                               lambda self, *a, **k: confirm_gate.GuardOutcome("deny", "I won't do that.")):
            reply = self.brain.think("Open WhatsApp and message Test Friend that I am running late")
        self.assertEqual(reply, "I won't send that one.")
        self.assertIsNone(self.brain.pending_action)

    def test_the_local_model_path_asks_the_same_way(self):
        calls = []

        class _Msg:
            def __init__(self, content=None, tool_calls=None):
                self.content, self.tool_calls = content, tool_calls

        class _Ollama:
            def chat(self, **kw):
                calls.append(kw)
                fn = type("F", (), {"name": "close_app", "arguments": {"app_name": "notepad"}})()
                return type("R", (), {"message": _Msg(tool_calls=[type("C", (), {"function": fn})()])})()

        with mock.patch.object(WaveBrain, "_get_ollama_client", lambda self: _Ollama()):
            reply = self.brain._think_with_ollama("close notepad")
        self.assertEqual(reply, confirm_gate.pending_message("close_app", {"app_name": "notepad"}))
        self.assertEqual(len(calls), 1)


# =============================================================================
# brain/llm_provider.py - thought signatures and UTF-8 event streams
# =============================================================================
def _groq_made_history():
    return [{"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "What's the weather in Testville?"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "call_0", "type": "function",
                 "function": {"name": "get_weather", "arguments": '{"city": "Testville"}'}}]},
            {"role": "tool", "tool_call_id": "call_0", "content": "Sunny, 25 C."}]


class ThoughtSignatureTests(unittest.TestCase):
    def setUp(self):
        self.srv = FakeOpenAI().start()
        self.addCleanup(self.srv.stop)

    def _client(self, name="gemini", base_url=None):
        return lp.OpenAICompatClient(lp.ProviderConfig(name=name, base_url=base_url or self.srv.url,
                                                       api_key="test-key", model="test-model", max_retries=0))

    def test_every_tool_call_gets_a_signature_and_the_callers_list_is_untouched(self):
        history = _groq_made_history()
        history[2]["tool_calls"].append({"id": "call_1", "type": "function", "extra_content": {
            "google": {"thought_signature": "real-signature"}}, "function": {"name": "get_weather",
                                                                             "arguments": "{}"}})
        before = json.dumps(history, sort_keys=True)
        signed = lp._with_thought_signatures(history)
        self.assertEqual(json.dumps(history, sort_keys=True), before)
        calls = signed[2]["tool_calls"]
        self.assertEqual(calls[0]["extra_content"], {"google": {"thought_signature": lp.GEMINI_SKIP_SIGNATURE}})
        self.assertEqual(calls[1]["extra_content"]["google"]["thought_signature"], "real-signature")
        self.assertEqual(signed[0], history[0])
        self.assertEqual(lp.GEMINI_SKIP_SIGNATURE, "skip_thought_signature_validator")   # Google's placeholder

    def test_gemini_gets_signatures_other_providers_dont(self):
        self.srv.script = [Reply(200, completion("ok")), Reply(200, completion("ok"))]
        self._client("gemini").chat.completions.create(messages=_groq_made_history())
        self._client("custom").chat.completions.create(messages=_groq_made_history())
        gemini_call, other_call = (p.json["messages"][2]["tool_calls"][0] for p in self.srv.posts())
        self.assertEqual(gemini_call["extra_content"]["google"]["thought_signature"],
                         "skip_thought_signature_validator")
        self.assertNotIn("extra_content", other_call)

    def test_gemini_is_recognised_by_its_address_too(self):
        cfg = lp.ProviderConfig(name="custom", base_url="https://generativelanguage.googleapis.com/v1beta/openai")
        self.assertTrue(lp.OpenAICompatClient(cfg)._is_gemini())

    def test_an_event_stream_without_a_charset_is_read_as_utf8(self):
        def raw(content, finish=None):     # Gemini sends the characters themselves, not \\u escapes
            payload = {"choices": [{"index": 0, "delta": {"content": content}, "finish_reason": finish}]}
            return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        body = raw("25°C, ") + raw("मौसम साफ़ है", "stop") + "data: [DONE]\n\n"
        self.srv.script = [Reply(200, body, headers={"Content-Type": "text/event-stream"})]
        chunks = self._client().chat.completions.create(messages=[{"role": "user", "content": "x"}], stream=True)
        self.assertEqual("".join(c.choices[0].delta.content or "" for c in chunks), "25°C, मौसम साफ़ है")


# =============================================================================
# The live case end to end: Groq rate-limited after a tool round, Gemini answers
# =============================================================================
class BackupAfterAToolRoundTests(ConfirmGateBase):
    def setUp(self):
        super().setUp()
        self.backup = FakeOpenAI().start()
        self.addCleanup(self.backup.stop)
        self.brain.backup_provider = lp.ProviderConfig(name="gemini", base_url=self.backup.url, api_key="test-key",
                                                       model="gemini-test-flash", timeout=10.0, max_retries=0)
        self.brain.backup_client = lp.OpenAICompatClient(self.brain.backup_provider)
        patcher = mock.patch.object(WaveBrain, "_backup_model", lambda self: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_backup_answers_a_turn_the_main_provider_started(self):
        tool_round = sse_body(sse_chunk({"role": "assistant", "tool_calls": [sse_tool_call_delta(
            0, id="call_1", name="list_my_skills", arguments="{}")]}), sse_chunk({}, finish_reason="tool_calls"))
        limited = Reply(429, error_body("Rate limit reached for model `test-model`. Please try again in 30s.",
                                        type_="tokens"), headers={"Retry-After": "30"})
        self.srv.script = [Reply(200, tool_round), limited]
        self.backup.script = [Reply(200, sse_body(sse_chunk({"content": "Here are your skills."}, "stop")),
                                    headers={"Content-Type": "text/event-stream"})]
        t = time.monotonic()
        reply = "".join(self.brain.think_stream("show me my skills"))
        self.assertEqual(reply, "Here are your skills.")
        self.assertLess(time.monotonic() - t, 8.0)                     # no waiting out Groq's minute
        sent = self.backup.posts()[0].json["messages"]
        signed = [c for m in sent if m.get("tool_calls") for c in m["tool_calls"]]
        self.assertEqual([c["extra_content"]["google"]["thought_signature"] for c in signed],
                         ["skip_thought_signature_validator"])
        main_calls = [c for m in self.srv.posts()[1].json["messages"] if m.get("tool_calls") for c in m["tool_calls"]]
        self.assertTrue(main_calls)
        self.assertFalse(any("extra_content" in c for c in main_calls))  # Groq never sees the field


# =============================================================================
# voice/stt.py - a sound with no speech in it isn't "Didn't catch that"
# =============================================================================
class NoSpeechIsSilenceTests(unittest.TestCase):
    """Live, two "Didn't catch that - try again?" toasts came from clips that
    Whisper's speech detector emptied completely ("VAD filter removed
    00:00.760 of audio") - noise, not words."""

    def _recognize(self, after_vad, wake_detected=False):
        from voice.stt import stt_engine  # noqa: PLC0415  (the engine this file's run really uses)

        class Model:
            def transcribe(self, audio, **kw):
                return iter(()), type("I", (), {"language": "en", "language_probability": 0.5,
                                               "duration_after_vad": after_vad})()

        audio = type("A", (), {"get_raw_data": lambda self, **kw: b"\x00\x00" * 12000})()
        with mock.patch.object(stt_engine, "_get_whisper_model", return_value=Model()):
            return stt_engine._recognize(audio, wake_detected=wake_detected, allow_cloud=False)

    def test_a_clip_with_no_speech_in_it_is_silence(self):
        self.assertIsNone(self._recognize(0.0))

    def test_speech_that_made_no_words_still_asks_again(self):
        out = self._recognize(0.6)
        self.assertEqual(out, "")
        self.assertIsNotNone(out)

    def test_a_heard_wake_word_is_never_dropped(self):
        out = self._recognize(0.0, wake_detected=True)
        self.assertEqual(out, "")
        self.assertTrue(out.wake_detected)


# =============================================================================
# brain/groq_core.py - which Gemini model is asked first
# =============================================================================
class _Status(Exception):
    def __init__(self, status, text="boom"):
        super().__init__(text)
        self.status_code = status


class _RateLimited(_Status):
    def __init__(self, seconds):
        super().__init__(429, f"Rate limit reached. Please try again in {seconds}s.")


class _Client:
    def __init__(self, script, ids=()):
        self.script, self.calls, self.ids = script, [], list(ids)
        outer = self

        class Completions:
            def create(self, **kw):
                outer.calls.append(kw["model"])
                step = outer.script[kw["model"]].pop(0)
                if isinstance(step, Exception):
                    raise step
                return step

        self.chat = type("Chat", (), {"completions": Completions()})()

    def model_ids(self):
        return self.ids


def _brain(backup_script, pinned=False):
    b = object.__new__(WaveBrain)
    b.model = "openai/gpt-oss-120b"
    b.provider = type("P", (), {"name": "groq"})()
    b.client = _Client({"openai/gpt-oss-120b": [_RateLimited(30)], "openai/gpt-oss-20b": [_RateLimited(30)]})
    b._model_cooldown = {}
    b._ollama_down_until = 0.0
    b.backup_provider = lp.ProviderConfig(name="gemini", model="gemini-test-flash", model_pinned=pinned)
    b.backup_client = _Client(backup_script, ids=["models/gemini-test-flash", "models/gemini-test-flash-lite"])
    return b


class BackupOrderTests(unittest.TestCase):
    def test_flash_lite_answers_first(self):
        b = _brain({"gemini-test-flash-lite": ["lite answer"], "gemini-test-flash": ["flash answer"]})
        self.assertEqual(b._llm_create(model=b.model, messages=[]), "lite answer")
        self.assertEqual(b.backup_client.calls, ["gemini-test-flash-lite"])

    def test_a_lite_that_fails_fast_hands_over_to_flash(self):
        b = _brain({"gemini-test-flash-lite": [_Status(503, "high demand")], "gemini-test-flash": ["flash answer"]})
        self.assertEqual(b._llm_create(model=b.model, messages=[]), "flash answer")
        self.assertEqual(b.backup_client.calls, ["gemini-test-flash-lite", "gemini-test-flash"])

    def test_a_model_the_owner_named_goes_first(self):
        b = _brain({"gemini-test-flash-lite": ["lite answer"], "gemini-test-flash": ["flash answer"]}, pinned=True)
        self.assertEqual(b._llm_create(model=b.model, messages=[]), "flash answer")
        cfg = lp.resolve_backup_provider({"GEMINI_API_KEY": "k", "LLM_BACKUP_MODEL": "gemini-x-flash"})
        self.assertTrue(cfg.model_pinned)
        self.assertFalse(lp.resolve_backup_provider({"GEMINI_API_KEY": "k"}).model_pinned)


if __name__ == "__main__":
    unittest.main()
