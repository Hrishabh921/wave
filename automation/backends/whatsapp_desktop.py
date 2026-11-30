"""WhatsApp Desktop on Windows, read through UI Automation (Tier 63).

Why this exists: a confirmed "send it" once came back "couldn't confirm
their chat actually opened". WhatsApp had not been running, Wave started it
and, about five seconds later, typed the contact's name into its splash
screen (a black window with only the logo) and ran OCR on a screenshot with
no text in it. A screenshot could not have told WHICH chat was open anyway:
the name is on screen in the search box the moment it is typed.

WhatsApp Desktop (the WebView2 app, WhatsApp.Root.exe) shows its page to
Windows UI Automation, so Wave reads it instead:

- the chat search box is an edit named "Search or start a new chat" - it
  exists only once WhatsApp has finished loading, so Wave waits for it;
- the message box is an edit named "Type a message to <chat name>" - the
  open chat by name, exactly as WhatsApp's own header shows it.

`send_message()` holds the steps. It reads the window through a `ui` object
(`DesktopWhatsApp` here, a fake in the tests) and types only through the
`keys` object it is given, and only after reading the window back: nothing
is typed unless WhatsApp is the window in front, and Enter is pressed only
in the chat whose name matches, with exactly the message in its box.
"""
import ctypes
import logging
import os
import time
import unicodedata
from typing import Any, Callable, List, Optional, Protocol, Set, Tuple

from automation.backends.base import NotDone

logger = logging.getLogger("AppControl")

# The processes of WhatsApp Desktop (the current WebView2 app and the older
# one). Its page runs in msedgewebview2.exe children of the first.
WHATSAPP_EXES = frozenset({"whatsapp.root.exe", "whatsapp.exe"})

SEARCH_PREFIX = "search"                  # "Search or start a new chat"
COMPOSE_PREFIX = "type a message to "     # "Type a message to <chat name>"
COMPOSE_LABEL = "type a message"

READY_TIMEOUT_S = 45.0    # a cold start can sit on the splash screen for a while
POLL_S = 0.5
FOCUS_TIMEOUT_S = 1.5
SEARCH_SETTLE_S = 1.5     # WhatsApp filters the chat list as the name is typed
CHAT_OPEN_TIMEOUT_S = 4.0
TYPED_SETTLE_S = 0.4
SENT_TIMEOUT_S = 3.0


# ---- names -----------------------------------------------------------------
def normalize_name(text: Optional[str]) -> str:
    """Case, emoji and punctuation set aside: "Mom ❤️" and "mom" are the same
    name, and so are "Dr. Rao" and "dr rao". Letters, digits and combining
    marks (Devanagari vowel signs) are kept, in every script."""
    out = []
    for ch in unicodedata.normalize("NFKC", text or "").casefold():
        cat = unicodedata.category(ch)
        out.append(ch if cat[0] in "LN" or cat in ("Mn", "Mc") else " ")
    return " ".join("".join(out).split())


def name_match(wanted: str, shown: Optional[str]) -> str:
    """"exact" when the open chat's name is the name asked for, "partial" when
    it only contains it as whole words ("Asha" -> "Asha Verma"), else "none".
    Only an exact match is sent to: with two Ashas, the first search result
    may be the wrong one."""
    want, have = normalize_name(wanted), normalize_name(shown)
    if not want or not have:
        return "none"
    if want == have:
        return "exact"
    w, h = want.split(), have.split()
    if any(h[i:i + len(w)] == w for i in range(len(h) - len(w) + 1)):
        return "partial"
    return "none"


def chat_title_from_compose(label: Optional[str]) -> Optional[str]:
    """"Type a message to Asha Verma" -> "Asha Verma"; None for any other label
    (a WhatsApp in another language, or a future change of wording)."""
    text = " ".join((label or "").split())
    if text.lower().startswith(COMPOSE_PREFIX) and len(text) > len(COMPOSE_PREFIX):
        return text[len(COMPOSE_PREFIX):]
    return None


def same_text(typed: Optional[str], wanted: str) -> bool:
    """The message box holds the message: compared on letters and digits only,
    so a smiley WhatsApp turned into an emoji or a doubled space doesn't count
    as a mistake, but a missing letter does."""
    return normalize_name(typed) == normalize_name(wanted)


def is_blank(text: Optional[str]) -> bool:
    """An empty message box reads as "\\n" (the editor's empty line)."""
    return not (text or "").strip()


