> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# Design

## Architecture
Not defined yet. It follows `Q-0001` (idea), `ADR-0002` (stack) and `ADR-0003` (track). Describe
it in a new file `design/architecture.md` once those close.

## ADR process
1. Copy `decisions/ADR-0000-template.md` to `decisions/ADR-####-slug.md` with the next free number.
2. Status starts as Proposed. Link the `Q-####` it answers and any `EXP-####` evidence.
3. The Main Agent sets Accepted. An Accepted ADR is frozen; replace it with a new ADR and mark the
   old one `Superseded by ADR-####` (that status line is the only permitted edit).
4. On acceptance, append the resolution to `research/open_questions.md` and note it in the worklog.

Write an ADR for anything that is expensive to reverse. Keep it under one screen.
