# ADR-0001: Repo scaffold for a timed, multi-agent build

- Status: Accepted
- Date and time (CET): 2026-11-28 13:46
- Decider: Dhruv Mulay (setup brief), authored by hackathon-setup agent
- Answers: none
- Evidence: none

## Context
Several people and agents work in parallel under a fixed deadline. Idea, track and stack were open
when the repo was created.

## Options considered
| Option | For | Against |
|---|---|---|
| Bare repo, add structure later | Fastest start | State lives in heads; cold agents ask humans |
| Full toolchain scaffold now | Code starts at once | Commits to an undecided stack |
| Governance and state scaffold, no toolchain | Cold-startable, nothing to unwind | No runnable code yet |

## Decision
The third option. `STATE.md` is overwritten, `worklog.md` is append-only (union merge), event facts
live only in `COMPETITION.md`. Modules included: `ideas/` (idea not chosen), `evals/` (agentic or
LLM subject likely). Omitted: data, model and hardware modules.

## Consequences
- Nothing runs until `ADR-0002` is resolved; there is no test baseline.
- `ideas/` should be removed once `Q-0001` closes.
- Data or model directories get added only if the chosen idea needs them.
