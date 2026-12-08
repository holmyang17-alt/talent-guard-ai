"""Shared data structures.

A *CaseFile* is what the supervisor routes on; each worker appends an
*AgentVerdict* whose `evidence` list is the audit trail shown to the recruiter.
Every numeric field is JSON-serialisable so a case can be replayed offline.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Decision = Literal["CLEAR", "REVIEW", "BLOCK"]


@dataclass
class Evidence:
    """One auditable observation produced by a specialist.

    Attributes
    ----------
    code        Stable machine key, e.g. ``invisible_glyphs``.
    label       Human readable one-liner, e.g. "white 1.0pt run at (412, 96)".
    weight      Prior contribution to the noisy-OR (0..1).
    strength    How strongly the observation fires (0..1).
    locator     Where it was found: page/char range, timecode or frame index.
    detail      Raw measurement used to justify the number.
    """

    code: str
    label: str
    weight: float
    strength: float
    locator: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def contribution(self) -> float:
        return self.weight * self.strength

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["contribution"] = round(self.contribution, 4)
        return d


@dataclass
class AgentVerdict:
    """Output of one specialist worker."""

    agent: str
    probability: float                 # P(tampered) in [0, 1]
    evidence: list[Evidence] = field(default_factory=list)
    features: dict[str, float] = field(default_factory=dict)
    latency_ms: float = 0.0
    error: str | None = None
    notes: str = ""

    @property
    def flagged(self) -> bool:
        return self.probability >= 0.5

    def top(self, k: int = 3) -> list[Evidence]:
        return sorted(self.evidence, key=lambda e: -e.contribution)[:k]

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "probability": round(self.probability, 4),
            "latency_ms": round(self.latency_ms, 1),
            "error": self.error,
            "notes": self.notes,
            "features": {k: round(v, 4) for k, v in self.features.items()},
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class Artifact:
    """A submitted file, already hashed so raw media never has to be stored."""

    kind: Literal["resume", "video", "audio"]
    path: str
    sha256: str = ""

    def __post_init__(self) -> None:
        if not self.sha256:
            h = hashlib.sha256()
            with open(self.path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            self.sha256 = h.hexdigest()

    @property
    def short_hash(self) -> str:
        return self.sha256[:12]


@dataclass
class CaseFile:
    """One candidate application under review."""

    case_id: str
    candidate_ref: str                     # pseudonymous reference, never the name
    artifacts: dict[str, Artifact] = field(default_factory=dict)
    requested: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)

    def has(self, kind: str) -> bool:
        return kind in self.artifacts


@dataclass
class CaseResult:
    """Everything the graph produced for one case."""

    case_id: str
    probability: float
    decision: Decision
    verdicts: dict[str, AgentVerdict]
    plan: list[str]
    reflections: int = 0
    guardrails: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    narrative: str = ""
    ground_truth: int | None = None
    family: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "probability": round(self.probability, 4),
            "decision": self.decision,
            "plan": self.plan,
            "reflections": self.reflections,
            "guardrails": self.guardrails,
            "latency_ms": round(self.latency_ms, 1),
            "cost_usd": round(self.cost_usd, 6),
            "narrative": self.narrative,
            "ground_truth": self.ground_truth,
            "family": self.family,
            "verdicts": {k: v.to_dict() for k, v in self.verdicts.items()},
        }
