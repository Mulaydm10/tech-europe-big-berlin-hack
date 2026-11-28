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
- Guest issue-report widget and stay-page preview implemented on `ali/report-widget`; browser smoke sent a WLAN issue through `/api/message` and displayed the Concierge reply. Local preview: `http://localhost:8768/static/stay.html?r=R-5001`.

## In flight
- Widget draft PR #4 (`ali/report-widget`) awaits review/merge. The local preview server runs on port 8768.

## Blocked
- Nothing recorded as blocked. Build work cannot sensibly start until `Q-0001` to `Q-0003` close.

## Next intended step
0. Review/merge the widget branch; configure `GEMINI_API_KEY` for live model responses and select the reservation in the real host page when embedding the widget.
1. DONE: track = Arbio (`ADR-0003`). Now pick the Arbio idea (`ideas/candidates.md`).
2. Pick the idea (`Q-0001`, `ideas/candidates.md`).
3. Get the rules, partner-technology list and rubric from organisers (`Q-0004`, `Q-0005`).

## Latest experiment
- None yet.

## Work claims
Add a row before starting; delete it the moment you stop. Rules are in `AGENTS.md`.

| Surface / task | Claimed by (human or agent) | Since (CET) | Refs |
|---|---|---|---|

---
Last updated: 2026-11-28 15:39 CET by Codex (widget preview completed; claim released)
