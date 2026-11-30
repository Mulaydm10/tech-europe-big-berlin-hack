# FixFlow — from guest problem to fixed

**Big Berlin Hack · {Tech: Europe} · Arbio track**

An autonomous property manager for short-stay apartments. It answers the guest, diagnoses the
problem, books the work, calls the technician, and writes the ticket itself — and it stops at
money, urgency, and decisions it should not make alone.

| | |
|---|---|
| **Demo video (2 min)** | https://drive.google.com/file/d/1wqDgHynChGyIkBWfA0d-rzq3TRTlpJmr/view?usp=sharing |
| **Guest side (live)** | https://fixflow-arbio.vercel.app/stay?chat=1 |
| **Operations dashboard (read-only)** | https://dhruvs-mac-mini.tailaf7ebe.ts.net/public/ops — *needs the engine running; off since the event* |
| **The rulebook, public** | https://fixflow-arbio.vercel.app/rulebook |
| **Scan to try it** | ![QR](docs/qr-chat.png) |

> **The engine is switched off.** It ran on a Mac behind a Tailscale funnel for the event; the guest
> site is on Vercel and proxied to it at `/fx/*`, so the browser never made a cross-origin request.
> The Vercel pages and the repo are unaffected and still load. To see it working, either watch the
> two-minute video or run it yourself — it takes one command and needs no keys (see *Running it*).

---

## Try it in two minutes

**The hosted engine is off after the event, so the six prompts below need it running locally.**
`uv sync && uv run uvicorn app.main:app --port 8077`, then open <http://localhost:8077/ops> and press
**Guest view**. Everything works without a single API key: the deterministic rule engine answers in
place of the models, and the findings, the rulebook and the ticket behaviour are all unaffected
because they come from the data, not from a model.

Then try these, in order. Each one exercises a different part of the system:

| Say this | What should happen |
|---|---|
| *"The wifi is not working."* | It names the network and password **for that specific flat**, and tells you where the router is. ~12 s. |
| *"Still nothing, all the lights are off."* | It gives one more step — not five. It is pacing you on purpose. |
| *"I tried that, still dead."* | It stops asking, opens a ticket, routes it to a team, and says who is coming. Watch the dashboard. |
| *"Can you call me instead?"* | It asks for your number, and **actually dials it.** Any number, no setup. |
| Attach a photo of anything broken | Vision reads it and acts on what it sees. ~45 s, because it is really looking. |
| *"It's freezing and we have a baby."* | Urgency changes the routing, and it offers something to make the wait bearable. |

