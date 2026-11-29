# DEMO: rehearsed judge-facing script

Not a feature list. Each scenario is the exact happy path, click by click or command by command.

**Binding:** once any path exists, this file stays runnable at all times. Fixing a broken demo
outranks new features. Never delete a scenario; mark it `superseded by DEMO-####`.

Status values: `not built` · `draft` · `runs` · `rehearsed` · `broken` · `superseded by DEMO-####`

Length limits for the video and the pitch: [`COMPETITION.md`](COMPETITION.md#submission).

---

## DEMO-0001: submission video (2 min) — superseded by DEMO-0003
- **Status:** runnable, but predates the rulebook, the autonomy cards, onboarding and the watch (all 14 situations take over live; verified 2026-11-28)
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
## DEMO-0003: submission video (2 min, everything)

- **Status:** draft — numbers verified live 2026-11-29 08:10 CET, not yet filmed
- **Supersedes nothing.** DEMO-0001 predates the rulebook, the autonomy cards, onboarding and the
  watch. Film this one.
- **Budget:** 120 s. Narration is **297 words**: 150 s read slowly, 120 s at a brisk pace. Aim for the slow end and let the pictures carry the gaps.
- **If the take runs over 120 s, cut these two lines first** (−16 words, buys ~7 s), in this order:
  shot 9's closing *"and you can change it here"*, then the whole of shot 7 (the Vonage call) —
  the call is still on screen, so only the narration goes. Every
  number below is read from a live endpoint; if one changes, change the script, not the number.
- **Preconditions:**
  - `.env` loaded, server on `:8077`, funnel up (`tailscale funnel status` shows `/public`,
    `/api/widget`, `/api/phone`).
  - `curl -s localhost:8077/api/partners/check` → gemini, tavily, gradium, vonage all `ok: true`.
  - **Reset first:** ops → Reset demo. Check the clock reads Sat 28 Nov 10:00, 1 case, 2 tickets.
  - Warm the model with one situation before recording: the first Gemini call after a restart can
    take 20–50 s.
  - Two windows side by side: **left** `https://fixflow-arbio.vercel.app/stay` (guest),
    **right** `https://dhruvs-mac-mini.tailaf7ebe.ts.net:8443/ops` (ops).

### Shot list

| # | Time | Screen | Action | On-screen caption | Voice-over |
|---|------|--------|--------|-------------------|------------|
| 1 | 0:00–0:06 | Ops · **1 Connect** | Hold on the step rail | — | "Arbio runs short-stay apartments in Berlin and Vienna. When something breaks, a person does all the grunt work." |
| 2 | 0:06–0:16 | Ops · **1 Connect** | Click **Connect everything**; the seven tiles go lime one by one | `7 systems · 597 records · no setup` | "FixFlow connects to the systems they already run. Seven of them, five hundred and ninety-seven records, nothing to configure." |
| 3 | 0:16–0:20 | Ops · first-look panel | Scroll to the four findings | `found before any guest wrote in` | "Before a single guest writes in, it has already found this." |
| 4 | 0:20–0:38 | Ops · **2 What we found → Stale knowledge** | Let the three panes land: struck-through `4471#`, the unread mail, the ten names | `10 guests · a door that will not open` | "Their own knowledge base tells guests the Kanalblick door code is four-four-seven-one. An email nobody opened says it changed to eight-one-two-four. Ten arriving guests — Robert, Mei, Tim, Matteo — would be sent to a door that will not open." |
| 5 | 0:38–0:48 | Guest · Help → **Voice on** | Speak into the mic, don't type | `Gradium · speech in, speech out` | *(guest voice, in shot)* "There's no hot water this morning and we have a train at noon." |
| 6 | 0:48–1:04 | Guest · reply streams in | Let the Concierge answer | `honest: not ours to fix` | "The agents read the flat, the booking, and the building's post. The answer is honest: building management is replacing the circulation pump, there is no boiler in this studio, and we do not hold the key. So we say so — and we give a time." |
| 7 | 1:04–1:10 | Guest · **Call me** → ops · **Join call** | Phone rings; ops joins | `Vonage · and it briefs the technician first` | "If a person has to come, FixFlow phones them, briefs them, and puts the guest through." |
| 8 | 1:10–1:24 | Ops · **3 Rules → Rulebook** | Hover a contested rule so both quoted sources show | `75 rules · 13 contradict each other` | "Every one of those moves is governed. Seventy-five rules, lifted out of Arbio's own documents, each quoting the line it came from. Thirteen contradict another page — and there the AI is not allowed to guess." |
| 9 | 1:24–1:34 | Ops · **3 Rules → Rulebook → Teams** | Toggle one capability off, show the €50 and €2,000 limits | `degrees of freedom, human-editable` | "Each team carries a card: what it may do, and what it may spend. Guest Communication, fifty euros. Guest Experience, two thousand. The agents obey it, and you can change it here." |
| 10 | 1:34–1:44 | Ops · **3 Rules → Night orders** | Point at "21 written lines, 5 actual questions"; click **Grant authority**, sign | `authority expires · the rule never changes` | "At night the deciders are asleep. Twenty-one written lines collapse into five real questions. A named person signs — and that authority expires at dawn." |
| 11 | 1:44–1:52 | Ops · **4 Live → Dispatch** | Press **They say "ja, alles klar"** → all four chips go red | `said yes. heard nothing.` | "And a technician saying *ja, alles klar* is not an acceptance. Four items go out. Four have to come back." |
| 12 | 1:52–2:00 | Ops · **5 Proof** | Cut across the scored runs, then the partner row | `Gemini 4 · Gradium · Vonage · Tavily · Tailscale · Vercel` | "Fourteen situations, end to end on their data. Gemini, Gradium, Vonage, Tavily — all live. The repo is open." |

### Teleprompter (read straight through — 298 words)

> Arbio runs short-stay apartments in Berlin and Vienna. When something breaks, a person does all
> the grunt work.
>
> FixFlow connects to the systems they already run. Seven of them, five hundred and ninety-seven
> records, nothing to configure.
>
> Before a single guest writes in, it has already found this.
>
> Their own knowledge base tells guests the Kanalblick door code is four-four-seven-one. An email
> nobody opened says it changed to eight-one-two-four. Ten arriving guests — Robert, Mei, Tim,
> Matteo — would be sent to a door that will not open.
>
> *(guest, aloud: "There's no hot water this morning and we have a train at noon.")*
>
> The agents read the flat, the booking, and the building's post. The answer is honest:
> building management is replacing the circulation pump, there is no boiler in this studio,
> and we do not hold the key. So we say so — and we give a time.
>
> If a person has to come, FixFlow phones them, briefs them, and puts the guest through.
>
> Every one of those moves is governed. Seventy-five rules, lifted out of Arbio's own documents,
> each quoting the line it came from. Thirteen contradict another page — and there the AI is not
> allowed to guess.
>
> Each team carries a card: what it may do, and what it may spend. Guest Communication, fifty
> euros. Guest Experience, two thousand. The agents obey it, and you can change it here.
>
> At night the deciders are asleep. Twenty-one written lines collapse into five real questions. A
> named person signs — and that authority expires at dawn.
>
> And a technician saying *ja, alles klar* is not an acceptance. Four items go out. Four have to
> come back.
>
> Fourteen situations, end to end on their data. Gemini, Gradium, Vonage, Tavily — all live. The
> repo is open.

### Shown, not narrated

There is no room to say these. They are on screen anyway, and a judge who pauses will find them.
Keep each visible for at least 1.5 s.

| Feature | Where it is visible | Shot |
|---|---|---|
| Operations mailbox worked as a queue | **2 → The mailbox**: 5 unread, resolved to buildings, flats and named guests | 3 (scroll-past) |
| Open loops nobody owns | **2 → Open loops** | 3 (scroll-past) |
| Vision on a guest photo | guest attaches the boiler photo with the `+` button | 5 (optional B-roll) |
| Tavily diagnosing a fault we have never seen | agent map shows **Outside world** light up | 6 |
| The guided repair loop (ask, stop, hand over) | the reply asks one step, not five | 6 |
| 7 bookable services, gated by the cards | **3 → Services**, pending approval row | 9 (cut-in) |
| The payment gate | the €2,000 limit on the Guest Experience card | 9 |
| Ticket dedup, SLA, live agent map | **4 → Agent map / Tickets** | 7 |
| Full traceability | `/api/logs` tail in a terminal strip | under 12 |
| PACE ladder + the quiet window | **4 → Dispatch**, right-hand column | 11 |
| Cleaner's running order + the front-door gate | **4 → Today** | 11 (cut-in) |
| Public read-only mirror | the URL bar on `/public/ops` | 12 |

### Known-broken edges to avoid

- **Do not film from a laptop on the tailnet with an old build.** Fixed in `68a1440` (the widget now
  goes same-origin via `/fx`), but if you roll back, the Help button silently serves the canned
  sample and nothing in this script works. Check for **Call me / Show them**, not **Read replies**.
- Calls need https and mic/camera permission — grant both before recording, not on camera.
- First Gemini call after a restart: 20–50 s. Warm it.
- Night orders: sign only **one** rule on camera. The second signature looks identical and wastes 6 s.

### Reset procedure

ops sidebar → **Reset demo**, or `curl -X POST localhost:8077/api/reset`.
Check: clock Sat 28 Nov 10:00, 1 case, 2 open tickets. Demo stays (`rsv-demo-*`) survive a reset.

### Fallback if live fails

Without keys the rule engine still answers and tickets still route; Vonage falls back to a browser
call with the Gradium voice. If Gradium is out of credit the browser voice reads the reply and the
widget says so rather than going quiet.

### Last successful run (CET, by)

never — numbers verified live 2026-11-29 08:10 by Claude, not yet filmed.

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
