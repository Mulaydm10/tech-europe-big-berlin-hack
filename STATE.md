# STATE: live snapshot

> Overwritten every session (keep other people's claim rows). History goes in `worklog.md`.
> **Tie-break:** if this file and the worklog disagree about what is true now, this file wins; the
> worklog explains how we got here.

## Clock
- Deadline: see [`COMPETITION.md`](COMPETITION.md#key-times).
- Time remaining: recompute from `COMPETITION.md`; do not trust a stored countdown.

## Done
- Repo scaffolded (`ADR-0001`); Arbio track selected (`ADR-0003`).
- FixFlow prototype implemented in `app/` (guest and ops UIs, rule engine, Gemini agents,
  Tavily search, Gradium voice). Local suite: `uv run pytest -q`, 22 passed at 15:11 CET.
- `EXP-0008` Vonage guest/ops call implementation is committed on `ali/vonage-video`.

## In flight
- Issue #1 (`EXP-0008`): branch ready for review; live Vonage media test awaits team credentials.

## Blocked
- Public deployment is unsafe without access control: `/api/state` exposes guest data and
  `/api/reset` changes shared state without authentication. Vonage call endpoints share this demo-only limitation.
- Safety and human-handoff decisions are not fully enforced; see 15:02 CET worklog entry.
- Submission requirements (`Q-0004`, `Q-0005`, `Q-0007`) remain unverified.

## Next intended step
1. Live-test Issue #1 with Vonage credentials and two browsers; review PR on `ali/vonage-video`.
2. Fix reproduced safety and human-handoff failures; add regression tests.
3. Add access control before public deployment.
4. Align `README.md`, `DEMO.md`, `ADR-0002`, `CLAUDE.md` and submission evidence with the prototype.
5. Confirm official rules, partner technologies and submission method (`Q-0004`, `Q-0005`, `Q-0007`).

## Latest experiment
- `EXP-0008`: Vonage live-call integration implemented; mocked endpoint and browser fallback tested,
  actual Vonage media test pending credentials. Earlier `EXP-0003` to `EXP-0007` commits remain unlogged.

## Work claims
Add a row before starting; delete it the moment you stop. Rules are in `AGENTS.md`.

| Surface / task | Claimed by (human or agent) | Since (CET) | Refs |
|---|---|---|---|
| Vonage live calls for guest and ops | Codex (Ali's Issue #1) | 2026-11-28 15:04 CET | Issue #1, EXP-0008, `ali/vonage-video` |

---
Last updated: 2026-11-28 15:11 CET by Codex (Issue #1 implementation)
