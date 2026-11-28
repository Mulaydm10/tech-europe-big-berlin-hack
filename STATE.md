# STATE: live snapshot

> Overwritten every session (keep other people's claim rows). History goes in `worklog.md`.
> **Tie-break:** if this file and the worklog disagree about what is true now, this file wins; the
> worklog explains how we got here.

## Clock
- Deadline: see [`COMPETITION.md`](COMPETITION.md#key-times).
- Time remaining: **about 24 h to submission** as of the last-updated line below. Recompute; do not
  trust a stale number.

## Done
- Repo scaffolded (`ADR-0001`).

## In flight
- Nothing.

## Blocked
- Nothing recorded as blocked. Build work cannot sensibly start until `Q-0001` to `Q-0003` close.
- Conflict: `main` advanced through `EXP-0010` while Ali's Vonage branch/PR #2 used
  `EXP-0008`, also used by `main`. Both versions remain on `ali/vonage-video` and `main`;
  integration is being prepared on `ali/vonage-video-integrated` as `EXP-0011`.
  Dhruv must review which branch to merge; do not merge PR #2 as-is.

## Next intended step
1. DONE: track = Arbio (`ADR-0003`). Now pick the Arbio idea (`ideas/candidates.md`).
2. Pick the idea (`Q-0001`, `ideas/candidates.md`).
3. Get the rules, partner-technology list and rubric from organisers (`Q-0004`, `Q-0005`).

## Latest experiment
- None yet.

## Work claims
Add a row before starting; delete it the moment you stop. Rules are in `AGENTS.md`.

| Surface / task | Claimed by (human or agent) | Since (CET) | Refs |
|---|---|---|---|
| Integrate Vonage Issue #1 with current main | Codex (Ali's Issue #1) | 2026-11-28 15:14 CET | Issue #1, EXP-0011, `ali/vonage-video-integrated`; original PR #2 preserved |

---
Last updated: 2026-11-28 15:14 CET by Codex (integration claim)
