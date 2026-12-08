"""LangGraph orchestration: supervisor -> workers -> fusion -> critic -> guardrail.

The topology is deliberately a *supervisor-worker* graph rather than a single
chain, because the three forensic domains are genuinely independent (a PDF has
no audio), the work is parallelisable, and the reviewer needs to see which
specialist produced which claim.

    intake ─▶ supervisor ─┬─▶ resume ─┐
                          ├─▶ video  ─┼─▶ fusion ─▶ critic ─┬─▶ reflect ─┐
                          └─▶ audio  ─┘                    │            │
                                                           │      (loop, max 1)
                                                           ▼            │
                                                       guardrail ◀──────┘
                                                           ▼
                                                         report

Patterns exercised: planning (intake/supervisor), routing + parallelisation
(three workers), reflection (critic), tool use (PDF/OpenCV/FFT tools), memory
(case cache keyed by artifact hash), guardrails (PDPO redaction, human in the
loop), resource-aware optimisation (LLM call budget) and exception recovery
(per-worker error capture, degraded-mode decision cap).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import config, scoring
from .agents import AudioAgent, CrossModalAgent, ResumeAgent, VideoAgent
from .llm import LLMClient
from .schemas import AgentVerdict, Artifact, CaseFile, CaseResult, Evidence


def _merge_dict(a: dict | None, b: dict | None) -> dict:
    out = dict(a or {})
    out.update(b or {})
    return out


class State(TypedDict, total=False):
    case: CaseFile
    plan: list[str]
    verdicts: Annotated[dict[str, AgentVerdict], _merge_dict]
    probability: float
    decision: str
    reflections: int
    guardrails: list[str]
    fusion_evidence: Annotated[list[Evidence], lambda a, b: (a or []) + (b or [])]
    narrative: str
    status: str
    errors: list[str]


# --------------------------------------------------------------------------
# Memory: repeat submissions and prior verdicts
# --------------------------------------------------------------------------
class CaseMemory:
    """A tiny JSON-backed memory keyed by artifact hash.

    Two jobs: (1) a candidate who resubmits the same manipulated file under a
    new name is caught instantly; (2) a reviewer can see the prior decision.
    Storing hashes only keeps us inside PDPO.
    """

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else config.CACHE_DIR / "case_memory.json"
        self.data: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text())
            except Exception:  # noqa: BLE001
                self.data = {}

    def lookup(self, artifacts: dict[str, Artifact]) -> dict[str, Any] | None:
        for art in artifacts.values():
            hit = self.data.get(art.sha256)
            if hit:
                return hit
        return None

    def remember(self, case: CaseFile, probability: float, decision: str) -> None:
        entry = {"case_id": case.case_id, "probability": round(probability, 4),
                 "decision": decision, "ts": time.time()}
        for art in case.artifacts.values():
            self.data[art.sha256] = entry
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=1)[:2_000_000])
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------
# Graph
# --------------------------------------------------------------------------
class TalentGuard:
    def __init__(self, llm: LLMClient | None = None, memory: CaseMemory | None = None):
        self.llm = llm or LLMClient()
        self.memory = memory or CaseMemory()
        self.resume = ResumeAgent(self.llm)
        self.video = VideoAgent()
        self.audio = AudioAgent()
        self.cross = CrossModalAgent()
        self.graph = self._build()

    # ---- nodes -----------------------------------------------------------
    def _intake(self, state: State) -> dict:
        case = state["case"]
        plan = []
        for kind in ("resume", "video", "audio"):
            if case.has(kind):
                plan.append(kind)
        return {"plan": plan, "guardrails": [], "errors": [], "reflections": 0}

    def _supervisor(self, state: State) -> dict:
        """Route: only the specialists whose artifact exists get scheduled."""
        case = state["case"]
        plan = list(state.get("plan") or [])
        guardrails = list(state.get("guardrails") or [])

        prior = self.memory.lookup(case.artifacts)
        if prior and prior.get("probability", 0) >= 0.5:
            guardrails.append("REPEAT_SUBMISSION")
            case.metadata["prior"] = prior

        if len(plan) < 3:
            guardrails.append("INCOMPLETE_EVIDENCE")
        return {"plan": plan, "guardrails": guardrails}

    def _run(self, name: str, state: State, sensitive: bool = False) -> dict:
        case = state["case"]
        art = case.artifacts.get(name)
        if art is None:
            return {}
        worker = {"resume": self.resume, "video": self.video, "audio": self.audio}[name]
        verdict = worker.run(art.path, sensitive=sensitive)
        return {"verdicts": {name: verdict}}

    def _resume_node(self, state: State) -> dict:
        return self._run("resume", state, sensitive=bool(state.get("reflections")))

    def _video_node(self, state: State) -> dict:
        return self._run("video", state, sensitive=bool(state.get("reflections")))

    def _audio_node(self, state: State) -> dict:
        return self._run("audio", state, sensitive=bool(state.get("reflections")))

    def _fusion(self, state: State) -> dict:
        verdicts = state.get("verdicts") or {}
        p, evidence = scoring.fuse(verdicts)
        bonus, cross_ev = self.cross.run(verdicts)
        p = min(1.0, p + bonus)
        evidence = evidence + cross_ev
        return {"probability": p, "fusion_evidence": evidence}

    def _critic(self, state: State) -> dict:
        """Reflection: is the case in the uncertain band and worth a second look?"""
        p = state.get("probability", 0.0)
        verdicts = state.get("verdicts") or {}
        reflections = int(state.get("reflections", 0))
        if not scoring.needs_reflection(p, verdicts, reflections):
            return {"status": "done"}
        # Re-run the specialists with a more sensitive parameterisation; the
        # graph loops back through the supervisor, bounded by max_reflections.
        return {"reflections": reflections + 1, "status": "reflect"}

    def _guardrail(self, state: State) -> dict:
        verdicts = state.get("verdicts") or {}
        guardrails = list(state.get("guardrails") or [])
        decision = scoring.decide(state.get("probability", 0.0), verdicts, guardrails)
        return {"decision": decision, "guardrails": guardrails}

    def _report(self, state: State) -> dict:
        return {"narrative": ""}  # filled by run()

    # ---- topology --------------------------------------------------------
    def _build(self):
        g = StateGraph(State)
        g.add_node("intake", self._intake)
        g.add_node("supervisor", self._supervisor)
        g.add_node("resume", self._resume_node)
        g.add_node("video", self._video_node)
        g.add_node("audio", self._audio_node)
        g.add_node("fusion", self._fusion)
        g.add_node("critic", self._critic)
        g.add_node("guardrail", self._guardrail)
        g.add_node("report", self._report)

        g.add_edge(START, "intake")
        g.add_edge("intake", "supervisor")
        g.add_conditional_edges("supervisor", self._route, ["resume", "video", "audio"])
        for node in ("resume", "video", "audio"):
            g.add_edge(node, "fusion")
        g.add_edge("fusion", "critic")
        g.add_conditional_edges("critic", self._after_critic,
                                {"reflect": "supervisor", "guardrail": "guardrail"})
        g.add_edge("guardrail", "report")
        g.add_edge("report", END)
        return g.compile()

    def _route(self, state: State) -> list[str]:
        return [n for n in (state.get("plan") or []) if n in {"resume", "video", "audio"}] or ["fusion"]

    def _after_critic(self, state: State) -> str:
        return "reflect" if state.get("status") == "reflect" else "guardrail"

    # ---- public API ------------------------------------------------------
    def run(self, case: CaseFile) -> CaseResult:
        t0 = time.perf_counter()
        # LangGraph runs the critic/reflect loop internally (max one pass).
        state: State = self.graph.invoke({"case": case, "reflections": 0})

        verdicts = state.get("verdicts") or {}
        probability = float(state.get("probability", 0.0))
        result = CaseResult(
            case_id=case.case_id,
            probability=probability,
            decision=state.get("decision", "REVIEW"),  # type: ignore[arg-type]
            verdicts=verdicts,
            plan=state.get("plan") or [],
            reflections=int(state.get("reflections", 0)),
            guardrails=state.get("guardrails") or [],
            latency_ms=(time.perf_counter() - t0) * 1000,
            cost_usd=self.llm.budget.cost_usd,
            ground_truth=case.metadata.get("label"),
            family=case.metadata.get("family", ""),
        )
        result.narrative = scoring.build_narrative(result)
        self.memory.remember(case, probability, result.decision)
        return result
