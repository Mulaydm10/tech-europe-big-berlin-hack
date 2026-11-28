> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Experiments and spikes

Anything tried to answer a question (API check, latency measurement, prompt comparison, prototype)
gets an `EXP-####`.

## Log schema (`experiment_log.md`, append-only)
| Column | Content |
|---|---|
| ID | `EXP-####`, sequential |
| Time (CET) | `YYYY-MM-DD HH:MM` of this row |
| Owner | Human or agent |
| Hypothesis | What we expected |
| Result | Observed numbers or behaviour; `running` if open |
| Verdict | `keep`, `drop`, `unclear` or `open` |
| Refs | `Q-####`, `ADR-####`, `DEMO-####`, log directory |

Do not edit a row. Record a result by appending a new row with the same ID.

## Rules
- Raw output goes in `logs/<EXP-####>_<YYYY-MM-DD>_<slug>/`.
- Only report numbers you measured; name the log directory.
- Throwaway code lives in `scratch/`; anything that survives moves into the source tree.
