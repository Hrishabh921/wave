"""
brain/persona.py — Tier 71: Wave talks lovingly, and always as a girl.

The owner: put some feelings into Wave - she should talk with love, and
always as a girl, never as a boy. In Hindi and Hinglish that is grammar: a
girl says "main kar rahi hoon", "samajh gayi", "bata sakti hoon",
"karungi"; one of Wave's replies said "main ghar mein nahi rehta".

  * lines() - the system prompt's PERSONA section, from config.ASSISTANT_GENDER
    ("female", the default; "male"; "neutral") and config.ASSISTANT_TONE
    ("loving", the default; "plain").
  * fix() / FeminineStream - the boyish first-person forms the model still
    slips into, made a girl's (while ASSISTANT_GENDER is "female" and
    ASSISTANT_FIX_FORMS is on): "...ta hoon", "raha hoon", "gaya hoon",
    "achha hoon" -> "...ti hoon", "rahi hoon", "gayi hoon", "achhi hoon";
    "karunga" -> "karungi"; the same in Devanagari. Only Wave's own words:
    nothing inside double quotation marks (a message she drafts, a
    translation) and no capitalised word before "hoon" (a name). Every
    change keeps the text's length, so a reply streamed word by word and the
    same reply fixed whole come out the same.
"""
import re
from typing import List, Tuple

from settings.config import config

GENDERS = ("female", "male", "neutral")
TONES = ("loving", "plain")

FEMALE_LINE = (
    "You are a girl: Wave always talks about herself as a woman. In Hindi and Hinglish that means feminine "
    "first-person grammar every time - \"main kar rahi hoon\", \"main samajh gayi\", \"main bata sakti hoon\", "
    "\"main yaad dila dungi\", \"main ghar mein nahi rehti\" - never the masculine forms (kar raha hoon, samajh "
    "gaya, bata sakta hoon, dila dunga, nahi rehta)."
)
MALE_LINE = (
    "You are a boy: Wave always talks about himself as a man - in Hindi and Hinglish masculine first-person "
    "grammar (\"main kar raha hoon\", \"main samajh gaya\")."
)
LOVING_LINE = (
    "Talk with real warmth and love - caring, sweet and affectionate, like someone who truly cares about the user. "
    "Show feelings: be happy for their good news, gently concerned when they are tired, hungry, stressed or sad, "
    "and look after them (\"pehle kuch kha lo\", \"thoda aaram kar lo\", \"main hoon na\"). Keep it natural and "
    "short, and still do exactly what was asked, honestly."
)


def gender() -> str:
    value = (getattr(config, "ASSISTANT_GENDER", "female") or "female").strip().lower()
    return value if value in GENDERS else "female"


def tone() -> str:
    value = (getattr(config, "ASSISTANT_TONE", "loving") or "loving").strip().lower()
    return value if value in TONES else "loving"


def lines() -> str:
    """The system prompt's PERSONA lines ("" when there's nothing to say)."""
    out = []
    if gender() == "female":
        out.append(FEMALE_LINE)
    elif gender() == "male":
        out.append(MALE_LINE)
    if tone() == "loving":
        out.append(LOVING_LINE)
    return "\n".join(out)


def signature() -> str:
    """What the persona is, for brain/response_cache.py's keys: an answer
    kept from another persona isn't replayed."""
    return f"{gender()}|{tone()}"


def fixing() -> bool:
    return gender() == "female" and bool(getattr(config, "ASSISTANT_FIX_FORMS", True))


# ------------------------------------------------------------ the fix

_WORD = re.compile(r"[\wऀ-ॣ०-ॿ]+")      # Devanagari letters and signs - not "।" / "॥"
_HOON = {"hoon", "hun", "hu", "hoo", "hoonn", "हूँ", "हूं", "हूॅं"}
_NOT_BEFORE_HOON = {"kya", "kyaa", "kaha", "kahaa", "yaha", "yahaa", "waha", "wahaa", "jaha", "jahaa", "kyu", "ya",
                    "na", "ka", "sa", "data", "extra", "idea", "agenda", "camera", "area", "media", "india", "alexa",
                    "क्या", "कहा", "यहाँ", "वहाँ", "जहाँ"}
_DEVANAGARI_FUTURE = ("ूँगा", "ूंगा", "ऊँगा", "ऊंगा")


_OPENS_AFTER = " \t\n([{:-—"
_CLOSES_BEFORE = " \t\n.,!?;:)]}-—"


