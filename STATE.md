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
  `uv run pytest -q`: 27 passed at 15:23 CET; browser fallback, JS syntax and local SDK signing checked.

## In flight
- Issue #1: PR #3 open with Dhruv requested as reviewer. Real Vonage session/token creation and
  two-browser media with test devices passed; Ali tested the local preview and reported that it works.

## Blocked
- Public deployment needs access control; the app and Vonage call endpoints currently use demo-only reservation IDs.
- Conflict: concurrent `main` and Vonage branches both used `EXP-0008`, then both used
  `EXP-0011`. PR #2 is closed but its branch remains discoverable; PR #3 is the integrated
  version. Dhruv was asked in PR #3 to decide how to handle the duplicate IDs before merge.

## Next intended step
1. Dhruv reviews PR #3 and resolves the duplicate EXP IDs before merge.
2. Confirm official rules, partner technologies and submission method (`Q-0004`, `Q-0005`, `Q-0007`).
3. Align `README.md`, `DEMO.md`, `ADR-0002`, `CLAUDE.md` and submission evidence with the current prototype.

## Latest experiment
- `EXP-0011`: Vonage integration passed real session/token and two-browser test-device media checks;
  Ali's local call check passed; Dhruv review and duplicate-ID decision pending.

## Work claims
Add a row before starting; delete it the moment you stop. Rules are in `AGENTS.md`.

| Surface / task | Claimed by (human or agent) | Since (CET) | Refs |
|---|---|---|---|
| _none_ | | | |

---
Last updated: 2026-11-28 15:30 CET by Codex (Issue #1 claim released after Ali's test)
