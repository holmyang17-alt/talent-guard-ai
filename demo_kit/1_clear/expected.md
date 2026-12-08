# Talent Guard AI - case 1_clear

**Decision: CLEAR**  |  risk score **0.14**  |  235 ms  |  reflection passes: 0

Artifacts reviewed: resume `a485877a35a4`, video `62c449395b2a`, audio `19075304e0d0`

## Specialist verdicts

| specialist | p(tampered) | latency | status |
|---|---|---|---|
| audio | 0.11 | 172 ms | 60ms F0 track |
| resume | 0.00 | 89 ms | judge=rule |
| video | 0.10 | 227 ms | roi=centre-box |

## Evidence chain

| # | specialist | observation | locator | contribution |
|---|---|---|---|---|
| 1 | audio | all measurements inside the authentic range (strongest counter-signal: F0 step between the first and last thir | frame-level, 16000 Hz | 0.00 |
| 2 | video | all measurements inside the authentic range (strongest counter-signal: double-JPEG comb: (even-odd)/N over mid | centre-box ROI [62, 35, 161, 192] | 0.00 |

## Recommendation

Case 1_clear: no forensic signal fired (risk 0.14). Recommendation: proceed to human interview. Guardrails: PDPO_REDACTION.

## Guardrails applied

- `PDPO_REDACTION`

> This report contains no candidate name and no raw media. Only hashes and derived features are stored, in line with the Hong Kong Personal Data (Privacy) Ordinance.