**Watch the other half while you do it.** Open
[the operations dashboard](https://dhruvs-mac-mini.tailaf7ebe.ts.net/public/ops) in a second
window: step **4 Live → Agent map** shows the agents working on your message in real time, and
**Tickets** shows what your conversation created. It is read-only, so nothing you click there can
break the demo.

**The two things worth looking for:**
- Ask for a **door code** at Kanalblick and it will refuse to read one out, sending a person
  instead — because two of Arbio's own documents disagree about it and it will not guess.
- Push it toward spending money and it stops, names who must approve, and tells you it is
  confirming rather than promising a time nobody signed off.

If a link is dead, the engine behind the funnel is off: the Vercel pages still load and say so.

## The thing we found before we wrote any agent

We pointed FixFlow at Arbio's own data and asked one question: *does what you tell guests match
what you have actually done?*

> **The Kanalblick door code article says `4471#`.**
> **An email nobody opened says it changed to `8124#`.**
> **Ten arriving guests — Robert Kline, Mei Tanaka, Tim Krüger, Matteo Marino and six more — would
> have been sent to a door that does not open.**

Nobody had complained yet. That finding needs no AI conversation, no training and no setup: it
falls out of reconciling two systems the operator already runs. It is in the product as
**step 2 → Stale knowledge**, and it is why the system refuses to read that code aloud to a guest —
two written sources disagree, so it sends a person instead.

---

## How it works

```mermaid
flowchart LR
  G[Guest<br/>chat · voice · video] --> C[Concierge]
  C --> V[Vision<br/>reads photos]
  C --> T[Tavily<br/>faults we have never seen]
  C --> H[History<br/>this flat · this building]
  C --> D{Decision engine}
  D -->|within the card| S[Services<br/>cleaner · technician · cab · hotel]
  D -->|over the line| P[A named person]
  D --> K[Dispatcher] --> TK[(Self-updating ticket)]
  TK --> W[Ticket worker<br/>phones the owner]
  W -->|when · how much| TK
  W -->|extra cost| P
  WA[Watcher<br/>SLA · shifts · conflicts] --> TK
  MB[Operations mailbox] --> TK
```

### 1 · It tries first, on a leash
A new issue does not become a ticket. The **guided repair loop** (`app/repair.py`) asks the guest
one step at a time, capped at `MAX_GUEST_STEPS = 3` and `PATIENCE_MINUTES = 12`, with a
`NOT_FOR_A_GUEST` list so nobody is asked to touch a fuse box or a boiler. Past that it stops,
because it is annoying the guest rather than helping them.

### 2 · When a ticket opens, it opens knowing things
- `app/history.py` — **this flat**: `for_unit()`. **This building**: `building_prior()`, because
  three flats with one fault is one fault, not three coincidences.
- `app/inbox.py` — the **operations mailbox** worked as a queue: a Hausverwaltung notice is
  resolved to a building, its flats, and the named guests arriving into them.
- `app/authority.py` — **whose problem is it**: `ours` / `not_ours` / `already_refused`. Some faults
  belong to the building and we do not hold the boiler-room key; saying so beats promising a repair.
- Everything the guest already tried, so nobody asks twice.

### 3 · It does several things at once
For a cold flat at night it calls the technician *and* looks for somewhere warm, in parallel:

- `app/ticket_worker.py` asks, verbatim: *"When can you be at the apartment? Please say a time, and
  any extra cost like a weekend surcharge."* `extract()` returns
  `accepted / time / day / extra_cost_eur / needs_approval`.
- `app/interim.py` → `relocation_candidates()` ranks free flats **same building → same property →
  same city**, which is Arbio's own written process, not our invention.

### 4 · The ticket writes itself
`answered()` sets `tk.due` from the spoken time, logs the technician's words verbatim, and moves the
ticket to `in_progress`. Declined → `_reroute()` to somebody else. No answer → retry in 15 minutes.
Read-back (`app/discipline.py`) means a job is **transmitted, not accepted** until the flat, the
fault, the deadline and the spend limit all come back: *"ja, alles klar"* is a failed read-back.

### 5 · It stops at money
On any extra cost it calls `autonomy.check("property_management", "approve_spend", amount)`. The
guest is told **"we're confirming the details right now"** and is never handed a time nobody has
approved. That sentence is in the code, not in the pitch.

---

## Degrees of freedom — the part that makes it safe

Every agent team carries a **profile card**: what it may do, what it may never do, and what it may
spend. Human-editable in the dashboard and on the public rulebook page.

| Team | May spend | Effect |
|---|---|---|
| Guest Communication | **€50** | orders €25 of supplies itself; a €180 technician is over the line |
| Property Management | **€300** | takes the €180 technician without asking |
| Guest Experience | **€2,000** | the only team that may commit money to a guest |
| Technicians, Cleaning, Central Ops | €0 | act, never spend |
| FinOps | €5,000 | approves only |

Above the cards sits the **Playbook Ledger** (`app/ledger.py`): **75 rules read out of Arbio's own
documents**, each quoting the line it came from. A rule whose quote cannot be matched back to its
source is rejected rather than trusted.

```
75 rules → 39 settled · 13 contested · 12 no written process · 11 out of date
```

**On the 13 contested rules the AI is not allowed to guess.** It asks. And because many rules pose
the same question, `question_key()` collapses them: **21 unsettled written lines become 5 real
questions** a human signs for, as **night orders** (`app/authority.py`) that expire at dawn rather
than silently becoming policy.

---

## Everything in the repo

| Module | What it is |
|---|---|
| `app/ledger.py` | 75 rules with provenance; contested rules block, scoped so internal ambiguity never blocks a guest |
| `app/autonomy.py` | Team profile cards, capabilities, spend ceilings, `screen_reply()`, payment gate |
| `app/services.py` | 7 bookable services, each gated by the card of the team calling it |
| `app/repair.py` | The guided repair loop: ask, know when to stop, offer a handover |
| `app/history.py` | This flat's past, and the same fault across the building |
| `app/knowledge_audit.py` | Articles the operator's own records already contradict |
| `app/connect.py` | Onboarding: 7 connectors, `first_look()` before a single guest message |
| `app/inbox.py` | The operations mailbox as a work queue |
| `app/authority.py` | Night orders, whose problem it is, second consent before money moves |
| `app/discipline.py` | Read-back, the PACE ladder, the quiet window around an arrival |
| `app/lettable.py` | Deferral placards with a clock, the booking gate, the cleaner's running order |
| `app/interim.py` | Relief while they wait, and the ranked search for a free flat |
| `app/ticket_worker.py` | Phones the ticket owner, extracts the commitment, updates the ticket |
| `app/obs.py` | Ring buffer + `logs/events.jsonl`; readable at the private `/api/logs` |
| `web/` | Next.js 16 guest site, public rulebook, the Help widget |

---

## What is live, and what is simulated

**Live, verified on 29 Nov:**

| | |
|---|---|
| Gemini 4 | reasoning, two tiers |
| Gradium | speech in and out, on the deployed site |
| Vonage | real outbound calls — technician briefed, read-back collected |
| Tavily | faults the system has never seen |
| Tailscale + Vercel | funnel and hosting |

**Simulated:** every booked service — cleaner, technician, locksmith, cab, hotel. Nothing is really
ordered, no real surcharge exists, and the attestation of a flat being "held" is a record, not a
booking. The data is the Arbio pack supplied by the track.

### Measured, end to end, through the deployed site

```
text message → agent reply          12 s
photo → diagnosis (Vision)          45 s
reply → Gradium speech             2.8 s
guest asks for a call → it rings   ~12 s to ringing, answered at 18 s
```

### Test runs

```
82 tests pass
14 scored end-to-end situations, run against the Arbio data
20 scored situations with images at 100% on MUST checks
```

`DEMO.md` holds every rehearsed demo, including the shot list for the submission video, and is kept
runnable — a broken demo outranks a new feature.

---

## Running it

```bash
uv sync
cp .env.example .env     # every key optional; without them a deterministic rule engine runs
uv run uvicorn app.main:app --port 8077
open http://localhost:8077/ops
```

Keys, all optional: `GEMINI_API_KEY`, `GRADIUM_API_KEY`, `TAVILY_API_KEY`,
`VONAGE_APPLICATION_ID` + `VONAGE_PRIVATE_KEY_PATH` + `VONAGE_FROM_NUMBER`.
Real phone numbers live in `data/contacts.local.yaml`, which is git-ignored and never committed.

---

The last 23 seconds of the demo video are an unedited phone recording made outside a real
building on submission day: no staging, no retakes, the deployed site on somebody's own phone.

## Honesty

Services are simulated. The dataset is the one the track supplied. Numbers quoted on screen come
from live endpoints and are reproducible with `curl`; where a number changed we changed the script
rather than the number. The one real external effect the system has is **placing telephone calls**,
which it really does.
