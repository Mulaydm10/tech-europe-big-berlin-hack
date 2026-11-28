# STATE: live snapshot

> Overwritten every session (keep other people's claim rows). History goes in `worklog.md`.
> **Tie-break:** if this file and the worklog disagree about what is true now, this file wins; the
> worklog explains how we got here.

## Clock
- Deadline: see [`COMPETITION.md`](COMPETITION.md#key-times).
- Time remaining: recompute from `COMPETITION.md`; do not trust a stored countdown.

## Done
- Repo scaffolded (`ADR-0001`); Arbio track selected (`ADR-0003`).
- Current Arbio world, diagnosis, routing and watcher loops are on `main` (`EXP-0008` to `EXP-0010`).
- Vonage Video guest/ops call integration is on `ali/vonage-video-integrated` (`EXP-0011`).
  `uv run pytest -q`: 25 passed at 15:17 CET; browser fallback smoke and JS syntax checked.

## In flight
- Issue #1: integrated Vonage PR is being prepared; real two-browser media test awaits team credentials.

## Blocked
- Public deployment needs access control; the app and Vonage call endpoints currently use demo-only reservation IDs.
- Conflict: `main` advanced through `EXP-0010` while Ali's Vonage branch/PR #2 used
  `EXP-0008`, also used by `main`. Both versions remain on `ali/vonage-video` and `main`;
  integration is being prepared on `ali/vonage-video-integrated` as `EXP-0011`.
  Dhruv must review which branch to merge; do not merge PR #2 as-is.

## Next intended step
1. Review the integrated Vonage PR, then run a guest/ops live media test with team credentials.
2. Confirm official rules, partner technologies and submission method (`Q-0004`, `Q-0005`, `Q-0007`).
3. Align `README.md`, `DEMO.md`, `ADR-0002`, `CLAUDE.md` and submission evidence with the current prototype.

## Latest experiment
- `EXP-0011`: Vonage integration tested locally with mocks and browser fallback; live media pending credentials.

## Work claims
Add a row before starting; delete it the moment you stop. Rules are in `AGENTS.md`.

| Surface / task | Claimed by (human or agent) | Since (CET) | Refs |
|---|---|---|---|
| Integrate Vonage Issue #1 with current main | Codex (Ali's Issue #1) | 2026-11-28 15:14 CET | Issue #1, EXP-0011, `ali/vonage-video-integrated`; original PR #2 preserved |

---
Last updated: 2026-11-28 15:17 CET by Codex (Issue #1 integrated with current main)
