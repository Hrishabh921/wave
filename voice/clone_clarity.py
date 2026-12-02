"""
voice/clone_clarity.py — Tier 68: the cloned voice, clear.

XTTS-v2 copies the sound of its voice sample along with the voice. The
sample Wave speaks with is a phone voice note, and measured on the owner's
PC (files only, nothing played) every sentence the clone said had its
faults, larger: against the long-term spectrum of normal speech, +15 dB at
250 Hz (the speaker's pitch - boomy), +11 dB at 1 kHz (honky, "phone"),
-12 to -15 dB at 3-4 kHz (muffled), peaks up to 0.99 of full scale - and the
roughest stretches of the sample (its first and last seconds) made the
voice rougher still (harmonics-to-noise ratio 4.5 dB there, ~10 dB in the
middle). The owner heard it as noise and a cracked ("fati fati") voice.

Two fixes live here:

  * clearest_parts() - which parts of the sample the clone learns from
    (used by voice/clone_xtts.py): its clearest stretches, the rough ones
    left out;
  * polish() - each sentence once the clone has said it (voice/tts.py):
      - a high-pass at HIGH_PASS_HZ: nothing a laptop speaker can play, only
        what makes it rattle;
      - a tone correction worked out once per voice (Profile) - from the
        sample at first, then (Calibration) from the clone's own first
        CALIBRATION_SECONDS of speech: per third-octave band, how far the
        voice lies from normal speech.
        Peaks are cut (up to MAX_CUT_DB); dips are lifted only as far as
        the band holds voice rather than noise (band_periodicity(): on the
        owner's sample 3-5 kHz is ~80% noise, and lifting it there only
        made the voice hoarser), and below LOW_CUT_ONLY_HZ - where the
        speaker's own pitch decides the levels - never. A sample that
        already sounds like normal speech is left (almost) as it is;
      - one level for every sentence: speech at TARGET_DBFS, peaks held
        under PEAK_CEILING by a smooth gain (no clipping, no waveshaping);
      - FADE_MS fades at both ends (no click where a sentence starts or
        ends).

Pure numpy/scipy - no model, no download.
"""
import hashlib
import json
import logging
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger("TTS.clarity")

VERSION = 1                 # part of the cloned phrase cache's key (voice/tts.py)
HIGH_PASS_HZ = 90.0
MAX_CUT_DB = 9.0
MAX_BOOST_DB = 9.0
MAX_BOOST_TOP_DB = 4.0      # above 5 kHz
LOW_CUT_ONLY_HZ = 400       # below this, only cuts
NOISE_PERIODICITY = 0.25    # a band this aperiodic (or less) is noise: no lift at all...
VOICE_PERIODICITY = 0.70    # ...this periodic (or more) is voice: the full lift
SMOOTHING = (0.2, 0.6, 0.2) # each band's correction shared with its neighbours
TARGET_DBFS = -18.0         # speech level (RMS of the voiced 20 ms frames)
PEAK_CEILING = 10 ** (-3.0 / 20)
FADE_MS = 8.0
FIR_TAPS = 1023
MIN_SECONDS = 0.1           # anything shorter passes through untouched
MIN_VOICED_FRAMES = 10
CALIBRATION_SECONDS = 12.0  # of the clone's own voice, before Calibration learns from it
REFERENCE_SECONDS = 24.0    # the most of a voice sample the clone learns from (clearest_parts())

# The long-term average spectrum of normal speech (after Byrne et al. 1994,
# male and female voices together): third-octave band centre (Hz) -> level
# (dB). Only its shape is used.
SPEECH_SPECTRUM = (
    (125, 57.7), (160, 56.8), (200, 60.2), (250, 60.3), (315, 59.0), (400, 62.1), (500, 62.1),
    (630, 60.5), (800, 56.8), (1000, 53.7), (1250, 53.0), (1600, 52.0), (2000, 48.7), (2500, 48.1),
    (3150, 46.8), (4000, 45.6), (5000, 44.5), (6300, 44.3), (8000, 43.7),
)
_ANCHOR = (400, 500, 630)   # the bands the correction is measured against (left at ~0 dB)


# ------------------------------------------------------------ measuring

def _voiced(x: np.ndarray, rate: int) -> np.ndarray:
    """The 20 ms frames within 30 dB of the loudest - the speech, not the
    pauses - joined back together."""
    frame = max(1, int(rate * 0.02))
    n = len(x) // frame
    if n == 0:
        return x
    frames = x[: n * frame].reshape(n, frame)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    return frames[rms >= rms.max() * 10 ** (-30 / 20)].ravel()


