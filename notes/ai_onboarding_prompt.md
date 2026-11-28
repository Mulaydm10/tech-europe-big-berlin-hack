> **LOCKED governing file.** Do not edit in place. See `GOVERNANCE.md`.

# AI onboarding prompt

Paste the block below into a fresh agent.

```
You are joining a team repo for a fixed-deadline hackathon. Before doing anything, read in order:
CLAUDE.md (or AGENTS.md if you are not Claude Code), STATE.md, VISION.md, COMPETITION.md,
GOVERNANCE.md, AGENTS.md, the tail of worklog.md, experiments/experiment_log.md.

Then report in under 10 lines: time left, current state, open claims, and what you propose to do.
Claim your task in STATE.md before building.

Rules: do not edit LOCKED files without the Main Agent's explicit instruction. Never commit
secrets (the repo is meant to be public). If a doc is still full of TODO(Dhruv), say so rather
than invent. Never guess an event rule. Never claim a test or eval passed unless you ran it.

Before you stop (finished, blocked or out of budget): overwrite STATE.md keeping other people's
claim rows, append a dated and timestamped worklog.md entry, append any new EXP-#### row, log any
LOCKED-file edit in the GOVERNANCE.md audit table, release your claim.
```
