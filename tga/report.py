"""Render the explainable evidence chain.

The output is what a recruiter actually reads, so it is deliberately boring:
one decision, one number, then a table of observations with a locator each.  No
candidate name is ever printed - only the pseudonymous reference and the file
hash (PDPO: the reviewer already has the file).
"""

from __future__ import annotations

from .schemas import CaseFile, CaseResult

_BADGE = {"BLOCK": "BLOCK", "REVIEW": "REVIEW", "CLEAR": "CLEAR"}


def render_markdown(result: CaseResult, case: CaseFile | None = None) -> str:
    lines: list[str] = []
    lines.append(f"# Talent Guard AI - case {result.case_id}")
    lines.append("")
    lines.append(f"**Decision: {_BADGE[result.decision]}**  |  "
                 f"risk score **{result.probability:.2f}**  |  "
                 f"{result.latency_ms:.0f} ms  |  "
                 f"reflection passes: {result.reflections}")
    lines.append("")
    if case is not None:
        refs = ", ".join(f"{k} `{v.short_hash}`" for k, v in case.artifacts.items())
        lines.append(f"Artifacts reviewed: {refs}")
        lines.append("")

    lines.append("## Specialist verdicts")
    lines.append("")
    lines.append("| specialist | p(tampered) | latency | status |")
    lines.append("|---|---|---|---|")
    for name, v in result.verdicts.items():
        status = v.error or v.notes or "ok"
        lines.append(f"| {name} | {v.probability:.2f} | {v.latency_ms:.0f} ms | {status} |")
    lines.append("")

    lines.append("## Evidence chain")
    lines.append("")
    lines.append("| # | specialist | observation | locator | contribution |")
    lines.append("|---|---|---|---|---|")
    n = 0
    for name, v in result.verdicts.items():
        for ev in v.evidence:
            n += 1
            label = ev.label.replace("|", "/")[:110]
            lines.append(f"| {n} | {name} | {label} | {ev.locator} | "
                         f"{ev.contribution:.2f} |")
    if n == 0:
        lines.append("| - | - | no forensic signal fired | - | 0.00 |")
    lines.append("")

    lines.append("## Recommendation")
    lines.append("")
    lines.append(result.narrative)
    lines.append("")
    if result.guardrails:
        lines.append("## Guardrails applied")
        lines.append("")
        for g in result.guardrails:
            lines.append(f"- `{g}`")
        lines.append("")
    lines.append("> This report contains no candidate name and no raw media. "
                 "Only hashes and derived features are stored, in line with the "
                 "Hong Kong Personal Data (Privacy) Ordinance.")
    return "\n".join(lines)
