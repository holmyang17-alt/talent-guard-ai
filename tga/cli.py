"""Command line entry point.

    python -m tga.cli --resume cv.pdf --video interview.mp4 --audio answer.wav
    python -m tga.cli --resume cv.pdf --json out/case.json --md out/case.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .graph import CaseMemory, TalentGuard
from .report import render_markdown
from .schemas import Artifact, CaseFile


def build_case(args) -> CaseFile:
    case = CaseFile(case_id=args.case_id, candidate_ref=args.candidate_ref)
    for kind, path in (("resume", args.resume), ("video", args.video),
                       ("audio", args.audio)):
        if path:
            case.artifacts[kind] = Artifact(kind, str(path))  # type: ignore[arg-type]
    return case


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Talent Guard AI - hiring integrity workbench")
    ap.add_argument("--resume", help="candidate CV (PDF)")
    ap.add_argument("--video", help="interview clip (mp4/avi)")
    ap.add_argument("--audio", help="answer audio (wav)")
    ap.add_argument("--case-id", default="case-001")
    ap.add_argument("--candidate-ref", default="CAND-XXXX")
    ap.add_argument("--json", help="write the full case result as JSON")
    ap.add_argument("--md", help="write the evidence chain as Markdown")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if not any((args.resume, args.video, args.audio)):
        ap.error("give at least one of --resume / --video / --audio")

    case = build_case(args)
    guard = TalentGuard(memory=CaseMemory())
    result = guard.run(case)

    payload = result.to_dict()
    payload["artifacts"] = {k: {"sha256": v.sha256, "kind": v.kind}
                            for k, v in case.artifacts.items()}

    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(payload, indent=2))
    if args.md:
        Path(args.md).parent.mkdir(parents=True, exist_ok=True)
        Path(args.md).write_text(render_markdown(result, case))

    if not args.quiet:
        print(render_markdown(result, case))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
