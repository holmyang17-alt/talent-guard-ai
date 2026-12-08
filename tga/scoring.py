"""Evidence fusion and the three-way decision policy.

Why noisy-OR rather than a learned stack
----------------------------------------
The three specialists are *independent* sensors of the same latent fact ("this
application was manipulated"), and a recruiter has to be able to read the
result.  A weighted noisy-OR

    P = 1 - PROD_i (1 - w_i * p_i)

has three properties we need on the poster:

1.  monotone: more evidence never lowers the risk;
2.  saturating: one very strong signal cannot be diluted by two silent ones;
3.  decomposable: the contribution of each agent is exactly ``w_i * p_i``, which
    is what the evidence chain prints.

Cross-modal corroboration is added after the OR, because it is not an
independent sensor but a meta-observation about agreement.

Guardrails are applied *after* the probability and can only make the decision
more conservative, never less.  That is deliberate: the system is allowed to be
inconvenient, never to auto-reject a candidate on partial evidence.
"""

from __future__ import annotations

from . import config
from .schemas import AgentVerdict, CaseResult, Decision, Evidence


def fuse(verdicts: dict[str, AgentVerdict]) -> tuple[float, list[Evidence]]:
    """Weighted noisy-OR over the available specialists."""
    weights = {"resume": config.WEIGHTS.resume, "video": config.WEIGHTS.video,
               "audio": config.WEIGHTS.audio}
    keep = 1.0
    evidence: list[Evidence] = []
    for name, w in weights.items():
        v = verdicts.get(name)
        if v is None or v.error is not None:
            continue
        contrib = w * v.probability
        keep *= 1.0 - min(contrib, 0.99)
        evidence.append(
            Evidence(
                code=f"fusion_{name}",
                label=(f"{name} specialist p={v.probability:.2f} "
                       f"-> contributes {contrib:.2f}"),
                weight=w,
                strength=v.probability,
                locator="fusion",
                detail={"agent": name, "weight": w,
                        "probability": round(v.probability, 4)},
            )
        )
    return 1.0 - keep, evidence


def decide(probability: float, verdicts: dict[str, AgentVerdict],
           guardrails: list[str]) -> Decision:
    """Three-way decision with guardrails applied last."""
    if probability >= config.POLICY.block_threshold:
        decision: Decision = "BLOCK"
    elif probability <= config.POLICY.clear_threshold:
        decision = "CLEAR"
    else:
        decision = "REVIEW"

    degraded = any(v.error for v in verdicts.values())
    incomplete = len(verdicts) < 3

    # A block is a claim about a person's livelihood: never on partial evidence.
    if decision == "BLOCK" and (degraded or incomplete):
        decision = "REVIEW"
    if degraded and "DEGRADED_MODE" not in guardrails:
        guardrails.append("DEGRADED_MODE")
    if incomplete and "INCOMPLETE_EVIDENCE" not in guardrails:
        guardrails.append("INCOMPLETE_EVIDENCE")
    if decision == "BLOCK" and config.POLICY.human_review_on_block:
        if "HITL_REQUIRED" not in guardrails:
            guardrails.append("HITL_REQUIRED")
    if config.POLICY.redact_pii and "PDPO_REDACTION" not in guardrails:
        guardrails.append("PDPO_REDACTION")
    return decision


def needs_reflection(probability: float, verdicts: dict[str, AgentVerdict],
                     reflections: int) -> bool:
    """Reflection fires only in the uncertain band and only once."""
    if reflections >= config.POLICY.max_reflections:
        return False
    if not (config.POLICY.review_low <= probability <= config.POLICY.review_high):
        return False
    return any(v.error is None for v in verdicts.values())


def build_narrative(result: CaseResult) -> str:
    """One-paragraph, number-preserving summary for a non-technical reviewer."""
    flagged = [v for v in result.verdicts.values()
               if v.error is None and v.probability >= 0.5]
    if not flagged:
        head = (f"Case {result.case_id}: no forensic signal fired "
                f"(risk {result.probability:.2f}).")
    else:
        parts = ", ".join(
            f"{v.agent} {v.probability:.2f} ({v.top(1)[0].label[:70]})"
            for v in flagged if v.top(1)
        )
        head = (f"Case {result.case_id}: risk {result.probability:.2f}, "
                f"driven by {parts}.")
    tail = {
        "CLEAR": "Recommendation: proceed to human interview.",
        "REVIEW": "Recommendation: route to a human reviewer; do not auto-reject.",
        "BLOCK": "Recommendation: hold the application and require human sign-off.",
    }[result.decision]
    guard = f" Guardrails: {', '.join(result.guardrails)}." if result.guardrails else ""
    return f"{head} {tail}{guard}"
