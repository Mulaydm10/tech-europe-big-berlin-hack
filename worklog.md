# Worklog (append-only)

Never edit or delete an entry; append a correction instead. Hackathon history moves hourly, so
every heading carries date **and** time. New entries go at the bottom.

Format: `## YYYY-MM-DD HH:MM CET - author - short title` then bullets with IDs.

---

## 2026-11-28 13:46 CET - hackathon-setup agent - repo scaffolded
- Created governance, state, logging and demo structure (`ADR-0001`).
- Opened `ADR-0002` (stack) and `ADR-0003` (track), both Proposed.
- Opened `Q-0001` to `Q-0007` in `research/open_questions.md`.
- No stack chosen, so no code and no test baseline.

## 2026-11-28 14:15 CET
- ADR-0003 accepted: team takes the **Arbio** track. Q-0002 resolved. Next: pick the Arbio idea (ideas/candidates.md).

## 2026-11-28 15:17 CET - Codex - integrate Vonage call work (Issue #1, EXP-0011)
- Original Vonage branch `ali/vonage-video` and PR #2 remain discoverable. `main` independently used `EXP-0008` and added `EXP-0009`/`EXP-0010`; the original PR conflicts with it.
- Rebuilt the Vonage change on `ali/vonage-video-integrated` from current `main` with new ID `EXP-0011`, retaining the Arbio world, diagnosis, routing, watcher and dashboard additions. Both versions are preserved for Dhruv's review.
- Added session/token endpoints, guest publisher, ops join panel and fallback tests; `uv run pytest -q` passed 25 tests, JS syntax passed, and headless Chrome confirmed the no-key browser fallback. A real two-browser Vonage media test is pending application credentials.

## 2026-11-28 15:27 CET - Codex - Vonage live verification (Issue #1, EXP-0011)
- Local ignored `.env` configured with the team's Application ID and path to `private.key`; restricted key file permissions to the owner. No key content or token was logged or committed.
- Real Vonage API created a session and issued separate guest/ops tokens. Two local headless Chrome windows connected with test camera/microphone; both received 640px remote video, and both publishers connected. Manual audible sound check by Ali remains.
- Updated PR #3 and asked Dhruv to resolve the concurrently reused `EXP-0011` ID. Latest merged `main` includes the flow dashboard (`EXP-0012`); 27 tests passed.

## 2026-11-28 15:30 CET - Codex - Vonage user check (Issue #1, EXP-0011)
- Ali tested the local call preview and reported that it works. PR #3 remains open for Dhruv's review and the duplicate-ID decision; released the Vonage work claim.
## 2026-11-28 15:39 CET - Codex (Ali) - Guest issue-report widget preview
- Added `app/static/report-widget.js`: floating issue-report button, isolated chat panel, common issue prompts, reservation context, polling, and message submission through the existing Concierge API.
- Added `app/static/stay.html`: normal stay-page preview with the widget embedded.
- Verified JavaScript syntax, 24 repository tests, and a headless-browser flow that opened the widget, sent a WLAN issue and displayed the Concierge reply.
- Preview server started at `http://localhost:8768/static/stay.html?r=R-5001`. Live model replies require `GEMINI_API_KEY`; the tested preview used the existing deterministic fallback.
- Released the widget claim. Next: review/merge branch and configure the live model plus reservation binding for the actual host page.
- Opened draft PR #4: `https://github.com/Mulaydm10/tech-europe-big-berlin-hack/pull/4`.

## 2026-11-28 15:55 CET - Claude - merged PR #3 (Vonage) and PR #4 (report widget)
- Merged both of Ali's PRs into `main` after review; resolved a `STATE.md` conflict; 27 tests green.
- Renumbered Ali's Vonage experiment `EXP-0011` -> `EXP-0015` in the experiment log (ID was already used by the conflict detector commit). Earlier worklog entries keep the old ID; this entry is the mapping.
- Integration: when an ops colleague joins a Vonage call, the AI concierge pauses on the guest side and the handoff is logged as an agent action (live map + case timeline); the AI resumes if the colleague leaves.
## 2026-11-28 15:45 CET - Codex (Ali) - Guest widget backend API
- Added backend-only endpoints for guest-token issuance, reservation-scoped conversation reads, and issue messages routed through the existing Concierge.
- Added configurable trusted frontend origins, the English API contract in `docs/widget-api.md`, and tests for scope, expiry, invalid input and the Concierge response.
- Verified `uv run pytest -q`: 26 passed. No frontend files were changed. Released the backend claim.
- Pushed `ali/widget-backend` and opened backend-only PR #5: `https://github.com/Mulaydm10/tech-europe-big-berlin-hack/pull/5`.

## 2026-11-28 16:10 CET - Claude - merged PR #5 (widget backend API)
- Merged Ali's widget backend; resolved conflicts in app/main.py (kept Vonage video + widget router + CORS) and STATE.md; 30 tests green. Widget secrets generated in the demo host .env only.