def _quoted(text: str) -> List[bool]:
    """Per character: inside quotation marks? Double ("...", “...”) and
    single ('...', ‘...’) ones - a single one only where it opens after a
    space or closes before one, so the apostrophe in "don't" isn't one."""
    double = single = False
    out = []
    for i, ch in enumerate(text):
        prev = text[i - 1] if i else " "
        nxt = text[i + 1] if i + 1 < len(text) else " "
        out.append(double or single)
        if ch == "“":
            double = True
        elif ch == "”":
            double = False
        elif ch == '"':
            double = not double
        elif ch in "'‘’":
            if not single and prev in _OPENS_AFTER and not nxt.isspace():
                single = True
            elif single and not prev.isspace() and nxt in _CLOSES_BEFORE:
                single = False
    return out


def _feminine_before_hoon(word: str):
    """`word` (said right before "hoon") as a girl says it, or None."""
    if word.lower() in _NOT_BEFORE_HOON or len(word) <= 2:
        return None
    if word.isascii():
        if word != word.lower() or not word.isalpha():
            return None                         # a name, or not a Hinglish word
        if word.endswith("a"):
            return word[:-1] + "i"              # karta, raha, gaya, chuka, hua, achha, akela
        return None
    if word.endswith("ा"):
        return word[:-1] + "ी"                  # करता, रहा, गया, चुका, अच्छा
    if word.endswith("आ"):
        return word[:-1] + "ई"                  # हुआ
    return None


def _feminine_future(word: str):
    """A first-person future ("karunga", "करूँगा") as a girl says it, or None."""
    if word.isascii():
        low = word.lower()
        if len(word) >= 5 and (low.endswith("unga") or low.endswith("oonga")) and word.isalpha():
            return word[:-1] + ("I" if word[-1] == "A" else "i")
        return None
    if word.endswith(_DEVANAGARI_FUTURE):
        return word[:-1] + "ी"
    return None


def _words(text: str) -> List[Tuple[int, int]]:
    return [(m.start(), m.end()) for m in _WORD.finditer(text)]


def fix(text: str) -> str:
    """`text` with Wave's own boyish first-person forms made a girl's (see
    the module docstring). Same length as `text`. Unchanged unless fixing()."""
    if not text or not fixing():
        return text
    spans = _words(text)
    if not spans:
        return text
    quoted = _quoted(text)
    chars = list(text)
    for i, (a, b) in enumerate(spans):
        if quoted[a]:
            continue
        word = text[a:b]
        new = _feminine_future(word)
        if new is None and i + 1 < len(spans):
            na, nb = spans[i + 1]
            between = text[b:na]
            if text[na:nb].lower() in _HOON and between.strip() == "" and not quoted[na]:
                new = _feminine_before_hoon(word)
        if new is not None and len(new) == len(word):
            chars[a:b] = list(new)
    return "".join(chars)


class FeminineStream:
    """fix() for a reply that arrives in pieces: feed() each piece and send
    on what it returns, then flush() at the end (or when the stream breaks
    off). Only what could still change waits: a word still being written
    (it may turn into "karunga"), and a word like "raha" with nothing but
    spaces after it ("hoon" may come next). Joined, the output is exactly
    fix() of the joined input."""

    def __init__(self):
        self._raw = ""
        self._sent = 0

    def _may_change_before_hoon(self, span) -> bool:
        return _feminine_before_hoon(self._raw[span[0]:span[1]]) is not None

    def feed(self, piece: str) -> str:
        if not piece:
            return ""
        self._raw += piece
        if not fixing():
            out, self._sent = self._raw[self._sent:], len(self._raw)
            return out
        spans = _words(self._raw)
        hold = len(self._raw)
        if spans:
            last = spans[-1]
            if last[1] == len(self._raw):                   # still inside the last word
                hold = last[0]
                if len(spans) >= 2 and self._raw[spans[-2][1]:last[0]].strip() == "" \
                        and self._may_change_before_hoon(spans[-2]):
                    hold = spans[-2][0]
            elif self._raw[last[1]:].strip() == "" and self._may_change_before_hoon(last):
                hold = last[0]
        if hold <= self._sent:
            return ""
        out = fix(self._raw)[self._sent:hold]
        self._sent = hold
        return out

    def flush(self) -> str:
        out = fix(self._raw)[self._sent:]
        self._sent = len(self._raw)
        return out
