# Talent Guard AI - case 2_video_only

**Decision: BLOCK**  |  risk score **0.74**  |  626 ms  |  reflection passes: 1

Artifacts reviewed: resume `a485877a35a4`, video `1e0241d8a6f7`, audio `19075304e0d0`

## Specialist verdicts

| specialist | p(tampered) | latency | status |
|---|---|---|---|
| audio | 0.14 | 175 ms | 60ms F0 track |
| resume | 0.03 | 83 ms | judge=rule |
| video | 0.88 | 301 ms | roi=centre-box |

## Evidence chain

| # | specialist | observation | locator | contribution |
|---|---|---|---|---|
| 1 | audio | all measurements inside the authentic range (strongest counter-signal: F0 step between the first and last thir | frame-level, 16000 Hz | 0.00 |
| 2 | video | high-frequency share of the ROI spectrum: 0.163 | centre-box ROI [62, 35, 161, 192] | 0.55 |
| 3 | video | log2 high-frequency residual std: face ROI / background: 2.153 | centre-box ROI [62, 35, 161, 192] | 0.02 |

## Recommendation

Case 2_video_only: risk 0.74, driven by video 0.88 (high-frequency share of the ROI spectrum: 0.163). Recommendation: hold the application and require human sign-off. Guardrails: HITL_REQUIRED, PDPO_REDACTION.

## Guardrails applied

- `HITL_REQUIRED`
- `PDPO_REDACTION`

> This report contains no candidate name and no raw media. Only hashes and derived features are stored, in line with the Hong Kong Personal Data (Privacy) Ordinance.