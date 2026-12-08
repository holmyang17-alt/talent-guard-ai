"""Fit the two signal models on the *train* split only.

The fusion layer (``tga/scoring.py``) is rule-based and needs no fitting; the
video and audio specialists are logistic regressions over their forensic
features.  We fit them here, store the coefficients as JSON, and report AUC on
the held-out test split so the poster numbers are honest.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from tga import audio_forensics as af
from tga import config
from tga import video_forensics as vf
from tga.linear import LinearModel

DATA = Path(__file__).parent / "data"
OUT = config.RESULTS_DIR / "models"


def fit(kind: str, extractor, folder: Path) -> LinearModel:
    truth = json.loads((folder / "ground_truth.json").read_text())
    rows = []
    for name, meta in sorted(truth.items()):
        feats = extractor(folder / name)
        rows.append((feats, meta["label"], meta["split"]))

    feature_names = list(rows[0][0].keys())
    X = np.array([[r[0][f] for f in feature_names] for r in rows])
    y = np.array([r[1] for r in rows])
    split = np.array([r[2] for r in rows])

    mu, sd = X[split == "train"].mean(0), X[split == "train"].std(0) + 1e-9
    Xz = (X - mu) / sd
    clf = LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")
    clf.fit(Xz[split == "train"], y[split == "train"])

    p_train = clf.predict_proba(Xz[split == "train"])[:, 1]
    p_test = clf.predict_proba(Xz[split == "test"])[:, 1]
    model = LinearModel(
        features=feature_names,
        coef=[float(c) for c in clf.coef_[0]],
        intercept=float(clf.intercept_[0]),
        mean=[float(v) for v in mu],
        std=[float(v) for v in sd],
        auc_train=float(roc_auc_score(y[split == "train"], p_train)),
        auc_test=float(roc_auc_score(y[split == "test"], p_test)),
    )
    OUT.mkdir(parents=True, exist_ok=True)
    model.save(OUT / f"{kind}.json")
    print(f"{kind:6s} n_train={int((split == 'train').sum()):2d} "
          f"n_test={int((split == 'test').sum()):2d}  "
          f"AUC train={model.auc_train:.3f} test={model.auc_test:.3f}")
    for name, w in sorted(zip(feature_names, model.coef), key=lambda kv: -abs(kv[1])):
        print(f"    {name:16s} {w:+.3f}")
    return model


if __name__ == "__main__":
    fit("video", lambda p: vf.extract_features(vf.load_frames(p))[0], DATA / "videos")
    fit("audio", lambda p: af.extract_features(p), DATA / "audio")