def one_line(text: Optional[str]) -> str:
    """Enter sends in WhatsApp, so a line break inside the message would send
    half of it; the message goes as one line."""
    return " ".join((text or "").split())


# ---- what the steps need from the window and the keyboard --------------------
class Snapshot:
    """The window as read at one moment."""

    def __init__(self, window: bool = False, search: Any = None, compose: Any = None,
                 compose_label: str = ""):
        self.window = window            # a WhatsApp window is open at all
        self.search = search            # the chat search box, once WhatsApp has loaded
        self.compose = compose          # the message box of the open chat, if any
        self.compose_label = compose_label

    @property
    def ready(self) -> bool:
        return self.search is not None

    @property
    def chat_title(self) -> Optional[str]:
        return chat_title_from_compose(self.compose_label) if self.compose is not None else None


class WhatsAppUI(Protocol):
    def snapshot(self) -> Snapshot: ...
    def bring_to_front(self) -> bool: ...
    def is_foreground(self) -> bool: ...
    def focus(self, element: Any) -> bool: ...
    def text_of(self, element: Any) -> Optional[str]: ...


class Keys(Protocol):
    def hotkey(self, *keys: str) -> None: ...
    def press(self, key: str) -> None: ...
    def type_text(self, text: str) -> None: ...


# ---- the steps -------------------------------------------------------------
NOT_LOADED = ("WhatsApp is open but hadn't finished loading after {secs} seconds, so I didn't send "
              "anything. If it's showing a QR code, link it again from your phone; otherwise ask me "
              "again in a moment.")
NOT_IN_FRONT = ("WhatsApp didn't come to the front (Windows sometimes blocks that), so I didn't type "
                "anything. Click on WhatsApp once, then ask me again.")
NO_SEARCH = "I couldn't get into WhatsApp's chat search, so I didn't send anything."
NO_CHAT = ("I couldn't find a chat named '{contact}' in WhatsApp, so I didn't send anything. "
           "Check how the name is saved there and ask me again with that name.")
OTHER_CHAT = ("Searching WhatsApp for '{contact}' opened the chat '{title}' instead, so I didn't send "
              "anything. Check how the name is saved there and ask me again with that name.")
PARTIAL_CHAT = ("Searching WhatsApp for '{contact}' opened the chat '{title}', which isn't exactly that "
                "name, so I didn't send anything. If '{title}' is who you meant, ask me to message "
                "'{title}' - or open the right chat yourself and ask me again.")
UNKNOWN_CHAT = "A chat opened in WhatsApp but I couldn't read which one, so I didn't send anything."
NO_COMPOSE = "I couldn't get into the message box of {title}'s chat, so I didn't send anything."
DRAFT = ("Your chat with {title} already has an unsent draft in the message box, so I didn't type "
         "over it. Send or clear it, then ask me again.")
MISTYPED = ("I typed the message into {title}'s chat but it didn't come out exactly right, so I "
            "didn't press send - it's waiting in the message box for you to check.")
LOST_FRONT = ("WhatsApp stopped being the window in front before I could press send. The message "
              "is typed in {title}'s chat - press Enter there to send it.")
STILL_IN_BOX = ("I pressed send in {title}'s chat, but the message is still in the message box, "
                "so I can't tell it went - please check WhatsApp.")
# The message itself stays out of the reply: the reply is stored in the
# Activity list, which keeps who a message went to, never what it said.
SENT = "Sent your message to {title} on WhatsApp."
SENT_UNCHECKED = "Sent your message to {title} on WhatsApp (I couldn't double-check it left the message box)."


def wait_until(probe: Callable[[], Snapshot], done: Callable[[Snapshot], bool], timeout_s: float,
               sleep: Callable[[float], None], clock: Callable[[], float],
               poll_s: float = POLL_S) -> Snapshot:
    """Reads the window until `done(snapshot)` or the time is up; the last read either way."""
    end = clock() + timeout_s
    snap = probe()
    while not done(snap) and clock() < end:
        sleep(poll_s)
        snap = probe()
    return snap


