"""
Procedural, copyright-free audio for ShanSpace.

Everything here is synthesised from maths (sine waves, noise, envelopes) by this
program, so there is NO third-party licence, no Content-ID claim and nothing to
attribute: you own the result.

  * generate_music()   -> evolving space ambient bed (4 moods)
  * build_sfx_track()  -> whooshes, impact, riser, ding placed on a timeline
  * list_music_library() -> your own downloaded tracks + licence info
"""
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from config import MUSIC_DIR, GENERATED_AUDIO_DIR

SR = 48000

MOODS = {
    "mysterious": {"label": "Mysterious deep space", "chords": [[45, 52, 57, 60], [41, 48, 53, 57], [48, 55, 60, 64], [43, 50, 55, 59]],
                   "chord_len": 8.0, "pulse": 0.0, "arp": 0.0, "shimmer": 1.0},
    "epic":       {"label": "Epic cinematic",        "chords": [[38, 45, 50, 53], [34, 41, 46, 50], [41, 48, 53, 57], [36, 43, 48, 52]],
                   "chord_len": 6.0, "pulse": 0.55, "arp": 0.5, "shimmer": 0.7},
    "calm":       {"label": "Calm & wonder",         "chords": [[48, 55, 59, 64], [45, 52, 57, 60], [41, 48, 52, 57], [43, 50, 55, 59]],
                   "chord_len": 9.0, "pulse": 0.0, "arp": 0.0, "shimmer": 1.4},
    "tense":      {"label": "Tense & dark",          "chords": [[33, 40, 44, 47], [34, 41, 45, 48], [32, 39, 43, 46], [33, 40, 44, 47]],
                   "chord_len": 7.0, "pulse": 0.9, "arp": 0.0, "shimmer": 0.3},
}


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _reverb(x: np.ndarray, seconds: float, wet: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / (SR * seconds / 4.5))
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-9
    total = len(x) + n - 1
    size = 1 << (total - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return ((1 - wet) * x + wet * y).astype(np.float32)


def _box(x: np.ndarray, k: int) -> np.ndarray:
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = (c[k:] - c[:-k]) / k
    return np.pad(out, (k // 2, len(x) - len(out) - k // 2))


def generate_music(duration: float, mood: str = "mysterious", seed: int = 7) -> np.ndarray:
    """Returns float32 array shaped (2, samples)."""
    cfg = MOODS.get(mood, MOODS["mysterious"])
    rng = np.random.default_rng(seed)
    n = int(duration * SR) + SR
    out = np.zeros((2, n), dtype=np.float32)
    overlap = 2.5
    seg_len = cfg["chord_len"] + overlap
    seg_n = int(seg_len * SR)
    t = np.arange(seg_n, dtype=np.float32) / SR
    env = np.ones(seg_n, dtype=np.float32)
    ramp = int(overlap * SR)
    env[:ramp] = np.sin(np.linspace(0, np.pi / 2, ramp)) ** 2
    env[-ramp:] = np.cos(np.linspace(0, np.pi / 2, ramp)) ** 2

    start, idx = 0.0, 0
    while start < duration + 1:
        chord = cfg["chords"][idx % len(cfg["chords"])]
        seg = np.zeros((2, seg_n), dtype=np.float32)
        for ch in range(2):
            for note_i, midi in enumerate(chord):
                for detune in (-0.0016, 0.0016):
                    f = _hz(midi) * (1 + detune * (1 if ch else -1))
                    phase = rng.uniform(0, 2 * np.pi)
                    sig = np.sin(2 * np.pi * f * t + phase)
                    sig += 0.35 * np.sin(2 * np.pi * 2 * f * t + phase)
                    sig += 0.12 * np.sin(2 * np.pi * 3 * f * t + phase)
                    seg[ch] += sig * (0.05 if note_i else 0.075)
            lfo = 0.85 + 0.15 * np.sin(2 * np.pi * (0.07 + 0.03 * ch) * t + rng.uniform(0, 6))
            seg[ch] *= lfo * env
        # sub drone on the chord root
        sub = np.sin(2 * np.pi * _hz(chord[0] - 12) * t) * 0.10 * env
        seg += sub
        s0 = int(start * SR)
        e0 = min(n, s0 + seg_n)
        out[:, s0:e0] += seg[:, : e0 - s0]
        start += cfg["chord_len"]
        idx += 1

    # shimmering high notes
    for _ in range(int(duration / 2.2 * cfg["shimmer"])):
        chord = cfg["chords"][int(rng.integers(len(cfg["chords"])))]
        midi = chord[int(rng.integers(len(chord)))] + 12 * int(rng.integers(2, 4))
        ln = float(rng.uniform(2.5, 5.0))
        tt = np.arange(int(ln * SR), dtype=np.float32) / SR
        sig = np.sin(2 * np.pi * _hz(midi) * tt) * np.sin(np.pi * tt / ln) ** 2 * 0.028
        pos = int(rng.uniform(0, max(0.1, duration - 1)) * SR)
        pan = float(rng.uniform(0.2, 0.8))
        e0 = min(n, pos + len(sig))
        out[0, pos:e0] += sig[: e0 - pos] * (1 - pan)
        out[1, pos:e0] += sig[: e0 - pos] * pan

    # heartbeat pulse
    if cfg["pulse"] > 0:
        period = 0.9 if mood != "tense" else 1.15
        kt = np.arange(int(0.55 * SR), dtype=np.float32) / SR
        kick = np.sin(2 * np.pi * (38 * kt + 90 * (1 - np.exp(-25 * kt)) / 25)) * np.exp(-kt * 7)
        for k in range(int(duration / period)):
            pos = int(k * period * SR)
            e0 = min(n, pos + len(kick))
            out[:, pos:e0] += (kick[: e0 - pos] * 0.20 * cfg["pulse"])[None, :]

    # plucked arpeggio
    if cfg["arp"] > 0:
        step = 0.45
        pt = np.arange(int(0.5 * SR), dtype=np.float32) / SR
        for k in range(int(duration / step)):
            chord = cfg["chords"][int(k * step // cfg["chord_len"]) % len(cfg["chords"])]
            midi = chord[[0, 2, 1, 3][k % 4]] + 24
            pluck = (np.sin(2 * np.pi * _hz(midi) * pt) + 0.3 * np.sin(4 * np.pi * _hz(midi) * pt)) * np.exp(-pt * 7) * 0.05 * cfg["arp"]
            pos = int(k * step * SR)
            e0 = min(n, pos + len(pluck))
            pan = 0.35 + 0.3 * (k % 2)
            out[0, pos:e0] += pluck[: e0 - pos] * (1 - pan)
            out[1, pos:e0] += pluck[: e0 - pos] * pan

    out = out[:, : int(duration * SR)]
    out[0] = _reverb(out[0], 2.4, 0.38, seed + 1)
    out[1] = _reverb(out[1], 2.4, 0.38, seed + 2)
    fade_in, fade_out = int(1.5 * SR), int(min(2.5, duration / 3) * SR)
    out[:, :fade_in] *= np.linspace(0, 1, fade_in, dtype=np.float32)
    out[:, -fade_out:] *= np.linspace(1, 0, fade_out, dtype=np.float32)
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.5).astype(np.float32)


# ---------------------------------------------------------------------------
# Sound effects
# ---------------------------------------------------------------------------
def _whoosh(rng, dur=0.6):
    n = int(dur * SR)
    noise = rng.standard_normal(n)
    t = np.linspace(0, 1, n)
    out = np.zeros(n)
    for i, k in enumerate((96, 48, 24, 12, 6, 3)):
        band = noise - _box(noise, k * 2) if i else _box(noise, k)
        centre = 0.15 + 0.14 * i
        out += _box(band, k) * np.exp(-((t - centre) / 0.16) ** 2) * (0.5 + 0.1 * i)
    out *= np.sin(np.pi * t) ** 1.5
    return out / (np.max(np.abs(out)) + 1e-9) * 0.55


def _impact(rng, dur=1.6):
    n = int(dur * SR)
    t = np.arange(n) / SR
    boom = np.sin(2 * np.pi * (34 * t + 110 * (1 - np.exp(-9 * t)) / 9)) * np.exp(-t * 2.6)
    burst = _box(rng.standard_normal(n), 14) * np.exp(-t * 14) * 1.6
    out = boom + burst * 0.6
    out = _reverb(out, 1.2, 0.3, 11)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.9


def _riser(rng, dur=2.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    p = t / dur
    noise = rng.standard_normal(n)
    hp = noise - _box(noise, 60)
    sweep = np.sin(2 * np.pi * (180 * t + (1900 - 180) * dur * (np.exp(2.2 * p) - 1) / (2.2 * (np.e ** 2.2 - 1)) * (dur and 1)))
    out = (hp * 0.5 + sweep * 0.45) * (p ** 2.2)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.6


def _ding(rng, dur=1.1):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d) for f, a, d in ((1318, 1.0, 4.5), (1976, 0.55, 6.0), (3640, 0.25, 9.0)))
    out[:80] *= np.linspace(0, 1, 80)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.4


def _pop(rng, dur=0.12):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.sin(2 * np.pi * (500 * t + 2500 * t * t)) * np.exp(-t * 30)
    return out / (np.max(np.abs(out)) + 1e-9) * 0.35


SFX_MAKERS = {"whoosh": _whoosh, "impact": _impact, "riser": _riser, "ding": _ding, "pop": _pop}


def build_sfx_track(events: list[dict], duration: float, name: str = "sfx") -> Path:
    """events: [{"t": seconds, "type": "whoosh|impact|riser|ding|pop", "gain": 0..1, "dur": optional}]
    Riser events are placed so that they END at t. Returns a stereo WAV path."""
    rng = np.random.default_rng(3)
    n = int(duration * SR)
    out = np.zeros((2, n), dtype=np.float32)
    for ev in events:
        maker = SFX_MAKERS.get(ev["type"])
        if not maker:
            continue
        kwargs = {"dur": ev["dur"]} if ev.get("dur") else {}
        sig = maker(rng, **kwargs).astype(np.float32) * float(ev.get("gain", 1.0))
        start = ev["t"] - (len(sig) / SR if ev["type"] == "riser" else 0.02)
        pos = int(start * SR)
        if pos < 0:
            sig = sig[-pos:]
            pos = 0
        e0 = min(n, pos + len(sig))
        if e0 <= pos:
            continue
        out[:, pos:e0] += sig[: e0 - pos][None, :]
    out = np.clip(out, -1, 1)
    path = GENERATED_AUDIO_DIR / f"{name}.wav"
    sf.write(path, out.T, SR)
    return path


def make_music_file(duration: float, mood: str, name: str) -> Path:
    audio = generate_music(duration, mood, seed=abs(hash(name)) % 10_000)
    path = GENERATED_AUDIO_DIR / f"{name}.wav"
    sf.write(path, audio.T, SR)
    return path


# ---------------------------------------------------------------------------
# User music library (tracks you download yourself) with licence tracking
# ---------------------------------------------------------------------------
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".aac", ".flac"}


def list_music_library() -> list[dict]:
    """Reads MUSIC_DIR. Optional music_licenses.json:
       {"track.mp3": {"license": "CC0", "source": "https://...", "attribution": ""}}"""
    licences = {}
    sidecar = MUSIC_DIR / "music_licenses.json"
    if sidecar.is_file():
        try:
            licences = json.loads(sidecar.read_text(encoding="utf-8"))
        except ValueError:
            licences = {}
    tracks = []
    for f in sorted(MUSIC_DIR.iterdir()):
        if f.is_file() and f.suffix.lower() in AUDIO_EXT:
            info = licences.get(f.name, {})
            tracks.append({
                "filename": f.name,
                "license": info.get("license", "unknown"),
                "source": info.get("source", ""),
                "attribution": info.get("attribution", ""),
            })
    return tracks
