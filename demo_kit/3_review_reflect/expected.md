# Talent Guard AI - case 3_review_reflect

**Decision: REVIEW**  |  risk score **0.55**  |  520 ms  |  reflection passes: 1

Artifacts reviewed: resume `a485877a35a4`, video `62c449395b2a`, audio `7e51f78118f6`

## Specialist verdicts

| specialist | p(tampered) | latency | status |
|---|---|---|---|
| audio | 0.81 | 120 ms | 60ms F0 track |
| resume | 0.03 | 25 ms | judge=rule |
| video | 0.13 | 204 ms | roi=centre-box |

## Evidence chain

| # | specialist | observation | locator | contribution |
|---|---|---|---|---|
| 1 | audio | F0 step between the first and last third (semitones): 9.7156 | frame-level, 16000 Hz | 0.27 |
| 2 | audio | prosodic F0 range (semitones, IQR): 10.2915 | frame-level, 16000 Hz | 0.19 |
| 3 | audio | energy above 4 kHz / total: 0.3685 | frame-level, 16000 Hz | 0.07 |
| 4 | audio | pitch jumps 9.7 semitones between the first and last third of the answer | 60 ms F0 track | 0.00 |
| 5 | video | all measurements inside the authentic range (strongest counter-signal: double-JPEG comb: (even-odd)/N over mid | centre-box ROI [62, 35, 161, 192] | 0.00 |

## Recommendation

Case 3_review_reflect: risk 0.55, driven by audio 0.81 (F0 step between the first and last third (semitones): 9.7156). Recommendation: route to a human reviewer; do not auto-reject. Guardrails: REPEAT_SUBMISSION, REPEAT_SUBMISSION, PDPO_REDACTION.

## Guardrails applied

- `REPEAT_SUBMISSION`
- `REPEAT_SUBMISSION`
- `PDPO_REDACTION`

> This report contains no candidate name and no raw media. Only hashes and derived features are stored, in line with the Hong Kong Personal Data (Privacy) Ordinance.