def send_message(ui: WhatsAppUI, keys: Keys, contact_name: str, message: str, *,
                 sleep: Optional[Callable[[float], None]] = None, clock: Optional[Callable[[], float]] = None,
                 ready_timeout_s: float = READY_TIMEOUT_S, press_send: bool = True) -> str:
    """Opens `contact_name`'s chat in the running WhatsApp Desktop and sends
    `message`. Every reply that isn't a send is a NotDone. press_send=False
    stops with the message typed in the box (a dry run)."""
    sleep, clock = sleep or time.sleep, clock or time.monotonic
    contact, text = one_line(contact_name), one_line(message)
    if not normalize_name(contact):
        return NotDone("I need to know who to send the WhatsApp message to.")
    if not text:
        return NotDone("I need to know what the WhatsApp message should say.")

    # 1. Loaded? Its search box appears only after the splash screen is gone.
    snap = wait_until(ui.snapshot, lambda s: s.ready, ready_timeout_s, sleep, clock)
    if not snap.ready:
        logger.info("WhatsApp: no chat search after %.0f s - not loaded", ready_timeout_s)
        return NotDone(NOT_LOADED.format(secs=int(ready_timeout_s)))

    # 2. In front - every key from here on goes to the window in front.
    if not ui.bring_to_front():
        return NotDone(NOT_IN_FRONT)

    # 3. Open the chat, unless it already is the open one.
    before = snap.chat_title
    if name_match(contact, before) != "exact":
        if not ui.focus(snap.search):
            return NotDone(NO_SEARCH)
        if not ui.is_foreground():
            return NotDone(NOT_IN_FRONT)
        keys.hotkey("ctrl", "a")          # replaces whatever the search box held
        keys.type_text(contact)
        sleep(SEARCH_SETTLE_S)
        typed_name = ui.text_of(snap.search)
        if typed_name is not None and not same_text(typed_name, contact):
            return NotDone(NO_SEARCH)     # the name never reached the search box
        if not ui.is_foreground():
            return NotDone(NOT_IN_FRONT)
        keys.press("down")                # the first result...
        sleep(0.3)
        if not ui.is_foreground():        # Enter in some other window could confirm anything
            return NotDone(NOT_IN_FRONT)
        keys.press("enter")               # ...opened
        snap = wait_until(ui.snapshot,
                          lambda s: s.chat_title is not None and (s.chat_title != before
                                                                  or name_match(contact, s.chat_title) == "exact"),
                          CHAT_OPEN_TIMEOUT_S, sleep, clock, poll_s=0.25)

    # 4. The right chat? WhatsApp names it in the message box's own label.
    title = snap.chat_title
    if snap.compose is None:
        return NotDone(NO_CHAT.format(contact=contact))
    if title is None:
        return NotDone(UNKNOWN_CHAT)
    match = name_match(contact, title)
    if match == "partial":
        return NotDone(PARTIAL_CHAT.format(contact=contact, title=title))
    if match != "exact":
        if before is not None and normalize_name(title) == normalize_name(before):
            return NotDone(NO_CHAT.format(contact=contact))      # the search opened nothing new
        return NotDone(OTHER_CHAT.format(contact=contact, title=title))

    # 5. Never type over a draft the user left in that chat.
    if not is_blank(ui.text_of(snap.compose)):
        return NotDone(DRAFT.format(title=title))

    # 6. Type it, then read the box back before pressing Enter.
    if not ui.focus(snap.compose):
        return NotDone(NO_COMPOSE.format(title=title))
    if not ui.is_foreground():
        return NotDone(NOT_IN_FRONT)
    keys.type_text(text)
    sleep(TYPED_SETTLE_S)
    typed = ui.text_of(snap.compose)
    if typed is not None and not same_text(typed, text):
        return NotDone(MISTYPED.format(title=title))
    if not press_send:
        return NotDone(f"Typed the message into {title}'s chat without sending it (a dry run).")
    if not ui.is_foreground():
        return NotDone(LOST_FRONT.format(title=title))
    keys.press("enter")

    # 7. Sent means the box emptied: WhatsApp took the message.
    end = clock() + SENT_TIMEOUT_S
    left = ui.text_of(snap.compose)
    while left is not None and not is_blank(left) and clock() < end:
        sleep(0.25)
        left = ui.text_of(snap.compose)
    if left is None:
        return SENT_UNCHECKED.format(title=title)
    if not is_blank(left):
        return NotDone(STILL_IN_BOX.format(title=title))
    logger.info("WhatsApp: message sent (%d characters)", len(text))
    return SENT.format(title=title)


# ---- the real window (Windows UI Automation through comtypes) ----------------
_TreeScope_Descendants = 4


