# ADR-0002: Stack selection

- Status: Proposed
- Date and time (CET): 2026-11-28 13:46
- Decider: TODO(Dhruv)
- Answers: Q-0003
- Evidence: none yet

## Context
No language, framework, hosting or model provider has been chosen. The choice depends on the track
(`ADR-0003`) and on the partner-technology requirement in `COMPETITION.md`.

## Options considered (candidates, none selected)
| Option | For | Against |
|---|---|---|
| A. Python service plus a thin web UI | Broad LLM and ML libraries | UI polish costs extra; check latency budget |
| B. TypeScript end to end | One language for UI and service | Fewer ML tools |
| C. Python backend and TypeScript frontend | Each side uses its strength | Two toolchains and an interface to maintain |
| D. Other (name it) | | |

## Decision criteria
1. Official SDKs or APIs for the partner technologies we plan to use
2. Fit to the chosen track (response latency for one candidate, UX quality for the other)
3. What the people writing code already know well
4. Time from empty repo to a first runnable demo path
5. Ability to demo reliably on venue network, with a local fallback

## Decision
TODO(Dhruv)

## Acceptance checklist (all in the same change)
- [ ] Toolchain config and source tree added
- [ ] One smoke test runs **green**, verified by running it
- [ ] Canonical-commands table in `CLAUDE.md` filled in
- [ ] `tests/README.md` updated (LOCKED: log in the audit table)
- [ ] `.env.example` with variable names only
- [ ] `Q-0003` resolution appended to `research/open_questions.md`

## Consequences
TODO(Dhruv)