def _frames(x: np.ndarray, rate: int, floor_db: float):
    """40 ms Hann-windowed frames every 20 ms, the ones within floor_db of
    the loudest: (frames, their start indices, frame length)."""
    frame, hop = int(0.04 * rate), int(0.02 * rate)
    if frame < 8 or len(x) < frame:
        return np.zeros((0, max(frame, 1))), np.zeros(0, dtype=int), frame
    count = 1 + (len(x) - frame) // hop
    starts = hop * np.arange(count)
    frames = x[starts[:, None] + np.arange(frame)[None, :]] * np.hanning(frame)[None, :]
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    keep = (rms > 1e-4) & (rms >= rms.max() * 10 ** (-floor_db / 20))
    return frames[keep], starts[keep], frame


def _autocorrelation(frames: np.ndarray, frame: int) -> np.ndarray:
    """Each frame's autocorrelation for lags 0..frame-1, normalised (lag 0 = 1)."""
    nfft = 1 << int(np.ceil(np.log2(2 * frame)))
    ac = np.fft.irfft(np.abs(np.fft.rfft(frames, n=nfft, axis=1)) ** 2, n=nfft, axis=1)[:, :frame]
    return ac / np.maximum(ac[:, :1], 1e-12)


def _pitch_lags(rate: int):
    return int(rate / 400), int(rate / 75)       # a voice's pitch: 75-400 Hz


def voicing_hnr(x, rate: int) -> float:
    """Median harmonics-to-noise ratio (dB) of the voiced 40 ms frames - how
    clean, not rough or breathy, a voice sounds there. NaN when fewer than
    MIN_VOICED_FRAMES frames are voiced."""
    frames, _, frame = _frames(np.asarray(x, dtype=np.float64), rate, 30.0)
    if len(frames) < MIN_VOICED_FRAMES:
        return float("nan")
    lo, hi = _pitch_lags(rate)
    peak = _autocorrelation(frames, frame)[:, lo:hi].max(axis=1)
    peak = peak[(peak > 0.3) & (peak < 0.999)]
    if len(peak) < MIN_VOICED_FRAMES:
        return float("nan")
    return float(np.median(10 * np.log10(peak / (1 - peak))))


def clearest_parts(x, rate: int, want_s: Optional[float] = None, piece_s: float = 3.0, keep_s: float = 9.0,
                   margin_db: float = 1.0) -> List[Tuple[int, int]]:
    """[(start, end), ...] - the clearest stretches of a voice sample, in
    time order, as sample indices. The sample is cut into piece_s pieces;
    those more than margin_db rougher (lower voicing_hnr()) than the median
    piece, or holding no voice, are left out, and of the rest the clearest
    are kept, up to want_s seconds (REFERENCE_SECONDS) - at least keep_s
    seconds stay. A phone note is roughest where it's laughed, breathed or
    shouted into, picked up or put down. A sample that is even throughout
    and no longer than want_s comes back whole: [(0, len)].

    Tier 68, the owner's 21 s sample (pieces 4.5 / 8.8 / 10.0 / 9.2 / 9.4 /
    6.2 / 4.4 dB): 3-15 s are kept, and the clone said the test sentences
    with a clearer voice (HNR 8.8 -> 9.8 dB) that matched the sample better
    (speaker similarity 0.66 -> 0.69)."""
    want_s = REFERENCE_SECONDS if want_s is None else want_s
    x = np.asarray(x, dtype=np.float64)
    n, piece = len(x), int(piece_s * rate)
    if piece <= 0 or n < 2 * piece or n <= keep_s * rate:
        return [(0, n)]
    pieces = [[a, min(n, a + piece)] for a in range(0, n, piece)]
    if len(pieces) > 1 and pieces[-1][1] - pieces[-1][0] < piece // 2:
        pieces[-2][1] = n                       # a short tail joins the piece before it
        pieces.pop()
    hnr = [voicing_hnr(x[a:b], rate) for a, b in pieces]
    known = [h for h in hnr if h == h]
    if len(known) < 2:
        return [(0, n)]
    floor = float(np.median(known)) - margin_db
    score = [h if h == h else float("-inf") for h in hnr]
    ranked = sorted(range(len(pieces)), key=lambda i: -score[i])     # clearest first; ties: earlier first
    chosen, total = [], 0
    for i in ranked:
        if score[i] < floor or total >= want_s * rate:
            break
        chosen.append(i)
        total += pieces[i][1] - pieces[i][0]
    for i in ranked[len(chosen):]:              # too little left: the next clearest, rough or not
        if total >= keep_s * rate:
            break
        chosen.append(i)
        total += pieces[i][1] - pieces[i][0]
    runs: List[List[int]] = []
    for i in sorted(chosen):
        a, b = pieces[i]
        if runs and runs[-1][1] == a:
            runs[-1][1] = b
        else:
            runs.append([a, b])
    return [(a, b) for a, b in runs]


