"""Talent Guard AI - a multi-agent forensic workbench for hiring integrity.

Modules
-------
config      Runtime configuration (thresholds, model names, budgets).
schemas     Shared dataclasses for evidence, verdicts and case files.
llm         DeepSeek chat model (LangChain) with a deterministic offline fallback.
pdf_forensics   GUARD: PDF text-layer forensics for resume prompt injection.
video_forensics Signal forensics for face-swap / deepfake interview clips.
audio_forensics Signal forensics for spliced / vocoded / cloned interview audio.
agents      The three specialist workers.
graph       LangGraph supervisor-worker orchestration.
scoring     Evidence fusion, calibration and decision policy.
report      Explainable evidence-chain rendering (Markdown / JSON).
"""

__version__ = "1.0.0"
