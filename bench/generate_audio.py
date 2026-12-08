"""Generate the audio side of the benchmark: synthetic interview answers.

A source-filter speech synthesiser (glottal pulse train -> formant cascade ->
lip radiation) gives us a waveform with real speech structure: harmonic stacks,
formant transitions, syllable rhythm, jitter, breath noise and pauses.  On top
of that we inject the four artefacts that matter in remote hiring:

    splice        two different speakers cut together with no crossfade
    tts_smooth    neural-TTS style: no jitter, no breath, band-limited, quantised F0
    flat_prosody  F0 range squashed and energy envelope flattened (replayed audio)
    noise_gate    aggressive denoising: breath and room tone removed

Everything is deterministic given ``--seed``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import lfilter

SR = 16000
DUR = 3.6
FAMILIES = ["splice", "tts_smooth", "flat_prosody", "noise_gate"]

VOWELS = {  # F1, F2, F3 (Hz)
    "a": (730, 1090, 2440), "e": (530, 1840, 2480), "i": (270, 2290, 3010),
    "o": (570, 840, 2410), "u": (300, 870, 2240),
}
VOWEL_KEYS = list(VOWELS)


def _resonator(freq: float, bw: float, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    """Two-pole resonator normalised to unit gain at its centre frequency.

    Without the normalisation a cascade of three resonators loses ~1e-5 of its
    amplitude, and the added breath/fricative noise would then dominate the
    waveform - which is exactly the bug that made the first version of this
    generator sound like noise.
    """
    r = np.exp(-np.pi * bw / sr)
    theta = 2 * np.pi * freq / sr
    a = np.array([1.0, -2 * r * np.cos(theta), r * r])
    b = np.array([1.0 - r])
    z = np.exp(-1j * np.linspace(0, np.pi, 2048))
    h = b[0] / (a[0] + a[1] * z + a[2] * z ** 2)
    peak = np.abs(h).max()
    return b / max(peak, 1e-9), a


def _glottal_pulses(f0: np.ndarray, jitter: float, rng: np.random.Generator) -> np.ndarray:
    """Impulse train at F0 (with jitter), shaped by a Rosenberg glottal pulse.

    The pulse must stay *broadband*: filtering the impulse train with a 180 Hz
    resonator turns it into a narrow tone that the formant cascade then
    attenuates to nothing.  A Rosenberg pulse keeps the -12 dB/oct source tilt
    and still excites F1-F3.
    """
    out = np.zeros(len(f0), np.float32)
    phase = 0.0
    while True:
        i = int(phase)
        if i >= len(out) - 1:
            break
        out[i] += 1.0
        phase += max(SR / (f0[i] * (1.0 + jitter * rng.normal())), 8.0)

    # Rosenberg pulse, ~4 ms, two phases (open / closing)
    n_p = int(0.004 * SR)
    t1 = int(0.62 * n_p)
    g = np.zeros(n_p, np.float32)
    g[:t1] = 0.5 * (1 - np.cos(np.pi * np.arange(t1) / t1))
    g[t1:] = np.cos(np.pi * np.arange(n_p - t1) / (2 * (n_p - t1)))
    return np.convolve(out, g, mode="same").astype(np.float32)


def synthesise(seed: int, f0_base: float = 118.0, formant_scale: float = 1.0,
               jitter: float = 0.012, breath: float = 0.02,
               f0_range: float = 0.16, gate: bool = False,
               lowpass_hz: float | None = None,
               declination: float = 0.12) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * DUR)
    t = np.arange(n) / SR

    # ---- F0 contour: declination + slow accent + jitter -------------------
    decl = 1.0 - declination * (t / DUR)
    accent = 1.0 + f0_range * np.sin(2 * np.pi * 0.55 * t + rng.uniform(0, 6.28))
    accent *= 1.0 + 0.35 * f0_range * np.sin(2 * np.pi * 1.7 * t)
    f0 = f0_base * decl * accent

    src = _glottal_pulses(f0, jitter, rng)

    # ---- syllable / word structure ---------------------------------------
    env = np.zeros(n, np.float32)
    pos = int(0.10 * SR)
    while pos < n - int(0.12 * SR):
        n_syl = rng.integers(2, 5)
        for _ in range(n_syl):
            dur = rng.uniform(0.11, 0.20)
            ln = int(dur * SR)
            if pos + ln >= n:
                break
            win = np.hanning(ln).astype(np.float32) ** 0.6
            env[pos:pos + ln] = np.maximum(env[pos:pos + ln], win)
            pos += ln
        pos += int(rng.uniform(0.05, 0.13) * SR)      # inter-word gap

    # ---- formant cascade with per-syllable vowels ------------------------
    out = np.zeros(n, np.float32)
    seg = int(0.18 * SR)
    word = int(seg * 4)
    order = rng.permutation(len(VOWEL_KEYS))
    for start in range(0, n, seg):
        end = min(start + seg, n)
        # Coarticulation: one vowel per word, not per block.  Real speech does
        # not jump between /a/ and /i/ every 180 ms, and the jumps made the
        # within-speaker spectral variance as large as a speaker change.
        v = VOWELS[VOWEL_KEYS[order[(start // word) % len(order)]]]
        x = src[start:end]
        for k, (f, bw) in enumerate(zip(v, (70, 110, 160))):
            b, a = _resonator(f * formant_scale, bw)
            x = lfilter(b, a, x)
        out[start:end] = x

    # Lip radiation, then renormalise: a three-stage formant cascade loses about
    # 60 dB, and without rescaling here the breath noise added below would
    # dominate the waveform.
    out = np.diff(out, prepend=0.0)
    out *= env
    # Normalise *after* the envelope: otherwise a single sample sets the scale
    # and the breath noise added below sits only 14 dB under the speech, which
    # destroys the periodicity the F0 tracker needs.
    out /= np.max(np.abs(out)) + 1e-12

    # ---- fricatives + breath ---------------------------------------------
    for _ in range(int(rng.integers(3, 6))):
        st = int(rng.uniform(0.05, 0.9) * n)
        ln = int(rng.uniform(0.03, 0.06) * SR)
        noise = rng.normal(0, 1, ln).astype(np.float32)
        b, a = _resonator(4200.0, 2200.0)
        out[st:st + ln] += 0.10 * lfilter(b, a, noise)[: len(out[st:st + ln])]

    if breath > 0:
        out += breath * rng.normal(0, 1, n).astype(np.float32) * env

    # ---- tamper-specific post-processing ---------------------------------
    if gate:
        thr = 0.02 * np.max(np.abs(out))
        mask = np.abs(out) > thr
        out *= mask                                  # hard gate: kills room tone
    if lowpass_hz is not None:
        from scipy.signal import butter
        b, a = butter(4, lowpass_hz / (SR / 2), btype="low")
        out = lfilter(b, a, out).astype(np.float32)

    out /= (np.max(np.abs(out)) + 1e-9)
    return (out * 0.85).astype(np.float32)


def make_clip(seed: int, family: str | None) -> np.ndarray:
    rng = np.random.default_rng(seed + 991)
    if family is None:
        return synthesise(seed, f0_base=float(rng.uniform(95, 165)))

    if family == "splice":
        a = synthesise(seed, f0_base=float(rng.uniform(95, 115)), formant_scale=0.96)
        b = synthesise(seed + 7, f0_base=float(rng.uniform(165, 200)), formant_scale=1.14)
        cut = len(a) // 2
        return np.concatenate([a[:cut], b[cut:]]).astype(np.float32)

    if family == "tts_smooth":
        # no jitter, no breath, band-limited, quantised F0
        x = synthesise(seed, jitter=0.0, breath=0.0, lowpass_hz=5200.0,
                       f0_range=0.06, f0_base=float(rng.uniform(110, 150)))
        return x

    if family == "flat_prosody":
        # monotone delivery + levelled loudness, as produced by replaying a
        # recording through an AGC: no declination, no accent, compressed
        # envelope, minimal jitter.
        x = synthesise(seed, f0_range=0.006, jitter=0.003, declination=0.0,
                       f0_base=float(rng.uniform(110, 150)))
        return (np.sign(x) * np.abs(x) ** 0.35).astype(np.float32)

    if family == "noise_gate":
        return synthesise(seed, gate=True, breath=0.0,
                          f0_base=float(rng.uniform(100, 160)))

    raise ValueError(family)


def build(out_dir: Path, seed: int = 20261208, n_real: int = 24, per_family: int = 6) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    truth: dict[str, dict] = {}
    cases: list[str | None] = [None] * n_real
    for fam in FAMILIES:
        cases += [fam] * per_family

    order = rng.permutation(len(cases))
    for idx, j in enumerate(order):
        family = cases[int(j)]
        y = make_clip(int(seed + idx * 13), family)
        name = f"aud_{idx:03d}.wav"
        wavfile.write(out_dir / name, SR, (np.clip(y, -1, 1) * 32767).astype(np.int16))
        truth[name] = {
            "label": 0 if family is None else 1,
            "family": family or "authentic",
            "split": "train" if idx % 2 == 0 else "test",
        }

    (out_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2))
    return truth


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent / "data" / "audio"))
    ap.add_argument("--seed", type=int, default=20261208)
    args = ap.parse_args()
    t = build(Path(args.out), args.seed)
    pos = sum(v["label"] for v in t.values())
    print(f"wrote {len(t)} clips to {args.out}  ({pos} tampered / {len(t) - pos} authentic)")
