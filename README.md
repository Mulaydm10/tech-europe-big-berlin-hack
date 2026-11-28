# Big Berlin Hack: team repo

> Judges: start with **Project** below, then open `/ops` → Situations.

## Project: FixFlow, from guest problem to fixed
- **What it is:** A team of AI agents for Arbio. They solve a guest's problem by chat, voice or video call where they can. When they can't, they route it to the right operations team through tickets that update themselves, and they keep the guest informed without promising anything nobody has confirmed.
- **Track:** Arbio, "From Guest Problem to Fixed". All three layers: solving it without a person, a copilot for the person who takes over, and self-managing tickets.
- **Demo video:** TODO(Dhruv) (link)
- **How to run:**
  ```bash
  uv sync
  cp .env.example .env        # add keys (all optional; without them a deterministic rule engine runs)
  uv run uvicorn app.main:app --port 8077
  # open http://localhost:8077  (guest + ops side by side), /ops, /guest, /test, /static/stay.html
  uv run pytest -q            # 30 tests
  ```
- **Data:** Arbio's own data pack (`data/arbio/`): 10 apartments, about 90 bookings, 39 conversations, knowledge entries, people and shifts, the cleaning and repair plan, smart locks, the mailbox and 14 timed situations. It runs on a simulated clock that starts at their snapshot (Sat 28 Nov, 10:00).

### How it works
| Piece | What it does | Code |
|---|---|---|
| **Concierge agent** | Talks to the guest (chat, voice, video), sends guide videos, asks to see things on camera, applies policies | `app/agent.py` |
| **Diagnosis loop** | Ranks hypotheses with evidence from Arbio's records and web search, picks the one test that best separates them, then updates | `app/agent.py`, `app/loops.py` |
| **Vision agent** | Reads camera frames from a video call (error codes, leaks, lights) | `app/agent.py` |
| **Decision engine** | Two gates (can it be fixed remotely? should the AI act alone?), hard triggers (safety, money, a request for a human, chasing), a 0–100 priority score, and four outcomes: Auto, Assist, Escalate, Emergency | `app/decision.py` |
| **Dispatcher and routing loop** | Arbio's HOW_WE_WORK processes as a routing matrix, resolved to the person actually on duty (on duty, then city, then skill, then workload), with owner and building-management contacts | `app/agent.py`, `app/loops.py` |
| **Self-updating tickets** | Scope (this stay, the apartment or the building), duplicates linked, deadline pulled before the next arrival, updated by outside events | `app/engine.py` |
| **Watcher loop** | Escalates overdue tickets and re-routes them, hands over at shift change, sends guest updates every 30 min in emergencies, flags decisions waiting over 60 min | `app/loops.py` |
| **Conflict detector** | Finds problems before a guest does, such as the double booking hidden in Arbio's data (S08) | `app/loops.py` |
| **Ops dashboard** | Live agent map (who is thinking, on what, for how long), decision flowchart, tickets and board, conversations, a copilot with "Send to guest", and replay of all 14 situations | `app/static/ops.html`, `app/static/flow.js` |

### Partner technologies
| Partner | Used for | Code |
|---|---|---|
| **Google DeepMind Gemini** (Gemini 4 Argon, falling back to Carbon, then Neon, then Hydrogen) | Every agent decision, vision, the copilot and translation | `app/llm.py` |
| **Tavily** | Web search inside the diagnosis loop (device manuals, error codes, outages) | `app/llm.py` (`web_search`) |
| **Gradium** | Call voice: speech-to-text for the guest and text-to-speech for the concierge | `app/voice.py`, `app/static/guest.html` |
| **Vonage** | Video and audio calls in the browser; an ops colleague joins the live call and the AI steps back | `app/vonage_video.py`, `app/static/guest.html`, `app/static/ops.html` |

## Find it fast
| I need | Go to |
|---|---|
| Deadline, submission rules, tracks, team | [`COMPETITION.md`](COMPETITION.md) |
| What is happening right now | [`STATE.md`](STATE.md) |
| What we are building and why | [`VISION.md`](VISION.md) |
| How to run the demo or reset it | [`DEMO.md`](DEMO.md) |
| What judges score | [`notes/judging_alignment.md`](notes/judging_alignment.md) |
| What to hand in | [`submissions/README.md`](submissions/README.md) |
| Open questions | [`research/open_questions.md`](research/open_questions.md) |
| Candidate ideas | [`ideas/README.md`](ideas/README.md) |

## Read order for a cold agent
`CLAUDE.md` (or `AGENTS.md` if not Claude Code) → `STATE.md` → `VISION.md` → `COMPETITION.md` →
`GOVERNANCE.md` → `AGENTS.md` → recent `worklog.md` tail → `experiments/experiment_log.md`

If a doc is still full of `TODO(Dhruv)`, say so rather than invent.

## End-of-session checklist
- [ ] Overwrite `STATE.md` (keep other people's claim rows)
- [ ] Append a dated and timestamped `worklog.md` entry
- [ ] Append any new `EXP-####` row
- [ ] Log any LOCKED-file edit in the `GOVERNANCE.md` audit table
- [ ] Release any finished work claim

## Layout
```
design/       architecture and decisions (ADR-####)
research/     prior art and open questions (Q-####)
experiments/  spike log (EXP-####)
ideas/        idea candidates (remove once Q-0001 closes)
evals/        agent behaviour evals
notes/        onboarding prompt, glossary, judging alignment
logs/         raw run output, gitignored
tests/        no baseline yet
submissions/  deliverables staging
scratch/      throwaway, gitignored
```

## License
MIT, see [`LICENSE`](LICENSE).

## Deploying the site

The Next.js site in `web/` deploys to Vercel. Two settings:

- **Root directory:** `web`
- **Environment variable:** `NEXT_PUBLIC_FIXFLOW_API` = the FixFlow engines public URL
## Deploying the site

The Next.js site in `web/` deploys to Vercel. Two settings:

- **Root directory:** `web`
- **Environment variable:** `NEXT_PUBLIC_FIXFLOW_API` = the FixFlow engine's public URL

The engine itself (multi-agent AI, Playbook Ledger, phone and video) runs beside the Arbio data, not
on Vercel. The deployed site reads it at `/public/rulebook`, a read-only mirror; the edit, amend and
reset endpoints are never exposed beyond the private tailnet, so the live rulebook cannot be changed
from outside. With no engine reachable, `/rulebook` says so and the rest of the site works on its own.

Public (read-only) paths: `/public/ops` is the live dashboard, `/public/rulebook` the ledger,
`/public/api/*` the data behind them, `/public/health` liveness. Everything else, including the whole
private `/api`, stays on the tailnet. The dashboard served at `/public/ops` rewrites its own reads to
the mirror and refuses any write in the page, so a judge can watch the agents work and change nothing.
