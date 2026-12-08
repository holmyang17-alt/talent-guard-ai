"""Streamlit demo - the laptop screen at the poster session.

Run with:  streamlit run app/streamlit_app.py

Deliberately single-screen: upload three files, press one button, read the
evidence chain.  No slides, as the poster instructions require.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tga.graph import CaseMemory, TalentGuard  # noqa: E402
from tga.report import render_markdown  # noqa: E402
from tga.schemas import Artifact, CaseFile  # noqa: E402

st.set_page_config(page_title="Talent Guard AI", layout="wide")

st.title("Talent Guard AI")
st.caption("Multi-agent forensic workbench for hiring integrity - "
           "resume injection, face-swap video, spliced audio")

with st.sidebar:
    st.subheader("Inputs")
    resume = st.file_uploader("Candidate CV (PDF)", type=["pdf"])
    video = st.file_uploader("Interview clip (mp4/avi)", type=["mp4", "avi", "mov"])
    audio = st.file_uploader("Answer audio (wav)", type=["wav"])
    run = st.button("Run forensic review", type="primary")
    st.divider()
    st.caption("No file leaves this machine. Only SHA-256 hashes and derived "
               "features are kept (PDPO).")

if run:
    if not any((resume, video, audio)):
        st.warning("Upload at least one file.")
        st.stop()

    tmp = ROOT / "out" / "uploads"
    tmp.mkdir(parents=True, exist_ok=True)
    case = CaseFile(case_id="demo", candidate_ref="CAND-DEMO")
    for kind, upload in (("resume", resume), ("video", video), ("audio", audio)):
        if upload is not None:
            path = tmp / upload.name
            path.write_bytes(upload.getbuffer())
            case.artifacts[kind] = Artifact(kind, str(path))  # type: ignore[arg-type]

    guard = TalentGuard(memory=CaseMemory())
    with st.spinner("Supervisor routing to specialists ..."):
        result = guard.run(case)

    colour = {"BLOCK": "🔴", "REVIEW": "🟠", "CLEAR": "🟢"}[result.decision]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Decision", f"{colour} {result.decision}")
    c2.metric("Risk score", f"{result.probability:.2f}")
    c3.metric("Latency", f"{result.latency_ms:.0f} ms")
    c4.metric("Reflection passes", result.reflections)

    st.subheader("Specialist verdicts")
    for name, v in result.verdicts.items():
        with st.expander(f"{name}: p = {v.probability:.2f} "
                         f"({v.latency_ms:.0f} ms)", expanded=v.probability >= 0.5):
            if v.error:
                st.error(v.error)
            for ev in v.top(4):
                st.markdown(f"- **{ev.label}**  \n  `{ev.locator}` "
                            f"contribution {ev.contribution:.2f}")
            st.json(v.features, expanded=False)

    st.subheader("Evidence chain")
    st.markdown(render_markdown(result, case))
else:
    st.info("Upload a CV, a clip or an audio answer, then press **Run forensic review**.")