class DesktopWhatsApp:
    """The running WhatsApp Desktop, read through Windows UI Automation. It
    reads, and focuses a box with a click; it never types (send_message's
    `keys` does that)."""

    def __init__(self, uia: Any, uia_mod: Any, win32gui: Any, win32process: Any, win32con: Any, psutil: Any):
        self._uia, self._m = uia, uia_mod
        self._gui, self._proc, self._con, self._psutil = win32gui, win32process, win32con, psutil
        self._edit = uia.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId, uia_mod.UIA_EditControlTypeId)
        self._doc = uia.CreatePropertyCondition(uia_mod.UIA_ControlTypePropertyId,
                                                uia_mod.UIA_DocumentControlTypeId)

    @classmethod
    def connect(cls) -> Optional["DesktopWhatsApp"]:
        """None when UI Automation can't be used here (no pywin32/comtypes)."""
        try:
            import comtypes  # noqa: PLC0415
            import comtypes.client  # noqa: PLC0415
            import psutil  # noqa: PLC0415
            import win32con  # noqa: PLC0415
            import win32gui  # noqa: PLC0415
            import win32process  # noqa: PLC0415
            # pyautogui makes the process DPI-aware when imported (Wave imports
            # it at start anyway): UI Automation's rectangles and the clicks
            # then use the same, physical, screen coordinates.
            import pyautogui  # noqa: F401,PLC0415
            try:
                comtypes.CoInitialize()       # this thread may not have COM yet
            except Exception:
                pass                          # already set up another way - UI Automation works in either
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as uia_mod  # noqa: PLC0415
            uia = comtypes.client.CreateObject(uia_mod.CUIAutomation, interface=uia_mod.IUIAutomation)
            return cls(uia, uia_mod, win32gui, win32process, win32con, psutil)
        except Exception as e:
            logger.warning("UI Automation isn't available for WhatsApp: %s", e)
            return None

    # -- windows and processes --
    def _pid_name(self, pid: int) -> str:
        try:
            return (self._psutil.Process(pid).name() or "").lower()
        except Exception:
            return ""

    def app_window(self) -> Optional[int]:
        """The visible, titled top-level window of a WhatsApp process - the one
        titled "WhatsApp" if it has others (a call, a photo viewer). Found by
        process, not by title: a browser tab or a folder can be called
        "WhatsApp" too."""
        found: List[int] = []

        def visit(hwnd: int, _: Any) -> None:
            if not self._gui.IsWindowVisible(hwnd) or not self._gui.GetWindowText(hwnd):
                return
            _, pid = self._proc.GetWindowThreadProcessId(hwnd)
            if self._pid_name(pid) in WHATSAPP_EXES:
                found.append(hwnd)

        self._gui.EnumWindows(visit, None)
        named = [h for h in found if "whatsapp" in self._gui.GetWindowText(h).lower()]
        windows = named or found
        return windows[0] if windows else None

    def _process_ids(self, hwnd: int) -> Set[int]:
        _, pid = self._proc.GetWindowThreadProcessId(hwnd)
        pids = {pid}
        try:
            pids.update(c.pid for c in self._psutil.Process(pid).children(recursive=True))
        except Exception:
            pass
        return pids

    def is_foreground(self) -> bool:
        hwnd = self.app_window()
        if hwnd is None:
            return False
        _, fg_pid = self._proc.GetWindowThreadProcessId(self._gui.GetForegroundWindow())
        return fg_pid in self._process_ids(hwnd)

    def _became_foreground(self, wait_s: float) -> bool:
        end = time.monotonic() + wait_s
        while not self.is_foreground():
            if time.monotonic() >= end:
                return False
            time.sleep(0.2)
        return True

    def bring_to_front(self) -> bool:
        hwnd = self.app_window()
        if hwnd is None:
            return False
        try:
            if self._gui.IsIconic(hwnd):
                self._gui.ShowWindow(hwnd, self._con.SW_RESTORE)
            self._gui.SetForegroundWindow(hwnd)
        except Exception as e:                # Windows' foreground lock refuses now and then
            logger.debug("SetForegroundWindow refused: %s", e)
        if self._became_foreground(1.0):
            return True
        try:                                  # the shell may bring it forward when Wave can't
            os.startfile("whatsapp:")
        except OSError as e:
            logger.debug("whatsapp: activation failed: %s", e)
        return self._became_foreground(3.0)

    # -- the page --
    def snapshot(self) -> Snapshot:
        hwnd = self.app_window()
        if hwnd is None:
            return Snapshot()
        try:
            root = self._uia.ElementFromHandle(hwnd)
            # The app window reaches its page through many duplicate paths
            # (5 s to search it all); the page's own Document is ~20 ms.
            page = root.FindFirst(_TreeScope_Descendants, self._doc) or root
            edits = page.FindAll(_TreeScope_Descendants, self._edit)
            search = compose = None
            label = ""
            for i in range(edits.Length):
                el = edits.GetElement(i)
                name = " ".join((el.CurrentName or "").split())
                low = name.lower()
                if search is None and low.startswith(SEARCH_PREFIX):
                    search = el
                elif compose is None and low.startswith(COMPOSE_LABEL):
                    compose, label = el, name
            return Snapshot(True, search, compose, label)
        except Exception as e:                # the page is still being built
            logger.debug("WhatsApp page not readable yet: %s", e)
            return Snapshot(True)

    def _is_whatsapp_at(self, x: int, y: int) -> bool:
        """Is the window under (x, y) WhatsApp's own - its frame or its page?"""
        try:
            app = self.app_window()
            hwnd = self._gui.WindowFromPoint((x, y))
            if app is None or not hwnd:
                return False
            _, pid = self._proc.GetWindowThreadProcessId(hwnd)
            return pid in self._process_ids(app)
        except Exception:
            return False

    def focus(self, element: Any) -> bool:
        """Puts the keyboard focus in `element` with a click on its middle, as a
        person would. UI Automation's own SetFocus moved the focus inside
        WhatsApp's page but left Windows' keyboard focus on the WinUI frame
        around it, so typed keys never reached the box (seen live). The click
        happens only where WhatsApp itself is the window under the pointer."""
        try:
            r = element.CurrentBoundingRectangle
            x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
            if r.right <= r.left or r.bottom <= r.top:
                return False
        except Exception as e:
            logger.debug("No place to click: %s", e)
            return False
        if not self.is_foreground() or not self._is_whatsapp_at(x, y):
            return False
        import pyautogui  # noqa: PLC0415
        pyautogui.click(x, y)
        end = time.monotonic() + FOCUS_TIMEOUT_S
        while True:
            try:
                if element.CurrentHasKeyboardFocus:
                    return True
            except Exception:
                return False
            if time.monotonic() >= end:
                return False
            time.sleep(0.1)

    def text_of(self, element: Any) -> Optional[str]:
        try:
            pattern = element.GetCurrentPattern(self._m.UIA_ValuePatternId)
            value = pattern.QueryInterface(self._m.IUIAutomationValuePattern).CurrentValue
            return str(value or "")
        except Exception as e:
            logger.debug("Couldn't read the box: %s", e)
            return None


