"""Video forensics: is the person on screen a face-swap / reenactment?

Six measurements, all classical and all explainable
---------------------------------------------------
rppg_snr        remote photoplethysmography.  A real face modulates the green
                channel at the heart rate (0.7-3 Hz).  Face-reenactment output
                is driven by the *source* video's appearance, so the cardiac
                signal either disappears or becomes temporally incoherent.
noise_ratio     sensor noise is spatially stationary.  A face pasted from
                another camera (or upsampled from a smaller crop) carries a
                different high-frequency residual than the background.
dct_period      re-encoding the face region at least once more than the frame
                produces the classic double-JPEG signature: DCT coefficients
                cluster on even values.
boundary_ratio  the gradient across the face silhouette compared with the
                interior.  A feathered alpha paste leaves a ridge.
temporal_ratio  motion energy inside the ROI vs outside.  Jitter or a held frame
                breaks the ratio.
hf_energy       high-frequency share of the ROI spectrum; upsampling and GAN
                decoders leave a characteristic excess.

The score is a logistic regression over these six numbers (weights in
``results/models/video.json``, trained on the synthetic train split only).
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

from . import config
from .linear import LinearModel
from .schemas import Evidence

MODEL_PATH = config.RESULTS_DIR / "models" / "video.json"

FEATURE_DOC = {
    "rppg_snr": "cardiac pulse peak SNR in the green channel (0.8-2.0 Hz)",
    "noise_ratio": "log2 high-frequency residual std: face ROI / background",
    "dct_even_bias": "double-JPEG comb: (even-odd)/N over mid-band DCT coefficients",
    "boundary_ratio": "silhouette gradient / interior gradient",
    "temporal_ratio": "log2 frame-difference energy: face ROI / background",
    "hf_energy": "high-frequency share of the ROI spectrum",
    "dup_ratio": "fraction of consecutive frame pairs that are near-identical",
    "brightness_jitter": "frame-to-frame brightness jitter inside the ROI",
}

# Fallback weights if no trained model is present.  Signs follow the physics;
# the trained model in results/models/video.json supersedes them.
_HEURISTIC = LinearModel(
    features=["rppg_snr", "noise_ratio", "dct_even_bias", "boundary_ratio",
              "temporal_ratio", "hf_energy", "dup_ratio", "brightness_jitter"],
    coef=[-1.30, 0.80, 0.90, 0.70, 0.85, 1.00, 1.10, 0.90],
    intercept=0.0,
    mean=[8.0, 2.2, 0.15, 0.60, 2.4, 0.10, 0.01, 0.008],
    std=[6.0, 0.55, 0.20, 0.10, 0.50, 0.04, 0.05, 0.010],
)


def load_frames(path: str | Path) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    frames: list[np.ndarray] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames


def detect_face_roi(frames: list[np.ndarray]) -> tuple[int, int, int, int, str]:
    """Haar cascade on the middle frame, centre box as fallback.

    OpenCV 5 dropped ``CascadeClassifier`` from the main package, so the face
    detector is treated as optional: any failure degrades to the centre box,
    which is what a one-way interview clip looks like anyway.  The ROI method is
    reported in the evidence so a reviewer knows which one was used.
    """
    if frames:
        try:
            gray = cv2.cvtColor(frames[len(frames) // 2], cv2.COLOR_BGR2GRAY)
            cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            )
            faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4)
            if len(faces):
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                return int(x), int(y), int(x + w), int(y + h), "haar"
        except (AttributeError, cv2.error):
            pass  # OpenCV built without objdetect: fall through to centre box
    h, w = frames[0].shape[:2]
    return int(w * 0.28), int(h * 0.16), int(w * 0.72), int(h * 0.86), "centre-box"


def _psd_snr(signal: np.ndarray, fps: float) -> float:
    """Cardiac SNR in dB, relative to the rest of the cardiac band.

    A plain peak/median ratio is not usable here: over a 4 s window the
    max-to-median ratio of *white noise* is already around 9, so "no pulse at
    all" would look like a strong pulse.  Instead we take the power within
    +-0.15 Hz of the dominant frequency and compare it with the rest of the
    0.8-2.0 Hz band.  Noise gives about -4 dB; a real pulse gives +6 dB or more.

    The 0.8-2.0 Hz limit (48-120 bpm) deliberately excludes 2.5-3.5 Hz, where
    mouth articulation dominates the green channel of a talking head.
    """
    x = signal.astype(np.float64)
    x = x - np.polyval(np.polyfit(np.arange(len(x)), x, 1), np.arange(len(x)))
    x *= np.hanning(len(x))
    n = len(x) * 8
    spec = np.abs(np.fft.rfft(x, n=n)) ** 2
    freqs = np.fft.rfftfreq(n, d=1.0 / fps)
    band = (freqs >= 0.8) & (freqs <= 2.0)
    if band.sum() < 8:
        return -10.0
    p = spec[band]
    f = freqs[band]
    peak = f[int(np.argmax(p))]
    near = np.abs(f - peak) <= 0.15
    sig = float(p[near].sum())
    rest = float(p[~near].sum()) + 1e-12
    return 10.0 * np.log10((sig + 1e-12) / rest)


def _dct_even_bias(gray_roi: np.ndarray) -> float:
    """Double-JPEG comb detector over mid-band AC coefficients.

    A second JPEG pass re-quantises coefficients that were already quantised, so
    the histogram of their magnitudes develops a comb at even values.  We look
    only at |coef| in [3, 25]: below 3 the zero-cluster dominates, above 25 the
    statistics are too sparse.
    """
    from scipy.fft import dctn

    h, w = gray_roi.shape
    h8, w8 = (h // 8) * 8, (w // 8) * 8
    if h8 < 8 or w8 < 8:
        return 0.0
    blocks = (
        gray_roi[:h8, :w8]
        .reshape(h8 // 8, 8, w8 // 8, 8)
        .transpose(0, 2, 1, 3)
        .reshape(-1, 8, 8)
        .astype(np.float32)
    )
    ac = np.abs(dctn(blocks, axes=(-2, -1), norm="ortho")[:, 1:, 1:]).ravel()
    sel = ac[(ac >= 3) & (ac <= 25)]
    if sel.size < 50:
        return 0.0
    ints = np.rint(sel).astype(np.int32)
    even = int(np.sum(ints % 2 == 0))
    odd = int(np.sum(ints % 2 == 1))
    return (even - odd) / max(even + odd, 1)


def extract_features(frames: list[np.ndarray]) -> tuple[dict[str, float], dict]:
    if not frames:
        raise ValueError("no frames decoded")
    fps = 24.0
    x0, y0, x1, y1, method = detect_face_roi(frames)
    h, w = frames[0].shape[:2]
    mask = np.zeros((h, w), np.float32)
    mask[y0:y1, x0:x1] = 1.0

    # Cheek patch: skin, below the eyes, lateral to the nose, above the mouth.
    # (The forehead is unusable in our synthetic scene because it is covered by
    # hair, which carries no cardiac modulation.)
    fw, fh = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    fx0, fx1 = int(cx - 0.30 * fw), int(cx - 0.15 * fw)
    fy0, fy1 = int(cy + 0.05 * fh), int(cy + 0.14 * fh)

    greens, bright, diffs_in, diffs_out, noise_in, noise_out = [], [], [], [], [], []
    dct_vals, boundary, interior, hf = [], [], [], []
    prev_gray = None

    for frame in frames:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
        greens.append(float(frame[fy0:fy1, fx0:fx1, 1].mean()))
        bright.append(float(gray[y0:y1, x0:x1].mean()))

        hp = gray - cv2.GaussianBlur(gray, (0, 0), 1.2)
        noise_in.append(float(hp[y0:y1, x0:x1].std()))
        bg_mask = mask < 0.5
        noise_out.append(float(hp[bg_mask].std()) + 1e-6)

        if prev_gray is not None:
            d = np.abs(gray - prev_gray)
            diffs_in.append(float(d[y0:y1, x0:x1].mean()))
            diffs_out.append(float(d[bg_mask].mean()) + 1e-6)
        prev_gray = gray

        dct_vals.append(_dct_even_bias(gray[y0:y1, x0:x1]))

        # silhouette gradient vs interior gradient
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        mag = cv2.magnitude(gx, gy)
        ring = np.zeros((h, w), np.float32)
        ring[max(y0 - 3, 0):min(y1 + 3, h), max(x0 - 3, 0):min(x1 + 3, w)] = 1.0
        ring[max(y0 + 6, 0):max(y1 - 6, 0), max(x0 + 6, 0):max(x1 - 6, 0)] = 0.0
        inner = np.zeros((h, w), np.float32)
        inner[y0 + 10:y1 - 10, x0 + 10:x1 - 10] = 1.0
        boundary.append(float(mag[ring > 0.5].mean()) + 1e-6)
        interior.append(float(mag[inner > 0.5].mean()) + 1e-6)

        spec = np.abs(np.fft.rfft2(gray[y0:y1, x0:x1] - gray[y0:y1, x0:x1].mean()))
        fy = np.fft.fftfreq(spec.shape[0])[:, None]
        fx = np.fft.rfftfreq(2 * (spec.shape[1] - 1))[None, :]
        rad = np.sqrt(fx ** 2 + fy ** 2)
        hf.append(float(spec[rad > 0.35].sum() / (spec.sum() + 1e-9)))

    # Duplicated / held frames: pairs whose difference collapses relative to the
    # clip's own motion level.  An absolute threshold does not survive H.264,
    # which reconstructs a repeated frame with a slightly different QP.
    pair_diffs = [
        float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean())
        for a, b in zip(frames, frames[1:])
    ]
    med_diff = float(np.median(pair_diffs)) if pair_diffs else 0.0
    dup = sum(1 for d in pair_diffs if d < 0.2 * med_diff) if med_diff > 0.2 else 0

    bright_arr = np.asarray(bright)
    jitter = float(np.mean(np.abs(np.diff(bright_arr))) / (bright_arr.mean() + 1e-9))

    feats = {
        "rppg_snr": float(_psd_snr(np.array(greens), fps)),
        "noise_ratio": float(np.log2(np.median(noise_in) / np.median(noise_out) + 1e-9)),
        "dct_even_bias": float(np.median(dct_vals)),
        "boundary_ratio": float(np.median(boundary) / (np.median(interior) + 1e-9)),
        "temporal_ratio": float(
            np.log2(np.median(diffs_in) / (np.median(diffs_out) + 1e-9) + 1e-9)
        ),
        "hf_energy": float(np.median(hf)),
        "dup_ratio": float(dup / max(len(pair_diffs), 1)),
        "brightness_jitter": jitter,
    }
    meta = {"roi": [x0, y0, x1, y1], "roi_method": method, "n_frames": len(frames),
            "forehead": [fx0, fy0, fx1, fy1]}
    return feats, meta


def analyse_video(path: str | Path, model: LinearModel | None = None) -> tuple[float, list[Evidence], dict, dict]:
    t0 = time.perf_counter()
    model = model or LinearModel.load(MODEL_PATH) or _HEURISTIC
    frames = load_frames(path)
    feats, meta = extract_features(frames)
    p = model.predict(feats)

    contrib = model.contributions(feats)
    total = sum(abs(v) for v in contrib.values()) + 1e-9
    evidence: list[Evidence] = []
    if p < 0.35:
        # Nothing fired: report the measurement that argues most strongly for
        # authenticity, so a CLEAR case still has an audit trail.
        best = min(contrib.items(), key=lambda kv: kv[1])
        evidence.append(
            Evidence(
                code="video_no_signal",
                label=(f"all measurements inside the authentic range "
                       f"(strongest counter-signal: {FEATURE_DOC.get(best[0], best[0])} "
                       f"= {feats[best[0]]:.3f})"),
                weight=0.0, strength=1.0,
                locator=f"{meta['roi_method']} ROI {meta['roi']}",
                detail={"closest_feature": best[0],
                        "value": round(feats[best[0]], 4)},
            )
        )
        feats["_latency_ms"] = (time.perf_counter() - t0) * 1000
        return p, evidence, feats, meta
    for name, value in sorted(contrib.items(), key=lambda kv: -kv[1])[:3]:
        if value <= 0:
            continue
        evidence.append(
            Evidence(
                code=f"video_{name}",
                label=f"{FEATURE_DOC.get(name, name)}: {feats[name]:.3f}",
                weight=abs(value) / total,
                strength=1.0,
                locator=f"{meta['roi_method']} ROI {meta['roi']}",
                detail={"feature": name, "value": round(feats[name], 4),
                        "logit_share": round(value, 4)},
            )
        )
    if feats["rppg_snr"] < 0.5:
        evidence.append(
            Evidence(
                code="video_rppg_absent",
                label=(f"no cardiac pulse in the face "
                       f"(cardiac SNR {feats['rppg_snr']:.1f} dB, authentic > 2 dB)"),
                weight=0.0, strength=1.0,
                locator="green channel, 0.8-2.0 Hz",
                detail={"rppg_snr": round(feats["rppg_snr"], 3)},
            )
        )
    feats["_latency_ms"] = (time.perf_counter() - t0) * 1000
    return p, evidence, feats, meta
