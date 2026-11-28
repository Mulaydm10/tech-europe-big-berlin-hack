# OpenJev decision scorecard (Arbio's 14 situations)

OpenJev (APUS-OpenJev 9B, local on the Mac) is FixFlow's first decider for case type, decision-engine signals and owning team. Gemini is the fallback when OpenJev is unsure or unavailable; regex rules are the last resort.

## Accuracy (standalone eval, `scratch/openjev/eval.py`, ground truth = human dispatcher view)
| Decision | Old rules | OpenJev v1 | OpenJev v2 | **OpenJev v3 (live)** |
|---|---|---|---|---|
| Case type | 64% | 86% | 93% | **100%** |
| Owning team | n/a | 71% | 86% | **93%** |
| Signals (safety, human, upset, money, vulnerable) | 86% | 87% | 94% | **94%** |

## Live pipeline (all 14 situations taken over, 2026-11-28)
- Case type correct on **12/12** situations that opened a case. S02 and S08 opened none at 10:00, which is correct.
- Routed by **OpenJev in 10/10** routed cases. The Gemini Dispatcher was never needed.
- Signals decided by OpenJev in 11/12 cases. In S11 one signal was unsure and fell back.
- S01 (heating, toddler): **17.9 s** for the full take-over including routing, against ~38–40 s with the Gemini Dispatcher.

## FixFlow Decision Score: 93 / 100
| Component | Weight | Result | Points |
|---|---|---|---|
| Case type accuracy | 30 | 100% | 30.0 |
| Owning team accuracy | 25 | 93% | 23.3 |
| Signal accuracy | 25 | 94% | 23.5 |
| Decided by OpenJev without fallback (routing) | 10 | 100% | 10.0 |
| Speed (routed case vs 40 s Gemini baseline; S01 17.9 s) | 10 | 55% faster | 5.5 |
| **Total** | 100 | | **92.3 → 93** |

## How to re-run
- Accuracy: `FIXFLOW_DATA=synthetic .venv/bin/python scratch/openjev/eval.py v3`
- Live: `.venv/bin/python scratch/openjev/live14.py` (FixFlow and the OpenJev service running)
