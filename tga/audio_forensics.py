"""Audio forensics: is this interview answer spliced, resynthesised or replayed?

Nine measurements, all computed from the waveform with numpy/scipy only - no
librosa, no model download, so the whole pipeline runs on a laptop.

Design note on pitch
--------------------
A 25 ms frame holds only two or three pitch periods, and the autocorrelation of
a Hamming-windowed frame loses half its height at that lag.  Short-frame F0
tracking therefore produced octave errors on roughly a fifth of the frames, and
the resulting "prosodic range" was pure tracking noise (5.6 semitones for a
monotone source).  Everything pitch-related here uses a 60 ms analysis window
(eight periods) with a voicing gate; that made both the prosodic range and the
splice step reproducible.

f0_iqr_st        interquartile range of F0 in semitones - prosodic range
f0_half_step     |F0(last third) - F0(first third)| in semitones - splice detector
hnr              harmonics-to-noise ratio (peak normalised autocorrelation)
hf_ratio         energy above 4 kHz / total
spec_flatness    geometric/arithmetic mean of the magnitude spectrum
silence_ratio    fraction of frames below 1% of peak RMS (hard gating)
mfcc_delta_std   micro-dynamics of the spectral envelope
energy_range_db  p95-p5 of frame loudness in dB (levelled / replayed audio)
zcr              zero-crossing rate
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from scipy.fft import dct
from scipy.io import wavfile

from . import config
from .linear import LinearModel
from .schemas import Evidence

MODEL_PATH = config.RESULTS_DIR / "models" / "audio.json"
SR = 16000
FRAME, HOP = 400, 160        # 25 ms / 10 ms for spectral features
LFRAME, LHOP = 960, 240      # 60 ms / 15 ms for pitch

FEATURE_DOC = {
    "f0_iqr_st": "prosodic F0 range (semitones, IQR)",
    "f0_half_step": "F0 step between the first and last third (semitones)",
    "hnr": "harmonics-to-noise ratio (peak autocorrelation)",
    "hf_ratio": "energy above 4 kHz / total",
    "spec_flatness": "spectral flatness",
    "silence_ratio": "fraction of near-silent frames",
    "mfcc_delta_std": "MFCC delta standard deviation",
    "energy_range_db": "loudness range p95-p5 (dB)",
    "zcr": "zero-crossing rate",
}

# Fallback weights if results/models/audio.json is missing.  Signs follow the
# physics; the trained model supersedes them.
_HEURISTIC = LinearModel(
    features=["f0_iqr_st", "f0_half_step", "hnr", "hf_ratio", "spec_flatness",
              "silence_ratio", "mfcc_delta_std", "energy_range_db", "zcr"],
    coef=[-0.90, 1.20, 0.70, -1.10, -1.00, 0.90, 0.80, -0.90, 0.30],
    intercept=0.0,
    mean=[3.5, 1.8, 0.50, 0.22, 0.70, 0.16, 4.5, 24.0, 0.22],
    std=[2.5, 2.5, 0.15, 0.08, 0.25, 0.07, 1.2, 4.0, 0.08],
)


# --------------------------------------------------------------------------
# Signal utilities
# --------------------------------------------------------------------------
def _frames(x: np.ndarray, frame: int = FRAME, hop: int = HOP) -> np.ndarray:
    if len(x) < frame:
        x = np.pad(x, (0, frame - len(x)))
    n = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n)[:, None]
    return x[idx]


def _mel_filterbank(n_mels: int = 26, n_fft: int = 512, sr: int = SR) -> np.ndarray:
    def hz2mel(f):
        return 2595 * np.log10(1 + f / 700)

    def mel2hz(m):
        return 700 * (10 ** (m / 2595) - 1)

    mels = np.linspace(hz2mel(50), hz2mel(sr / 2), n_mels + 2)
    bins = np.floor((n_fft + 1) * mel2hz(mels) / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(n_mels):
        left, centre, right = bins[i], bins[i + 1], bins[i + 2]
        centre = max(centre, left + 1)
        right = max(right, centre + 1)
        fb[i, left:centre] = np.linspace(0, 1, centre - left)
        fb[i, centre:right] = np.linspace(1, 0, right - centre)
    return fb


def _mfcc(x: np.ndarray, n_ceps: int = 13) -> np.ndarray:
    frames = _frames(x) * np.hamming(FRAME)
    spec = np.abs(np.fft.rfft(frames, n=512)) ** 2
    mel = np.log(spec @ _mel_filterbank().T + 1e-10)
    return dct(mel, type=2, axis=1, norm="ortho")[:, :n_ceps]


def _f0_long(x: np.ndarray) -> np.ndarray:
    """Autocorrelation F0 on 60 ms frames, with a voicing gate."""
    frames = _frames(x, LFRAME, LHOP)
    min_lag, max_lag = int(SR / 350), int(SR / 60)
    out: list[float] = []
    for fr in frames:
        fr = (fr - fr.mean()) * np.hamming(LFRAME)
        ac = np.correlate(fr, fr, mode="full")[LFRAME - 1:]
        if ac[0] <= 1e-9:
            continue
        ac = ac / ac[0]
        seg = ac[min_lag:max_lag]
        if len(seg) < 3:
            continue
        k = int(np.argmax(seg))
        if seg[k] < 0.25:                      # unvoiced
            continue
        lag = k + min_lag
        if 0 < k < len(seg) - 1:               # parabolic refinement
            a, b, c = seg[k - 1], seg[k], seg[k + 1]
            den = a - 2 * b + c
            if abs(den) > 1e-9:
                lag = lag + 0.5 * (a - c) / den
        out.append(SR / lag)
    return np.asarray(out)


# --------------------------------------------------------------------------
def extract_features(path: str | Path) -> dict[str, float]:
    sr, y = wavfile.read(str(path))
    if y.ndim > 1:
        y = y.mean(axis=1)
    y = y.astype(np.float64) / 32768.0
    if sr != SR:
        idx = np.linspace(0, len(y) - 1, int(len(y) * SR / sr))
        y = np.interp(idx, np.arange(len(y)), y)

    # ---- pitch-based ------------------------------------------------------
    track = _f0_long(y)
    if len(track) >= 6:
        st = 12 * np.log2(track / np.median(track))
        f0_iqr = float(np.percentile(st, 75) - np.percentile(st, 25))
        third = max(1, len(track) // 3)
        a = float(np.median(track[:third]))
        b = float(np.median(track[-third:]))
        f0_step = float(abs(12 * np.log2((b + 1e-9) / (a + 1e-9))))
    else:
        f0_iqr, f0_step = 3.0, 1.5

    # ---- spectral ---------------------------------------------------------
    spec = np.abs(np.fft.rfft(y * np.hamming(len(y))))
    freqs = np.fft.rfftfreq(len(y), 1 / SR)
    total = float((spec ** 2).sum()) + 1e-12
    hf_ratio = float((spec[freqs > 4000] ** 2).sum() / total)

    frames = _frames(y) * np.hamming(FRAME)
    fspec = np.abs(np.fft.rfft(frames, n=512)) + 1e-10
    flat = np.exp(np.mean(np.log(fspec), axis=1)) / (np.mean(fspec, axis=1) + 1e-12)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    silence = float(np.mean(rms < 0.01 * (rms.max() + 1e-9)))
    loud = rms[rms > 0.02 * rms.max()]
    energy_range = (
        float(20 * np.log10((np.percentile(loud, 95) + 1e-9) /
                            (np.percentile(loud, 5) + 1e-9)))
        if len(loud) > 4 else 20.0
    )

    # ---- harmonicity ------------------------------------------------------
    peaks = []
    for fr in _frames(y, LFRAME, LHOP):
        fr = (fr - fr.mean()) * np.hamming(LFRAME)
        ac = np.correlate(fr, fr, mode="full")[LFRAME - 1:]
        if ac[0] > 1e-9:
            ac /= ac[0]
            peaks.append(float(ac[int(SR / 350):int(SR / 60)].max()))
    hnr = float(np.median(peaks)) if peaks else 0.2

    mfcc = _mfcc(y)
    zcr = float(np.mean(np.abs(np.diff(np.sign(y))) > 0))

    return {
        "f0_iqr_st": f0_iqr,
        "f0_half_step": f0_step,
        "hnr": hnr,
        "hf_ratio": hf_ratio,
        "spec_flatness": float(np.median(flat)),
        "silence_ratio": silence,
        "mfcc_delta_std": float(np.std(np.diff(mfcc, axis=0))),
        "energy_range_db": energy_range,
        "zcr": zcr,
    }


def analyse_audio(path: str | Path, model: LinearModel | None = None):
    """Return (P(tampered), evidence, features)."""
    t0 = time.perf_counter()
    model = model or LinearModel.load(MODEL_PATH) or _HEURISTIC
    feats = extract_features(path)
    p = model.predict(feats)

    contrib = model.contributions(feats)
    total = sum(abs(v) for v in contrib.values()) + 1e-9
    evidence: list[Evidence] = []
    if p < 0.35:
        best = min(contrib.items(), key=lambda kv: kv[1])
        evidence.append(
            Evidence(
                code="audio_no_signal",
                label=(f"all measurements inside the authentic range "
                       f"(strongest counter-signal: {FEATURE_DOC.get(best[0], best[0])} "
                       f"= {feats[best[0]]:.4f})"),
                weight=0.0, strength=1.0,
                locator=f"frame-level, {SR} Hz",
                detail={"closest_feature": best[0],
                        "value": round(feats[best[0]], 5)},
            )
        )
        feats["_latency_ms"] = (time.perf_counter() - t0) * 1000
        return p, evidence, feats
    for name, value in sorted(contrib.items(), key=lambda kv: -kv[1])[:3]:
        if value <= 0:
            continue
        evidence.append(
            Evidence(
                code=f"audio_{name}",
                label=f"{FEATURE_DOC.get(name, name)}: {feats[name]:.4f}",
                weight=abs(value) / total,
                strength=1.0,
                locator=f"frame-level, {SR} Hz",
                detail={"feature": name, "value": round(feats[name], 5),
                        "logit_share": round(value, 4)},
            )
        )
    if feats["f0_half_step"] > 5.0:
        evidence.append(
            Evidence(
                code="audio_splice_boundary",
                label=(f"pitch jumps {feats['f0_half_step']:.1f} semitones between "
                       "the first and last third of the answer"),
                weight=0.0, strength=1.0,
                locator="60 ms F0 track",
                detail={"f0_half_step": round(feats["f0_half_step"], 3)},
            )
        )
    feats["_latency_ms"] = (time.perf_counter() - t0) * 1000
    return p, evidence, feats
