# Big Berlin Hack: team repo

> Judges read this file. Replace the "Project" section before submission.

## Project
- **What it is:** TODO(Dhruv) (one sentence, after `Q-0001`)
- **Track:** TODO(Dhruv) (after `Q-0002`)
- **Demo video:** TODO(Dhruv) (link)
- **How to run:** TODO(Dhruv) (after `ADR-0002`)
- **Partner technologies used, and where in the code:** TODO(Dhruv), see
  [`notes/judging_alignment.md`](notes/judging_alignment.md)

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
