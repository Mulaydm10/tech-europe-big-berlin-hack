# AGENTS.md: working concurrently

For any agent framework and any human. **Read order and the ID scheme are defined once, in
[`CLAUDE.md`](CLAUDE.md)** (plain Markdown, usable by any agent); read it next, including its hard
rules and canonical commands.

## Surfaces and owners
Own one surface at a time. Ask before changing someone else's.

| Surface | Paths | Owner |
|---|---|---|
| Governing files | LOCKED list in `GOVERNANCE.md` | Dhruv (Main Agent) |
| Core build | source tree (after `ADR-0002`) | TODO(Dhruv) |
| Interface / UX | TODO(Dhruv) | TODO(Dhruv) |
| Evals | `evals/`, `tests/` | TODO(Dhruv) |
| Demo and pitch | `DEMO.md`, `submissions/` | TODO(Dhruv) |
| Research and ideas | `research/`, `ideas/` | TODO(Dhruv) |

## Claiming work
1. Pull. Check the claims table in `STATE.md`.
2. Add your row (task, who, time in CET, IDs). Commit it alone and push, so others see it.
3. If the surface is already claimed, pick something else or ask the claimant.
4. **Release the moment you stop.** A stale claim blocks others worse than no claim.
5. A claim untouched for 2 hours may be questioned; ask the claimant or Dhruv before taking over.

Until a shared remote exists, claims are visible only on the same machine.

## The one hard rule
**Any agent finishing a unit of work updates `STATE.md` before yielding.** "Finishing" includes
getting blocked and running out of turns or budget. Write what is done, what is half-done, and the
next step.

## Parallel work hygiene
- Small commits with an ID in the subject where one applies; pull before push.
- Two agents on one machine use separate git worktrees.
- Never force-push or rewrite shared history.
- Append-only files merge with both sides kept; check the result after a merge.
- Resolving a `STATE.md` conflict: keep every live claim row.

## Escalation: conflicting work
Never silently pick a winner. Record the conflict under **Blocked** in `STATE.md`, keep both
versions discoverable (branches or both files, named in that entry), and ask Dhruv.
