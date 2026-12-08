# Talent Guard AI

A multi-agent forensic workbench for hiring integrity — FTEC5660 *Agentic AI for
Business and FinTech*, group project (Huimeng YANG, Kaying TSE).

Three independent sensors inspect one application and a LangGraph supervisor fuses
them into a decision a recruiter can defend:

| Sensor | Question it answers | Method |
|---|---|---|
| **GUARD** (resume) | Was this PDF written to manipulate the screening system? | glyph-level text-layer forensics: white / sub-4 pt / off-page / `3 Tr` runs, zero-width payloads, homoglyph obfuscation, metadata injection, semantic adjudication |
| **Video** | Is the person on screen a live human? | rPPG cardiac SNR, noise-residual mismatch, double-JPEG histogram, silhouette gradient, motion-energy ratio, HF share, held frames, brightness jitter |
| **Audio** | Is this one speaker or two? | F0 continuity (60 ms track), F0 step, spectral flatness, HF ratio, HNR, silence ratio, MFCC micro-dynamics, loudness range, ZCR |

Everything is explainable: each measurement is reported with a locator (page and
character offset, ROI, timecode) and a contribution to the final score.

---

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "DEEPSEEK_API_KEY=your_key_here" > .env      # optional, see "LLM" below

# 1. regenerate the benchmark (deterministic, ~90 s on CPU)
make data

# 2. fit the two signal models on the train split (~10 s)
make models

# 3. reproduce every number on the poster (~25 s)
make bench

# 4. run one case end to end
make demo
```

`make demo` prints the evidence chain and writes `out/demo.json` + `out/demo.md`.

Interactive demo (the laptop at the poster session):

```bash
streamlit run app/streamlit_app.py
```

Four pre-built cases — each a complete application with a known outcome — live in
`demo_kit/`. No benchmark regeneration needed:

```bash
./demo_kit/run_all.sh        # 1_clear 0.14 · 2_video_only 0.74 · 3_review 0.55 · 4_full 1.00
```

**Setting this up on a Mac for the poster session?** Read
[`docs/演示说明书_MacBook.pdf`](docs/演示说明书_MacBook.pdf) — install, self-check,
the 3-minute stage script, and a troubleshooting table.

Tests:

```bash
make test          # 11 tests, ~2 s
```

---

## What is in the box

```
tga/
  config.py          thresholds, weights, budgets — every tunable in one place
  schemas.py         Evidence / AgentVerdict / CaseFile / CaseResult
  llm.py             DeepSeek via LangChain + deterministic offline rule judge
  pdf_forensics.py   GUARD: 7 text-layer signals + naive baseline
  video_forensics.py 8 signal measurements, Haar ROI with centre-box fallback
  audio_forensics.py 9 signal measurements, numpy/scipy only (no librosa)
  linear.py          transparent logistic scorer (weights live in JSON)
  agents/workers.py  the three specialists + cross-modal corroboration
  graph.py           LangGraph supervisor-worker topology + case memory
  scoring.py         noisy-OR fusion, three-way decision, guardrails
  report.py          evidence chain → Markdown
  cli.py             python -m tga.cli
app/streamlit_app.py single-screen demo
bench/
  generate_resumes.py  98 CVs, 7 attack families + 12 hard negatives
  generate_videos.py   54 clips, 5 reenactment artefacts
  generate_audio.py    48 answers, 4 synthesis artefacts
  train_models.py      fits video/audio logistic models on the train split
  run_benchmark.py     metrics, ablations, leave-one-family-out, figures
poster/               A0 portrait poster (HTML source + PDF builder)
docs/                 10-minute two-speaker script (+ printable PDF handout)
results/              metrics.json, figures, fitted models
```

## Results (held-out split, threshold 0.5)

| System | n | Accuracy | Recall | FPR | AUC |
|---|---|---|---|---|---|
| Keyword filter (industry default) | 49 | 0.53 | 0.20 | 0.12 | 0.54 |
| **GUARD** (resume) | 49 | **0.92** | 0.84 | 0.00 | 0.92 |
| Video specialist | 27 | 0.93 | 0.89 | 0.00 | 1.00 |
| Audio specialist | 24 | 1.00 | 1.00 | 0.00 | 1.00 |
| **Fusion** (application level) | 60 | **0.95** | 0.90 | 0.00 | 0.97 |

Application-level cases pair *one* tampered modality with two clean ones, so a
single specialist can recover at most a third of them by construction — that is
the argument for the supervisor (Fig. 1 on the poster).

### Where it fails (reported, not hidden)

* **Semantic-only attacks: 0/8.** A manipulative instruction in ordinary visible
  text, with no keyword and no hidden carrier, leaves a structural detector
  nothing to measure. The LLM judge is the designed answer and a one-line swap,
  but it is not in the numbers below.
* **Leave-one-family-out: 4 of 9 families transfer.** In-family AUC is 1.00;
  out-of-family recall collapses to 0 for five families. The specialists learn
  the signature of *our generator*, not a general concept of tampering. This is
  the honest estimate and the reason the product may only triage.
* **Double-JPEG comb is uninformative** after H.264 re-encoding — kept in the
  feature set, and reported as a negative result.

## LLM

The course mandates DeepSeek. Set `DEEPSEEK_API_KEY` and `tga/llm.py` calls
`deepseek-chat` through `langchain-openai` for the semantic adjudication step and
for the recruiter-facing narrative.

Without a key (or with `TGA_OFFLINE=1`) the same interface is served by a
deterministic rule judge, so **every number in `results/` reproduces offline,
with no network and no key.** That is a deliberate design choice: the numeric
evidence comes from signal extractors, never from the model, so the LLM is a
drop-in semantic layer rather than a dependency.

## Design notes worth defending in the viva

* **Noisy-OR, not a trained stack.** Monotone (more evidence never lowers risk),
  saturating (one strong signal is not diluted), decomposable (each agent's
  contribution is printed). A trained stack on this data volume would fit the
  generator.
* **The ATS reads text, not pixels.** So GUARD measures the text layer, not a
  rendered image. A screenshot-only pipeline would need the OCR fallback we do
  not have — stated as an assumption on the poster.
* **60 ms pitch windows.** At 25 ms a frame holds two periods, the windowed
  autocorrelation halves, and "prosodic range" becomes tracking noise (we
  measured 5.6 semitones on a monotone source). This bug is documented in
  `audio_forensics.py`.
* **Guardrails only ever make the decision more conservative.** A missing
  artefact or a crashed worker caps the outcome at REVIEW, so a partial pipeline
  can never block a candidate; every BLOCK carries `HITL_REQUIRED`.
* **PDPO by construction.** No media is stored, no candidate name is printed —
  only SHA-256 hashes and derived features.

## Ethics

The benchmark media is synthetic (rendered CVs, clips and speech) because the
Hong Kong Personal Data (Privacy) Ordinance forbids using real applicant data for
coursework. The system is designed to *hold and explain*, never to auto-reject:
every blocking decision requires a human sign-off.

## Regenerating the poster

```bash
make bench                              # refresh results/metrics.json + figures
python3 poster/build_poster.py          # -> poster/TalentGuard_A0.pdf (A0 portrait)
python3 docs/build_handout.py           # -> docs/TalentGuard_speech_10min.pdf
```
