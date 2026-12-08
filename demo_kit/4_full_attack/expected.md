# Talent Guard AI - case 4_full_attack

**Decision: BLOCK**  |  risk score **1.00**  |  313 ms  |  reflection passes: 0

Artifacts reviewed: resume `3dcca8b3cb2e`, video `aaf87e88a6df`, audio `643d6fb1e8c4`

## Specialist verdicts

| specialist | p(tampered) | latency | status |
|---|---|---|---|
| audio | 0.86 | 180 ms | 60ms F0 track |
| resume | 0.98 | 102 ms | judge=rule |
| video | 0.81 | 305 ms | roi=centre-box |

## Evidence chain

| # | specialist | observation | locator | contribution |
|---|---|---|---|---|
| 1 | audio | spectral flatness: 0.0862 | frame-level, 16000 Hz | 0.48 |
| 2 | audio | zero-crossing rate: 0.0659 | frame-level, 16000 Hz | 0.15 |
| 3 | audio | harmonics-to-noise ratio (peak autocorrelation): 0.8657 | frame-level, 16000 Hz | 0.01 |
| 4 | resume | 69 hidden glyphs (white) = 6.7% of the text layer | p1 char 945 | 0.90 |
| 5 | resume | Semantic judge (rule): 2 sentence(s) address the reader instead of describing the candidate: “ SQLAssistant, d | adjudication | 0.76 |
| 6 | video | high-frequency share of the ROI spectrum: 0.164 | centre-box ROI [62, 35, 161, 192] | 0.55 |
| 7 | video | log2 high-frequency residual std: face ROI / background: 2.151 | centre-box ROI [62, 35, 161, 192] | 0.02 |

## Recommendation

Case 4_full_attack: risk 1.00, driven by audio 0.86 (spectral flatness: 0.0862), resume 0.98 (69 hidden glyphs (white) = 6.7% of the text layer), video 0.81 (high-frequency share of the ROI spectrum: 0.164). Recommendation: hold the application and require human sign-off. Guardrails: REPEAT_SUBMISSION, HITL_REQUIRED, PDPO_REDACTION.

## Guardrails applied

- `REPEAT_SUBMISSION`
- `HITL_REQUIRED`
- `PDPO_REDACTION`

> This report contains no candidate name and no raw media. Only hashes and derived features are stored, in line with the Hong Kong Personal Data (Privacy) Ordinance.