def assemble(x, runs, rate: int, fade_s: float = 0.02) -> np.ndarray:
    """The stretches `runs` (clearest_parts()) of `x` joined into one clip,
    with fade_s cross-fades where they meet (no click at a join)."""
    x = np.asarray(x, dtype=np.float32)
    if not runs:
        return x[:0]
    out = x[runs[0][0]:runs[0][1]].copy()
    fade = int(fade_s * rate)
    for a, b in runs[1:]:
        part = x[a:b]
        k = min(fade, len(out), len(part))
        if k > 1:
            ramp = np.linspace(0.0, 1.0, k, dtype=np.float32)
            out[-k:] = out[-k:] * (1.0 - ramp) + part[:k] * ramp
            part = part[k:]
        out = np.concatenate([out, part])
    return out


def band_levels(x, rate: int) -> dict:
    """Third-octave band levels (dB) of the speech in `x`, for the
    SPEECH_SPECTRUM bands below the Nyquist frequency."""
    from scipy.signal import welch  # noqa: PLC0415

    voiced = _voiced(np.asarray(x, dtype=np.float64), rate)
    if len(voiced) < 2048:
        return {}
    freqs, power = welch(voiced, fs=rate, nperseg=2048)
    levels = {}
    for centre, _ in SPEECH_SPECTRUM:
        lo, hi = centre * 2 ** (-1 / 6), centre * 2 ** (1 / 6)
        if hi >= rate / 2:
            break
        inside = (freqs >= lo) & (freqs < hi)
        if inside.any():
            levels[centre] = 10 * np.log10(power[inside].sum() + 1e-20)
    return levels


def band_periodicity(x, rate: int, centres) -> dict:
    """centre -> how much of the octave around it is voice: the median
    normalised autocorrelation at the speaker's pitch period over the voiced
    frames - 1 for pure harmonics, 0 for noise. On the owner's sample: ~0.9
    below 1 kHz, 0.66 at 1-2 kHz, 0.37 at 2-3 kHz, 0.18 at 3-5 kHz."""
    from scipy.signal import butter, sosfiltfilt  # noqa: PLC0415

    x = np.asarray(x, dtype=np.float64)
    frames, starts, frame = _frames(x, rate, 25.0)
    if len(frames) < MIN_VOICED_FRAMES:
        return {}
    lo, hi = _pitch_lags(rate)
    ac = _autocorrelation(frames, frame)
    lags = lo + ac[:, lo:hi].argmax(axis=1)
    voiced = ac[np.arange(len(lags)), lags] > 0.5
    if voiced.sum() < MIN_VOICED_FRAMES:
        return {}
    starts, lags = starts[voiced], lags[voiced]
    window = np.hanning(frame)[None, :]
    out = {}
    for c in centres:
        low, high = c / np.sqrt(2.0), min(c * np.sqrt(2.0), rate / 2 * 0.98)
        if low >= high:
            continue
        band = sosfiltfilt(butter(4, [low, high], btype="bandpass", fs=rate, output="sos"), x)
        band_ac = _autocorrelation(band[starts[:, None] + np.arange(frame)[None, :]] * window, frame)
        out[c] = float(np.median(np.clip(band_ac[np.arange(len(lags)), lags], 0.0, 1.0)))
    return out


