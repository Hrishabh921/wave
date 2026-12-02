"""
brain/reply_language.py — Tier 68: the language Wave answers in.

The owner asked for Wave to talk in Hinglish. Until now the reply's
language followed each message (Tier 41): a request in English got
English, and the speech recognizer, once it took the owner's Hinglish for
Hindi, wrote Devanagari - and got a Hindi reply. config.REPLY_LANGUAGE:

  * "hinglish" (default) - Hindi and English mixed the way people in India
    talk, in Roman letters, whatever the request was written in;
  * "hindi" / "english" - always that;
  * "match" - the language of each request (Tier 41's rule).

brain/style_profile.py turns it into the system prompt's line, and the
fixed replies (brain/groq_core.py's confirmation question,
brain/exact_answers.py) take their language from for_turn().
"""
from settings.config import config

CHOICES = ("hinglish", "hindi", "english", "match")

HINGLISH_LINE = ("Reply in Hinglish - Hindi and English mixed the way people in India talk, written in Roman "
                 "(English) letters: never in Devanagari, and not in pure formal Hindi or pure English, whatever "
                 "language the message itself is in. Keep names, app names and technical words in English. "
                 "Like: \"Haan, ho gaya - kal subah 9 baje ka reminder set kar diya hai.\"")
HINDI_LINE = "Reply in Hindi, in Devanagari script, whatever language the message itself is in."
ENGLISH_LINE = "Reply in English, whatever language the message itself is in."


def preference() -> str:
    """config.REPLY_LANGUAGE, one of CHOICES ("hinglish" when unset or unknown)."""
    value = (getattr(config, "REPLY_LANGUAGE", "hinglish") or "hinglish").strip().lower()
    return value if value in CHOICES else "hinglish"


def fixed_line() -> str:
    """The system prompt's line for a fixed reply language ("" for "match")."""
    return {"hinglish": HINGLISH_LINE, "hindi": HINDI_LINE, "english": ENGLISH_LINE}.get(preference(), "")


def for_turn(request_language: str) -> str:
    """"hinglish", "hi" or "en": what a fixed reply is said in, for a request
    made in `request_language` (the same codes)."""
    pref = preference()
    if pref == "hinglish":
        return "hinglish"
    if pref == "hindi":
        return "hi"
    if pref == "english":
        return "en"
    return request_language if request_language in ("hinglish", "hi", "en") else "en"
