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

## 2026-11-28 15:02 CET - Codex - repository analysis
- Reviewed current prototype and project documentation. Ran `uv run pytest -q`: 20 passed.
- Reproduced safety failure: after an existing Wi-Fi complaint, a gas-smell message receives no safety instruction and creates unrelated tickets, although the decision verdict is emergency.
- Reproduced human-handoff failure: a request for a real person yields an assist verdict but an automatic maintenance response and no human review step.
- Confirmed `/api/state` exposes reservation names and phone numbers without authentication; `/api/reset` is also unauthenticated. The copilot endpoint can expose door and Wi-Fi credentials.
- Found stale governance and submission artifacts: `README.md`, `DEMO.md`, `ADR-0002`, `CLAUDE.md`, `VISION.md`, judging alignment and experiment log lag behind the code. No source files were changed during this review.

## 2026-11-28 15:11 CET - Codex - Vonage live calls (Issue #1, EXP-0008)
- Added Vonage Python SDK, session/token endpoints, guest publisher and ops join panel; reused the existing camera/microphone stream so the AI loop keeps working.
- Without credentials, `/api/call/start` returns the specified 503 body and the browser call fallback remains usable.
- Verified `uv run pytest -q` (22 passed), JavaScript syntax, and a headless Chrome guest/ops fallback smoke test. Actual Vonage media needs application credentials and two-browser verification.
- Used `EXP-0008` because `EXP-0007` was already used by the Gradium commit, despite Issue #1 requesting that prefix.

## 2026-11-28 15:12 CET - Codex - Issue #1 review handoff (EXP-0008)
- Opened PR #2 from `ali/vonage-video` into `main` and requested review from Dhruv (`Mulaydm10`).
- Released the Vonage work claim. The remaining live media check needs the team's Vonage application credentials; no private key was committed.
