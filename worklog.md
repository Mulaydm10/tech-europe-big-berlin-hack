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
