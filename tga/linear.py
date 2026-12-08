"""A tiny transparent linear scorer.

The signal specialists are logistic regressions over hand-designed forensic
features.  We keep the weights in JSON (``results/models/*.json``) rather than a
pickled sklearn object so that:

*   the runtime dependency stays at numpy + opencv + scipy;
*   every decision can be explained as ``coef * z`` per feature, which is exactly
    the "explainable evidence chain" the project promises;
*   a reviewer can read the model on the poster.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class LinearModel:
    features: list[str]
    coef: list[float]
    intercept: float
    mean: list[float]
    std: list[float]
    auc_train: float = 0.0
    auc_test: float = 0.0

    @classmethod
    def load(cls, path: str | Path) -> "LinearModel | None":
        p = Path(path)
        if not p.exists():
            return None
        d = json.loads(p.read_text())
        return cls(**d)

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.__dict__, indent=2))

    def contributions(self, feats: dict[str, float]) -> dict[str, float]:
        """Per-feature share of the logit (positive pushes toward 'tampered')."""
        out: dict[str, float] = {}
        for name, w, mu, sd in zip(self.features, self.coef, self.mean, self.std):
            z = (float(feats.get(name, mu)) - mu) / (sd if sd > 1e-9 else 1.0)
            out[name] = float(w) * z
        return out

    def logit(self, feats: dict[str, float]) -> float:
        return float(self.intercept + sum(self.contributions(feats).values()))

    def predict(self, feats: dict[str, float]) -> float:
        z = self.logit(feats)
        return float(1.0 / (1.0 + np.exp(-np.clip(z, -30, 30))))
