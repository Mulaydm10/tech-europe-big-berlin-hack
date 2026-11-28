# Evals

Agent or model behaviour needs measured evidence, or the demo is a vibe. No eval harness exists
yet (it follows `ADR-0002`).

## First thing to do after the idea is chosen
Write 5 to 10 cases below, including every input used in `DEMO.md` and at least two that should
fail safely. Run them after each prompt, model or logic change, and log the run as an `EXP-####`.

| Case | Input | Expected behaviour | How checked | Last result (EXP-####) |
|---|---|---|---|---|

## Metrics to track
TODO(Dhruv) (for example success rate on the cases, response latency, cost per request; choose
what the track sponsor scores)
