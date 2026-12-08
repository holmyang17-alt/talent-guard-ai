"""The three specialist workers.

Each worker is a thin adapter that turns a file into an ``AgentVerdict``.  They
never raise: a failure is captured in ``AgentVerdict.error`` so the supervisor
can degrade gracefully (course pattern 19, exception handling and recovery).
"""

from __future__ import annotations

import time
from pathlib import Path

from .. import audio_forensics, config, pdf_forensics, video_forensics
from ..llm import LLMClient
from ..schemas import AgentVerdict, Evidence


class ResumeAgent:
    """GUARD: text-layer forensics for resume prompt injection."""

    name = "resume"

    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()

    def run(self, path: str | Path, sensitive: bool = False) -> AgentVerdict:
        t0 = time.perf_counter()
        try:
            judge = self.llm.judge_injection
            p, evidence, feats, _ = pdf_forensics.analyse_pdf(str(path), judge=judge)
            if sensitive:
                # Reflection pass: keep every structural signal even when the
                # semantic judge is unsure, so a marginal case can cross 0.5.
                p = min(1.0, p * 1.12 + 0.03)
            return AgentVerdict(
                agent=self.name,
                probability=float(p),
                evidence=evidence,
                features={k: float(v) for k, v in feats.items()},
                latency_ms=(time.perf_counter() - t0) * 1000,
                notes=f"judge={self.llm.source}",
            )
        except Exception as exc:  # noqa: BLE001
            return AgentVerdict(
                agent=self.name, probability=0.0,
                latency_ms=(time.perf_counter() - t0) * 1000,
                error=f"{type(exc).__name__}: {exc}"[:200],
            )


class VideoAgent:
    """rPPG + noise-residual + double-JPEG + temporal forensics."""

    name = "video"

    def run(self, path: str | Path, sensitive: bool = False) -> AgentVerdict:
        t0 = time.perf_counter()
        try:
            p, evidence, feats, meta = video_forensics.analyse_video(path)
            if sensitive:
                p = min(1.0, p * 1.10 + 0.02)
            return AgentVerdict(
                agent=self.name,
                probability=float(p),
                evidence=evidence,
                features={k: float(v) for k, v in feats.items() if not k.startswith("_")},
                latency_ms=(time.perf_counter() - t0) * 1000,
                notes=f"roi={meta['roi_method']}",
            )
        except Exception as exc:  # noqa: BLE001
            return AgentVerdict(
                agent=self.name, probability=0.0,
                latency_ms=(time.perf_counter() - t0) * 1000,
                error=f"{type(exc).__name__}: {exc}"[:200],
            )


class AudioAgent:
    """F0 continuity + vocoder fingerprints + gating artefacts."""

    name = "audio"

    def run(self, path: str | Path, sensitive: bool = False) -> AgentVerdict:
        t0 = time.perf_counter()
        try:
            p, evidence, feats = audio_forensics.analyse_audio(path)
            if sensitive:
                p = min(1.0, p * 1.10 + 0.02)
            return AgentVerdict(
                agent=self.name,
                probability=float(p),
                evidence=evidence,
                features={k: float(v) for k, v in feats.items() if not k.startswith("_")},
                latency_ms=(time.perf_counter() - t0) * 1000,
                notes="60ms F0 track",
            )
        except Exception as exc:  # noqa: BLE001
            return AgentVerdict(
                agent=self.name, probability=0.0,
                latency_ms=(time.perf_counter() - t0) * 1000,
                error=f"{type(exc).__name__}: {exc}"[:200],
            )


class CrossModalAgent:
    """Corroboration check across modalities.

    Two independent sensors agreeing is much stronger evidence than either one
    alone, and this is the only place where the *combination* is scored rather
    than the parts.  It returns an adjustment, not a probability.
    """

    name = "cross_modal"

    def run(self, verdicts: dict[str, AgentVerdict]) -> tuple[float, list[Evidence]]:
        usable = [v for v in verdicts.values() if v.error is None]
        high = [v for v in usable if v.probability >= 0.6]
        low = [v for v in usable if v.probability <= 0.2]
        evidence: list[Evidence] = []
        bonus = 0.0
        if len(high) >= 2:
            bonus = config.WEIGHTS.cross_modal * min(v.probability for v in high)
            evidence.append(
                Evidence(
                    code="cross_modal_corroboration",
                    label=(f"{len(high)} independent modalities agree "
                           f"({', '.join(v.agent for v in high)})"),
                    weight=config.WEIGHTS.cross_modal,
                    strength=min(v.probability for v in high),
                    locator="fusion",
                    detail={v.agent: round(v.probability, 3) for v in high},
                )
            )
        elif high and low:
            evidence.append(
                Evidence(
                    code="cross_modal_conflict",
                    label=(f"modalities disagree: {high[0].agent} "
                           f"{high[0].probability:.2f} vs {low[0].agent} "
                           f"{low[0].probability:.2f}"),
                    weight=0.0, strength=1.0,
                    locator="fusion",
                    detail={"high": high[0].agent, "low": low[0].agent},
                )
            )
        return bonus, evidence
