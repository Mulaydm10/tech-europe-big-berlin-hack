# DEMO: rehearsed judge-facing script

Not a feature list. Each scenario is the exact happy path, click by click or command by command.

**Binding:** once any path exists, this file stays runnable at all times. Fixing a broken demo
outranks new features. Never delete a scenario; mark it `superseded by DEMO-####`.

Status values: `not built` · `draft` · `runs` · `rehearsed` · `broken` · `superseded by DEMO-####`

Length limits for the video and the pitch: [`COMPETITION.md`](COMPETITION.md#submission).

---

## DEMO-0001: submission video
- **Status:** not built
- **Preconditions:** TODO(Dhruv) (accounts, keys present in local env, seeded state, network,
  screen resolution)
- **Steps and expected output:**

| # | Time in video | Action (exact) | Expected on screen | Voice-over |
|---|---|---|---|---|
| 1 | TODO(Dhruv) | TODO(Dhruv) | TODO(Dhruv) | TODO(Dhruv) |

- **Known-broken edges to avoid:** TODO(Dhruv)
- **Reset procedure (back to clean state):** TODO(Dhruv) (stop processes, clear state, reseed,
  verify; give commands and the expected "clean" check)
- **Fallback if live fails:** TODO(Dhruv) (recorded take, cached responses; label them as such)
- **Last successful run (CET, by):** never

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