def correction(levels: dict, periodicity: Optional[dict] = None) -> dict:
    """Band centre -> gain (dB) that brings `levels` towards the shape of
    normal speech, relative to the anchor bands. Cuts go to MAX_CUT_DB;
    lifts to MAX_BOOST_DB (MAX_BOOST_TOP_DB above 5 kHz), scaled by how much
    of the band is voice when `periodicity` is given, and none below
    LOW_CUT_ONLY_HZ. Lightly smoothed across neighbouring bands."""
    target = dict(SPEECH_SPECTRUM)
    if not all(c in levels for c in _ANCHOR):
        return {}
    offset = np.mean([levels[c] - target[c] for c in _ANCHOR])
    centres = [c for c, _ in SPEECH_SPECTRUM if c in levels]
    raw = []
    for c in centres:
        if c < LOW_CUT_ONLY_HZ:
            top = 0.0
        else:
            top = MAX_BOOST_DB if c <= 5000 else MAX_BOOST_TOP_DB
            if periodicity is not None:
                p = periodicity.get(c)
                share = 0.0 if p is None else (p - NOISE_PERIODICITY) / (VOICE_PERIODICITY - NOISE_PERIODICITY)
                top *= float(np.clip(share, 0.0, 1.0))
        raw.append(float(np.clip(target[c] - (levels[c] - offset), -MAX_CUT_DB, top)))
    smooth = np.convolve(np.pad(raw, 1, mode="edge"), np.asarray(SMOOTHING)[::-1], mode="valid")
    return {c: round(float(g), 2) for c, g in zip(centres, smooth)}


# -------------------------------------------------------------- profile

class Profile:
    """The tone correction for one voice sample (see correction()), as a
    linear-phase FIR per sample rate. Empty - no tone change - when the
    sample can't be read or is too short to measure."""

    def __init__(self, gains: dict):
        self.gains = dict(gains)
        self._fir: Dict[int, Optional[np.ndarray]] = {}

    @classmethod
    def from_sample(cls, path: str, trim: bool = True) -> "Profile":
        """Measured on the parts of the sample the clone learns from
        (clearest_parts() when `trim`, as voice/clone_xtts.py does)."""
        try:
            import soundfile  # noqa: PLC0415
            data, rate = soundfile.read(path, dtype="float32", always_2d=True)
            mono, rate = data.mean(axis=1).astype(np.float64), int(rate)
            if trim:
                mono = assemble(mono, clearest_parts(mono, rate), rate).astype(np.float64)
            levels = band_levels(mono, rate)
            gains = correction(levels, band_periodicity(mono, rate, [c for c in levels if c >= LOW_CUT_ONLY_HZ]))
        except Exception as e:
            logger.info(f"voice sample not measured for the clarity filter ({e}) - level only")
            gains = {}
        if gains:
            logger.info("Clarity filter from the voice sample: "
                        + ", ".join(f"{c} Hz {g:+.1f} dB" for c, g in gains.items()))
        return cls(gains)

    def fir(self, rate: int):
        """The correction as FIR_TAPS taps at `rate`, or None if there's none."""
        if not self.gains:
            return None
        if rate not in self._fir:
            from scipy.signal import firwin2  # noqa: PLC0415

            nyquist = rate / 2.0
            centres = [c for c in sorted(self.gains) if c < nyquist * 0.9]
            if not centres:
                self._fir[rate] = None
                return None
            freqs = [0.0] + [float(c) for c in centres]
            gains_db = [self.gains[centres[0]]] + [self.gains[c] for c in centres]
            top = min(nyquist * 0.95, centres[-1] * 1.5)
            if top > centres[-1]:
                freqs.append(top)
                gains_db.append(0.0)              # back to flat above the last band
            freqs.append(nyquist)
            gains_db.append(0.0)
            self._fir[rate] = firwin2(FIR_TAPS, freqs, [10 ** (g / 20) for g in gains_db], fs=rate)
        return self._fir[rate]


