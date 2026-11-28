# CLAUDE.md: cold-start entry point

## What this is
Team repo for **Big Berlin Hack** ({Tech: Europe}), a fixed-deadline build-and-demo event.
FixFlow: multi-agent guest-problem system for the Arbio track (Python/FastAPI + static HTML, Gemini, Tavily, Gradium, Vonage).
Event facts, deadline and submission rules live only in [`COMPETITION.md`](COMPETITION.md).

## Read order (cold agent)
1. `CLAUDE.md` (this file). Not Claude Code? Start at `AGENTS.md`, then come back here.
2. `STATE.md`: what is true right now, and who has claimed what
3. `VISION.md`: the thesis
4. `COMPETITION.md`: event facts
5. `GOVERNANCE.md`: what you may edit
6. `AGENTS.md`: concurrency rules
7. Tail of `worklog.md` (about the last 50 lines)
8. `experiments/experiment_log.md`

If a doc you need is still full of `TODO(Dhruv)`, **say so rather than invent** the answer.

## The three-piece pattern (do not conflate)
| File | Question it answers | How it changes |
|---|---|---|
| `CLAUDE.md` | How do I work here? | Edited rarely |
| `STATE.md` | What is true **now**? | **Overwritten** every session |
| `worklog.md` | How did we get here? | **Append-only**, dated and timestamped |

If `STATE.md` and `worklog.md` disagree about the present, `STATE.md` wins.

## Governance
Dhruv Mulay is the **Main Agent** and the sole authority over LOCKED files (they open with a
LOCKED banner). Do not edit one without his explicit instruction, and log every such edit in the
audit table in `GOVERNANCE.md`. `CLAUDE.md`, `STATE.md`, `AGENTS.md` and `DEMO.md` are
deliberately not locked.

## Concurrency
More than one human and agent works here at once. Claim before you build, and update `STATE.md`
before you yield. Full rules are in [`AGENTS.md`](AGENTS.md).

## ID scheme
| ID | Meaning | Defined in |
|---|---|---|
| `ADR-####` | Decision | `design/decisions/` |
| `Q-####` | Open question | `research/open_questions.md` |
| `EXP-####` | Experiment or spike | `experiments/experiment_log.md` |
| `DEMO-####` | Demo scenario | `DEMO.md` |

IDs are four digits, sequential, never reused. Pull before taking a new number. Put the ID in
every log row, commit subject, log directory name and cross-reference, so that
`grep -rn 'EXP-0003' .` recovers the full trace.

## Canonical commands
Stack: Python 3.11+ / FastAPI / uv, static HTML + Tailwind CDN (`ADR-0002`).

| Task | Command |
|---|---|
| Setup | `uv sync && cp .env.example .env` |
| Run | `set -a; source .env; set +a; uv run uvicorn app.main:app --host 0.0.0.0 --port 8077` |
| Test (smoke) | `uv run pytest -q` |
| Eval | replay situations: `curl -X POST localhost:8077/api/situations/S01/start` |

**Binding:** whoever resolves `ADR-0002` fills this table **and** lands a green smoke test
**in the same change**.

## Where things go
- `ideas/` candidate ideas and scoring (until `Q-0001` closes)
- `evals/` eval cases for agent behaviour
- `experiments/` spike log · `logs/` raw run output (gitignored) · `scratch/` throwaway
- `research/` prior art and open questions · `design/` architecture and ADRs
- `notes/judging_alignment.md` rubric mapped to artifacts · `submissions/` deliverables

## Hard rules
1. **This repo is intended to become public** (submission requirement). Never commit secrets, API
   keys, personal data, customer or sponsor-confidential material. History is public too.
2. Never guess an event rule. Unknown means `TODO(Dhruv)` and ask an organiser.
3. Never state a deadline or rubric weight outside `COMPETITION.md`; link to it.
4. Once a path exists in `DEMO.md`, keep it runnable. A broken demo outranks any new feature.
5. Never report a test or eval as passing unless you ran it.
6. `worklog.md` and the experiment log are append-only.

## End-of-session checklist
- [ ] Overwrite `STATE.md` (keep other people's claim rows)
- [ ] Append a dated and timestamped `worklog.md` entry
- [ ] Append any new `EXP-####` row
- [ ] Log any LOCKED-file edit in the `GOVERNANCE.md` audit table
- [ ] Release any finished or abandoned work claim
