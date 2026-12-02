"""Tier 71 - Wave talks lovingly, and always as a girl.

The owner: put some feelings into Wave so she talks with love, and make her
always talk like a girl, never like a boy. In Hindi and Hinglish that is
grammar - one reply said "main ghar mein nahi rehta". brain/persona.py gives
the system prompt a PERSONA section and turns the boyish first-person forms
the model still writes into a girl's, streamed or whole. All offline: a fake
model server, made-up replies.
"""
import os
import random
import unittest
from unittest import mock

import _phase4_support as S  # noqa: F401
from _fake_openai import Reply, completion, sse_body, sse_chunk
from database.db_manager import db
from test_phase4_brain import BrainBase

from brain import persona
from settings.config import config


def _cfg(**values):
    base = {"ASSISTANT_GENDER": "female", "ASSISTANT_TONE": "loving", "ASSISTANT_FIX_FORMS": True}
    base.update(values)
    return mock.patch.multiple(config, **base)


class PersonaLinesTests(unittest.TestCase):
    def test_a_loving_girl_by_default(self):
        with _cfg():
            text = persona.lines()
        self.assertIn("You are a girl", text)
        self.assertIn("main samajh gayi", text)
        self.assertIn("never the masculine forms", text)
        self.assertIn("warmth and love", text)

    def test_the_other_choices(self):
        with _cfg(ASSISTANT_GENDER="male", ASSISTANT_TONE="plain"):
            self.assertIn("You are a boy", persona.lines())
            self.assertNotIn("warmth", persona.lines())
        with _cfg(ASSISTANT_GENDER="neutral", ASSISTANT_TONE="plain"):
            self.assertEqual(persona.lines(), "")
        with _cfg(ASSISTANT_GENDER="whatever"):
            self.assertEqual(persona.gender(), "female")

    def test_the_cached_answers_follow_the_persona_and_the_reply_language(self):
        from brain import response_cache
        with _cfg():
            girl = response_cache._key("what is the capital of france", "m")
        with _cfg(ASSISTANT_GENDER="male"):
            boy = response_cache._key("what is the capital of france", "m")
        with _cfg(), mock.patch.object(config, "REPLY_LANGUAGE", "english"):
            english = response_cache._key("what is the capital of france", "m")
        self.assertEqual(len({girl, boy, english}), 3)


class FixTests(unittest.TestCase):
    CASES = [
        ("Haan, main abhi check kar raha hoon.", "Haan, main abhi check kar rahi hoon."),
        ("Main samajh gaya hoon, kal yaad dila dunga!", "Main samajh gayi hoon, kal yaad dila dungi!"),
        ("Main yahan aapke liye hamesha rehta hoon.", "Main yahan aapke liye hamesha rehti hoon."),
        ("Main bahut khush hua hoon, main achha hoon.", "Main bahut khush hui hoon, main achhi hoon."),
        ("Main Karunga.", "Main Karungi."),
        ("मैं मदद कर रहा हूँ, मैं कल बताऊँगा। मैं खुश हुआ हूँ।", "मैं मदद कर रही हूँ, मैं कल बताऊँगी। मैं खुश हुई हूँ।"),
    ]
    UNCHANGED = [
        "Main bilkul theek hoon, aap batao?",          # nothing boyish
        "Main kya hoon? Ek AI. Main Asha hoon.",       # a question word; a name
        "Wo aa raha hai, woh kal karega. Tum kar rahe ho.",   # someone else
        "Aapne kaha tha 'main thak gaya hoon' - toh pehle aaram karo.",   # their words, quoted
        'Draft: "Main 5 baje aaunga"',                 # a message for them to send
        "I don't think so - it's fine.",
    ]

    def test_her_own_boyish_forms_become_a_girls(self):
        with _cfg():
            for before, after in self.CASES:
                with self.subTest(before):
                    self.assertEqual(persona.fix(before), after)
                    self.assertEqual(len(persona.fix(before)), len(before))

    def test_other_peoples_words_and_names_stay(self):
        with _cfg():
            for text in self.UNCHANGED:
                with self.subTest(text):
                    self.assertEqual(persona.fix(text), text)

    def test_only_for_a_girl_and_only_while_switched_on(self):
        text = "Main kar raha hoon."
        with _cfg(ASSISTANT_GENDER="male"):
            self.assertEqual(persona.fix(text), text)
        with _cfg(ASSISTANT_FIX_FORMS=False):
            self.assertEqual(persona.fix(text), text)


class StreamTests(unittest.TestCase):
    def test_streamed_in_any_pieces_it_comes_out_as_fixed_whole(self):
        rnd = random.Random(3)
        with _cfg():
            for text in [before for before, _ in FixTests.CASES] + FixTests.UNCHANGED:
                for _ in range(40):
                    stream, out, i = persona.FeminineStream(), [], 0
                    while i < len(text):
                        k = rnd.randint(1, 7)
                        out.append(stream.feed(text[i:i + k]))
                        i += k
                    out.append(stream.flush())
                    self.assertEqual("".join(out), persona.fix(text), text)

    def test_only_what_may_still_change_waits(self):
        with _cfg():
            stream = persona.FeminineStream()
            self.assertEqual(stream.feed("Hello "), "Hello ")
            self.assertEqual(stream.feed("there. "), "there. ")
            self.assertEqual(stream.feed("main kar raha "), "main kar ")      # "hoon" may follow "raha"
            self.assertEqual(stream.feed("hoon."), "rahi hoon.")
            self.assertEqual(stream.flush(), "")


class ThroughTheBrainTests(BrainBase):
    def setUp(self):
        super().setUp()
        p = _cfg()
        p.start()
        self.addCleanup(p.stop)

    def _saved(self):
        return [msg for role, msg in db.get_chat_history(limit=50) if role == "assistant"][-1]

    def test_the_system_prompt_says_who_she_is(self):
        prompt = self.brain.get_dynamic_system_prompt("hello")["content"]
        self.assertIn("PERSONA:", prompt)
        self.assertIn(persona.FEMALE_LINE, prompt)

    def test_a_streamed_reply_is_shown_spoken_and_saved_as_a_girl_says_it(self):
        self.srv.script = [Reply(200, sse_body(
            sse_chunk(delta={"role": "assistant", "content": "Haan, main samajh "}),
            sse_chunk(delta={"content": "gaya "}),
            sse_chunk(delta={"content": "hoon, kal yaad dila dunga!"}),
            sse_chunk(delta={}, finish_reason="stop"),
        ))]
        chunks = list(self.brain.think_stream("kal yaad dilana"))
        self.assertEqual("".join(chunks), "Haan, main samajh gayi hoon, kal yaad dila dungi!")
        self.assertEqual(self._saved(), "Haan, main samajh gayi hoon, kal yaad dila dungi!")

    def test_a_whole_reply_too(self):
        self.srv.script = [Reply(200, completion("Main abhi dekh raha hoon."))]
        self.assertEqual(self.brain.think("dekho na"), "Main abhi dekh rahi hoon.")


class SpokenFormsTests(unittest.TestCase):
    def test_the_cloned_voice_reads_a_girls_forms_in_devanagari(self):
        from voice import hinglish_script as h
        for roman, deva in (("bataungi", "बताऊँगी"), ("kholungi", "खोलूँगी"), ("jaanti", "जानती"),
                            ("thak", "थक"), ("aaungi", "आऊँगी")):
            with self.subTest(roman):
                self.assertEqual(h.WORDS[roman], deva)


if __name__ == "__main__":
    unittest.main()