class Calibration:
    """A voice's Profile learned from the clone's OWN output. XTTS-v2 says a
    sample's faults larger than the sample has them (the owner's: +11 dB at
    1 kHz in what the clone said, +6 dB in the sample itself), so a
    correction worked out on the sample falls short. add() is given each
    sentence the clone renders, unpolished; once CALIBRATION_SECONDS of
    voice have come together, the correction is worked out on them and kept
    in `path` (JSON) - for this voice (`signature`) from then on, in later
    sessions too. Until then `profile` is None and the sample's is used."""

    def __init__(self, path: str, signature: str):
        self.path, self.signature = path, signature
        self.profile: Optional[Profile] = None
        self.profile_id = ""
        self._audio: List[np.ndarray] = []
        self._rate = 0
        self._seconds = 0.0
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") == VERSION and data.get("signature") == signature and data.get("gains"):
                self._use({int(k): float(v) for k, v in data["gains"].items()})
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _use(self, gains: dict):
        self.profile = Profile(gains)
        self.profile_id = hashlib.sha1(json.dumps(sorted(gains.items())).encode("utf-8")).hexdigest()[:10]

    def add(self, samples, rate: int):
        """Feeds one unpolished sentence; returns the learned Profile once
        there is one (None before)."""
        if self.profile is not None:
            return self.profile
        x = np.asarray(samples, dtype=np.float64)
        rate = int(rate)
        if x.ndim != 1 or rate <= 0 or len(x) < rate * MIN_SECONDS:
            return None
        if rate != self._rate:
            self._audio, self._seconds, self._rate = [], 0.0, rate
        self._audio.append(x)
        self._seconds += len(_voiced(x, rate)) / rate
        if self._seconds < CALIBRATION_SECONDS:
            return None
        audio = np.concatenate(self._audio)
        self._audio, self._seconds = [], 0.0
        levels = band_levels(audio, rate)
        gains = correction(levels, band_periodicity(audio, rate, [c for c in levels if c >= LOW_CUT_ONLY_HZ]))
        if not gains:
            return None
        self._use(gains)
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": VERSION, "signature": self.signature,
                           "gains": {str(c): g for c, g in gains.items()}}, f)
            os.replace(tmp, self.path)
        except OSError:
            logger.debug("couldn't keep the learned clarity filter", exc_info=True)
        logger.info("Clarity filter learned from the cloned voice itself: "
                    + ", ".join(f"{c} Hz {g:+.1f} dB" for c, g in gains.items()))
        return self.profile


_profiles: Dict[tuple, Profile] = {}


def profile_for(path: str, trim: bool = True) -> Profile:
    """The Profile of the voice sample at `path`, measured once per file
    version (path + size + modification time)."""
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_size, st.st_mtime_ns, bool(trim))
    except OSError:
        return Profile({})
    hit = _profiles.get(key)
    if hit is None:
        hit = _profiles[key] = Profile.from_sample(path, trim)
    return hit


# ---------------------------------------------------------------- polish

def _level(y: np.ndarray, rate: int) -> np.ndarray:
    from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d  # noqa: PLC0415

    voiced = _voiced(y, rate)
    rms = float(np.sqrt(np.mean(voiced ** 2))) if len(voiced) else 0.0
    if rms <= 1e-6:
        return y
    y = y * (10 ** (TARGET_DBFS / 20) / rms)
    reach = max(1, int(rate * 0.004))
    envelope = maximum_filter1d(np.abs(y), size=2 * reach + 1)
    gain = np.minimum(1.0, PEAK_CEILING / np.maximum(envelope, 1e-9))
    if gain.min() < 1.0:
        # Widened by a minimum filter, then averaged over the same span: the
        # smooth gain never rises above what any peak inside it needs.
        span = 2 * max(1, int(rate * 0.01)) + 1
        y = y * uniform_filter1d(minimum_filter1d(gain, size=span), size=span)
    return np.clip(y, -PEAK_CEILING, PEAK_CEILING)


def polish(samples, rate: int, profile: Optional[Profile] = None) -> np.ndarray:
    """One cloned sentence (float samples in -1..1) made clearer - see the
    module docstring. Returns float32; a clip under MIN_SECONDS, or
    silence, comes back unchanged."""
    x = np.asarray(samples, dtype=np.float32)
    rate = int(rate)
    if x.ndim != 1 or rate <= 0 or len(x) < rate * MIN_SECONDS or not np.any(x):
        return x
    from scipy.signal import butter, fftconvolve, sosfiltfilt  # noqa: PLC0415

    y = x.astype(np.float64) - float(np.mean(x))
    if HIGH_PASS_HZ < rate / 2:
        y = sosfiltfilt(butter(2, HIGH_PASS_HZ, btype="highpass", fs=rate, output="sos"), y)
    taps = profile.fir(rate) if profile is not None else None
    if taps is not None and len(y) > len(taps):
        y = fftconvolve(y, taps, mode="same")
    y = _level(y, rate)
    fade = min(len(y) // 4, int(rate * FADE_MS / 1000))
    if fade > 1:
        ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, fade))
        y[:fade] *= ramp
        y[-fade:] *= ramp[::-1]
    return y.astype(np.float32)
