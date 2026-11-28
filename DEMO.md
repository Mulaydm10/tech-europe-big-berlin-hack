# DEMO: rehearsed judge-facing script

Not a feature list. Each scenario is the exact happy path, click by click or command by command.

**Binding:** once any path exists, this file stays runnable at all times. Fixing a broken demo
outranks new features. Never delete a scenario; mark it `superseded by DEMO-####`.

Status values: `not built` · `draft` · `runs` · `rehearsed` · `broken` · `superseded by DEMO-####`

Length limits for the video and the pitch: [`COMPETITION.md`](COMPETITION.md#submission).

---

## DEMO-0001: submission video (2 min)
- **Status:** runnable (all 14 situations take over live; verified 2026-11-28)
- **Preconditions:** server running with `.env` (Gemini, Tavily, Gradium, Vonage keys); browser at `/` (guest left, ops right); press **Reset demo** first.
- **Steps and expected output:**

| # | Time | Action | Expected on screen | Voice-over |
|---|---|---|---|---|
| 1 | 0:00 | `/ops` → **AI flow** | Live agent map; Watcher has already found the S08 double booking | "Arbio's problem: guest issues that end up with a person doing all the grunt work." |
| 2 | 0:15 | **Situations** → S01 → **Let FixFlow take over** | Map: Concierge thinking (timer), then diagnosis, decision engine, Dispatcher; tickets for Property Management (Sophie, on call), Technician (Kowalczyk), Guest Comms (Lena) | "Three agents on Arbio's real data, routing to whoever is actually on duty." |
| 3 | 0:45 | Play the 11:40 technician call | Tickets update themselves; guest offered both options, no false promise | "Tickets change when the world changes." |
| 4 | 1:05 | Click a ticket | Decision engine score and gates, diagnosis hypotheses, routing plan, copilot reply plus **Send to guest** | "Layer 2: the copilot for the person who takes over." |
| 5 | 1:25 | Guest view → video call; ops → **Join call** | Vonage call; AI concierge pauses when the human joins | "Voice by Gradium, calls by Vonage, the brain is Gemini 4." |
| 6 | 1:45 | **AI flow** → decision flowchart | The lit path for this case | "Every decision explainable. Would Arbio use it on Monday? It runs on their data shape." |

- **Known-broken edges to avoid:** the first Gemini call after a restart can take 20–50 s (Argon); warm up with one situation first. Calls need https (use the tailnet URL) and mic/camera permission.
- **Reset procedure:** ops sidebar → **Reset demo** (or `curl -X POST localhost:8077/api/reset`). Check: clock shows Sat 10:00, 1 case (S08 double booking), 2 open tickets.
- **Fallback if live fails:** without keys the rule engine still answers and tickets still route; Vonage falls back to browser calls plus Gradium voice.
- **Last successful run (CET, by):** 2026-11-28 ~16:00, Claude (14/14 take-overs, live map verified)

---
## DEMO-0002: finalist pitch with live demo
- **Status:** not built
- **Preconditions:** TODO(Dhruv)
- **Steps and expected output:**

| # | Minute | Speaker | Action (exact) | Expected on screen |
|---|---|---|---|---|
| 1 | TODO(Dhruv) | TODO(Dhruv) | TODO(Dhruv) | TODO(Dhruv) |

- **Known-broken edges to avoid:** TODO(Dhruv)
- **Reset procedure (back to clean state):** TODO(Dhruv)
- **Fallback if live fails:** TODO(Dhruv)
- **Last successful run (CET, by):** never

---

If the demo gets deployed, add the deploy location and a one-line rollback to the reset procedure.

## Live URLs

- Site: https://fixflow-arbio.vercel.app  (Help button = the agents; /rulebook = the Playbook Ledger)
- Read-only ops: https://dhruvs-mac-mini.tailaf7ebe.ts.net/public/ops

The site is on Vercel; the engine runs beside the Arbio data and is reached over a Tailscale Funnel.
Public paths are /public/* (read only) and /api/widget/* (guest token scoped). Everything else, the
whole private /api and /ops, stays on the tailnet.

Note when testing from a machine on the tailnet: MagicDNS resolves the funnel hostname to the tailnet
address, and a browser there cannot open it on 443. That is a local artefact, not an outage. Check
from a phone on mobile data, or resolve the name against public DNS.
