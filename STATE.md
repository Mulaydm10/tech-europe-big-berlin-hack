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
- Backend-only guest widget API implemented on `ali/widget-backend`: reservation-scoped tokens, conversation read, issue submission through the existing Concierge, optional CORS allowlist, API contract and tests. Local suite: 26 passed at 15:44 CET.

## In flight
- Backend PR #5 (`ali/widget-backend`) awaits review/merge; no frontend files were changed.

## Blocked
- Nothing recorded as blocked. Build work cannot sensibly start until `Q-0001` to `Q-0003` close.

## Next intended step
0. Integrate the existing frontend with the widget API and issue guest tokens from a trusted host server. Set `FIXFLOW_WIDGET_SECRET`, `FIXFLOW_WIDGET_ISSUER_KEY`, and optionally `FIXFLOW_WIDGET_ORIGINS`.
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
Last updated: 2026-11-28 15:45 CET by Codex (widget backend complete; claim released)
