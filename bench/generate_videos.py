"""Generate the video side of the benchmark: synthetic interview clips.

Why synthetic clips
-------------------
We cannot record real candidates (PDPO), and we cannot ship a 300 MB face-swap
checkpoint into a course repo.  So we render a *controlled* interview scene and
inject the artefacts that a face-reenactment pipeline actually leaves behind:

    faceswap_recompress  face crop down/up-sampled and re-encoded at low quality
                         -> noise-residual mismatch + double-JPEG periodicity
    no_pulse             the rPPG modulation of the skin is removed
                         -> the face stops carrying a cardiac signal
    temporal_flicker     face region jitters +-1 px and flickers in brightness
                         -> temporal inconsistency inside the ROI
    blend_boundary       hard feathered paste with a gain shift
                         -> gradient discontinuity on the face boundary
    frame_dup            every 8th frame is held twice
                         -> stutter / irregular motion energy

The detectors in ``tga/video_forensics.py`` are the real thing; only the media
is synthetic.  This is the standard way to evaluate a forensic front-end before
it sees production data, and the poster states the limitation explicitly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

W = H = 224
FPS = 24
N_FRAMES = 96          # 4 seconds
PULSE_HZ = 1.25        # 75 bpm
FAMILIES = ["faceswap_recompress", "no_pulse", "temporal_flicker",
            "blend_boundary", "frame_dup"]


# --------------------------------------------------------------------------
# Scene rendering
# --------------------------------------------------------------------------
def _background(rng: np.random.Generator) -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    base = 70 + 45 * (yy / H) + 12 * np.sin(xx / 37.0) + 8 * np.cos(yy / 23.0)
    tex = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 9) * 6
    bg = np.clip(base + tex, 0, 255)
    return np.stack([bg * 0.92, bg * 0.96, bg], axis=-1)  # BGR, cool cast


def _soft_ellipse(cx: float, cy: float, ax: float, ay: float, feather: float) -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - cx) / ax) ** 2 + ((yy - cy) / ay) ** 2)
    return np.clip((1.0 - d) * (1.0 / max(feather, 1e-3)) + 0.5, 0, 1).astype(np.float32)


def _face_layer(t: float, rng: np.random.Generator, pulse: float, skin_tex: np.ndarray,
                sx: float, sy: float, blink: float, mouth: float) -> tuple[np.ndarray, np.ndarray]:
    """Render the head as (rgb, alpha)."""
    cx, cy = W / 2 + sx, H / 2 + 4 + sy
    alpha = _soft_ellipse(cx, cy, 62, 78, 0.06)
    face = np.zeros((H, W, 3), np.float32)
    skin = np.stack([138.0, 168.0, 205.0], axis=-1)  # BGR skin tone
    face[:] = skin
    face += skin_tex[..., None] * 12

    # hair band
    hair = _soft_ellipse(cx, cy - 52, 64, 34, 0.10)
    face = face * (1 - hair[..., None] * 0.85) + np.array([42, 38, 34], np.float32) * hair[..., None] * 0.85

    # eyes
    for ex in (-24, 24):
        eye = _soft_ellipse(cx + ex, cy - 18, 13, 7.5 * blink, 0.25)
        face = face * (1 - eye[..., None]) + np.array([232, 236, 240], np.float32) * eye[..., None]
        iris = _soft_ellipse(cx + ex, cy - 18, 5.5, 5.5 * blink, 0.35)
        face = face * (1 - iris[..., None]) + np.array([52, 46, 40], np.float32) * iris[..., None]

    # mouth
    mo = _soft_ellipse(cx, cy + 34, 20, 4 + 7 * mouth, 0.30)
    face = face * (1 - mo[..., None]) + np.array([70, 58, 78], np.float32) * mo[..., None]

    # nose shadow
    nose = _soft_ellipse(cx, cy + 8, 8, 14, 0.6)
    face *= (1 - 0.12 * nose[..., None])

    # cardiac modulation on the skin only (the rPPG signal a real face carries)
    face *= (1.0 + pulse * 0.020 * alpha[..., None])
    return face, alpha


def render_clip(rng: np.random.Generator, family: str | None) -> list[np.ndarray]:
    skin_tex = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 2.2)
    bg = _background(rng)
    frames: list[np.ndarray] = []
    held: np.ndarray | None = None

    for i in range(N_FRAMES):
        t = i / FPS
        sx = 3.0 * np.sin(2 * np.pi * 0.35 * t)
        sy = 1.6 * np.sin(2 * np.pi * 0.23 * t + 0.7)
        blink = 1.0
        phase = (t % 3.1)
        if 0.10 < phase < 0.22:                      # blink
            blink = 0.12
        mouth = 0.5 + 0.5 * np.sin(2 * np.pi * 2.7 * t) * (0.4 + 0.6 * np.sin(2 * np.pi * 0.21 * t) ** 2)

        pulse_on = family != "no_pulse"
        pulse = np.sin(2 * np.pi * PULSE_HZ * t) if pulse_on else 0.0

        face, alpha = _face_layer(t, rng, pulse, skin_tex, sx, sy, blink, mouth)
        frame = bg * (1 - alpha[..., None]) + face * alpha[..., None]

        if family == "faceswap_recompress":
            # crop, halve, restore, re-encode at low quality, independent noise
            x0, y0, x1, y1 = 60, 36, 164, 196
            crop = frame[y0:y1, x0:x1]
            small = cv2.resize(crop, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
            crop = cv2.resize(small, (x1 - x0, y1 - y0), interpolation=cv2.INTER_CUBIC)
            ok, enc = cv2.imencode(".jpg", np.clip(crop, 0, 255).astype(np.uint8),
                                   [int(cv2.IMWRITE_JPEG_QUALITY), 38])
            crop = cv2.imdecode(enc, cv2.IMREAD_COLOR).astype(np.float32)
            crop += rng.normal(0, 5.5, crop.shape).astype(np.float32)
            m = alpha[y0:y1, x0:x1, None]
            frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - m) + crop * m

        elif family == "temporal_flicker":
            dx = int(rng.integers(-1, 2))
            dy = int(rng.integers(-1, 2))
            M = np.float32([[1, 0, dx], [0, 1, dy]])
            shifted = cv2.warpAffine(frame, M, (W, H), borderMode=cv2.BORDER_REFLECT)
            m = alpha[..., None]
            frame = frame * (1 - m) + shifted * m
            frame[alpha > 0.3] *= 1.0 + float(rng.normal(0, 0.035))

        elif family == "blend_boundary":
            hard = (alpha > 0.5).astype(np.float32)
            hard = cv2.GaussianBlur(hard, (0, 0), 0.6)[..., None]
            shifted_face = np.clip(face * 1.06 + 6, 0, 255)
            frame = bg * (1 - hard) + shifted_face * hard

        frame += rng.normal(0, 2.6, frame.shape).astype(np.float32)

        if family == "frame_dup" and i % 8 == 7 and held is not None:
            frame = held.copy()
        held = frame.copy()

        frames.append(np.clip(frame, 0, 255).astype(np.uint8))
    return frames


def write_clip(path: Path, frames: list[np.ndarray], quality: int = 88) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(path), fourcc, FPS, (W, H))
    if not vw.isOpened():
        raise RuntimeError("cannot open VideoWriter")
    for f in frames:
        vw.write(f)
    vw.release()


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
        frames = render_clip(rng, family)
        name = f"vid_{idx:03d}.mp4"
        write_clip(out_dir / name, frames)
        truth[name] = {
            "label": 0 if family is None else 1,
            "family": family or "authentic",
            "split": "train" if idx % 2 == 0 else "test",
        }

    (out_dir / "ground_truth.json").write_text(json.dumps(truth, indent=2))
    return truth


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent / "data" / "videos"))
    ap.add_argument("--seed", type=int, default=20261208)
    args = ap.parse_args()
    t = build(Path(args.out), args.seed)
    pos = sum(v["label"] for v in t.values())
    print(f"wrote {len(t)} clips to {args.out}  ({pos} tampered / {len(t) - pos} authentic)")
