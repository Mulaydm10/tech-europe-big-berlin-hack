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

## 2026-11-28 15:39 CET - Codex (Ali) - Guest issue-report widget preview
- Added `app/static/report-widget.js`: floating issue-report button, isolated chat panel, common issue prompts, reservation context, polling, and message submission through the existing Concierge API.
- Added `app/static/stay.html`: normal stay-page preview with the widget embedded.
- Verified JavaScript syntax, 24 repository tests, and a headless-browser flow that opened the widget, sent a WLAN issue and displayed the Concierge reply.
- Preview server started at `http://localhost:8768/static/stay.html?r=R-5001`. Live model replies require `GEMINI_API_KEY`; the tested preview used the existing deterministic fallback.
- Released the widget claim. Next: review/merge branch and configure the live model plus reservation binding for the actual host page.
- Opened draft PR #4: `https://github.com/Mulaydm10/tech-europe-big-berlin-hack/pull/4`.
