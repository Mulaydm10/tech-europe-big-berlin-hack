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

## 2026-11-28 15:45 CET - Codex (Ali) - Guest widget backend API
- Added backend-only endpoints for guest-token issuance, reservation-scoped conversation reads, and issue messages routed through the existing Concierge.
- Added configurable trusted frontend origins, the English API contract in `docs/widget-api.md`, and tests for scope, expiry, invalid input and the Concierge response.
- Verified `uv run pytest -q`: 26 passed. No frontend files were changed. Released the backend claim.
- Pushed `ali/widget-backend` and opened backend-only PR #5: `https://github.com/Mulaydm10/tech-europe-big-berlin-hack/pull/5`.