# ---- typing any character ------------------------------------------------------
# pyautogui.write() silently skips every character a US keyboard can't type, so a
# Hindi message went out empty or cut short. SendInput with KEYEVENTF_UNICODE
# types the character itself, whatever the keyboard layout.
_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004


# WORD/DWORD/LONG are 16/32/32 bits on Windows; ULONG_PTR is pointer-sized.
# The mouse member is there only so the union - and INPUT - has its real size
# (40 bytes on 64-bit Windows): SendInput refuses any other.
class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("mouseData", ctypes.c_uint32),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


def unicode_key_events(text: str) -> List[Tuple[int, int]]:
    """(UTF-16 unit, flags) for a key down and up per unit - an emoji is two units."""
    units = text.encode("utf-16-le")
    events: List[Tuple[int, int]] = []
    for i in range(0, len(units), 2):
        code = int.from_bytes(units[i:i + 2], "little")
        events += [(code, _KEYEVENTF_UNICODE), (code, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP)]
    return events


def type_unicode(text: str, chunk: int = 32, pause_s: float = 0.01) -> None:
    """Types `text` into the focused control of the window in front."""
    events = unicode_key_events(text)
    send = ctypes.windll.user32.SendInput  # type: ignore[attr-defined]
    for start in range(0, len(events), 2 * chunk):
        batch = events[start:start + 2 * chunk]
        array = (_INPUT * len(batch))(*[
            _INPUT(_INPUT_KEYBOARD, _INPUTUNION(ki=_KEYBDINPUT(0, code, flags, 0, 0))) for code, flags in batch])
        if send(len(batch), array, ctypes.sizeof(_INPUT)) != len(batch):
            raise OSError("Windows refused the typed keys")
        time.sleep(pause_s)


class DesktopKeys:
    """The real keyboard: pyautogui for keys, type_unicode for text."""

    def hotkey(self, *keys: str) -> None:
        import pyautogui  # noqa: PLC0415
        pyautogui.hotkey(*keys)

    def press(self, key: str) -> None:
        import pyautogui  # noqa: PLC0415
        pyautogui.press(key)

    def type_text(self, text: str) -> None:
        type_unicode(text)
