# STATE: live snapshot

> Overwritten every session (keep other people's claim rows). History goes in `worklog.md`.
> **Tie-break:** if this file and the worklog disagree about what is true now, this file wins; the
> worklog explains how we got here.

## Clock
- Deadline: see [`COMPETITION.md`](COMPETITION.md#key-times).
- Time remaining: recompute from `COMPETITION.md`; do not trust a stored countdown.

## Done
- Repo scaffolded (`ADR-0001`); Arbio track selected (`ADR-0003`).
- Arbio world, diagnosis/routing/watcher loops, conflict detector, live agent map and decision flowchart are on `main` (`EXP-0008` to `EXP-0014`).
- Vonage Video guest/ops calls merged from PR #3 (Ali). Guest report widget + stay preview merged from PR #4 (Ali); preview at `/static/stay.html?r=<reservation>`.

## In flight
- Guest widget backend API merged from PR #5 (Ali): signed reservation-scoped tokens, `/api/widget/*`; needs `FIXFLOW_WIDGET_SECRET` (32+ chars) and `FIXFLOW_WIDGET_ISSUER_KEY` to enable. See `docs/widget-api.md`.
- Vonage live credentials: set `VONAGE_APPLICATION_ID` and `VONAGE_PRIVATE_KEY_PATH` in `.env` on the demo host; without them calls fall back to browser + Gradium voice.

## Blocked
- Public deployment needs access control; the app and Vonage call endpoints currently use demo-only reservation IDs.
- Conflict: concurrent `main` and Vonage branches both used `EXP-0008`, then both used
  `EXP-0011`. PR #2 is closed but its branch remains discoverable; PR #3 is the integrated
  version. Dhruv was asked in PR #3 to decide how to handle the duplicate IDs before merge.

## Next intended step
1. DONE: Ali's Vonage experiment renumbered to `EXP-0015` (EXP-0011 was taken by the conflict detector).
2. Confirm official rules and submission method (`Q-0004`, `Q-0005`, `Q-0007`); make the repo public before submission (secret scan first).
3. Align `README.md`, `DEMO.md`, `CLAUDE.md` with the current prototype; record the 2-minute video.

## Latest experiment
- `EXP-0011`: Vonage integration passed real session/token and two-browser test-device media checks;
  Ali's local call check passed; Dhruv review and duplicate-ID decision pending.

## Work claims
Add a row before starting; delete it the moment you stop. Rules are in `AGENTS.md`.

| Surface / task | Claimed by (human or agent) | Since (CET) | Refs |
|---|---|---|---|

---
Last updated: 2026-11-28 15:50 CET by Claude (merged PR #3 and PR #4)
