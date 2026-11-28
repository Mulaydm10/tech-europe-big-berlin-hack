# Requirements check

Checked against the event rules (`COMPETITION.md`), Arbio's track brief (`research/arbio_brief.md`) and Arbio's data pack (`research/arbio_data_README.md`, `research/HOW_WE_WORK.md`). Last updated 2026-11-28.

## Event
| Requirement | Status | Where |
|---|---|---|
| At least 4 partner technologies | Gemini, Tavily and Gradium are done. Vonage is in progress (Ali, issue #1) | `app/llm.py`, `app/voice.py`, issue #1 |
| Public GitHub repo | **Open.** The repo is private now. Make it public before submitting and scan the history for secrets first | `submissions/README.md` |
| 2-minute video | **Open** | `DEMO.md` |
| Submission deadline | See `COMPETITION.md` | `COMPETITION.md` |

## Arbio track
| What they ask | Status | How FixFlow does it |
|---|---|---|
| Layer 1: solve it without a person, by voice or chat, end to end | Done | The Concierge agent works in chat, on voice calls (Gradium) and on video calls (Vision agent). It sends guide videos, searches the web for device fixes (Tavily) and applies policies such as late checkout |
| Layer 2: help the person who takes over | Done | Copilot in the ticket panel: summary, risk flags, next move, an editable reply and a "Send to guest" button |
| Layer 3: tickets that know who still has to do what and update themselves | Done | Each ticket has a team and an owner, a scope (stay, apartment or building), a deadline that respects the next arrival, links duplicate reports, raises priority when the guest chases, and updates on outside events (technician calls, emails, outages) |
| Build the knowledge of what to do (ontology, rules or playbook) | Done | Playbook, Arbio's HOW_WE_WORK, their knowledge entries and the unit, building, property and city notes are all agent context. The decision engine adds hard rules |
| Tickets have different scopes: reservation, unit or several | Done | `scope` covers reservation, unit and building. A problem spanning several units links to one ticket |
| Things change while a ticket is open | Done | Situation replay feeds timed events into `world_event` and the Dispatcher |
| The guest knows what's going on without hearing too much | Done | A no-promise guardrail and guest-safe summaries; internal IDs and teams stay hidden |
| UX counts as much as function | Done | Guest web app plus the ops dashboard |
| "Would we use it on Monday?" | Done | Runs on Arbio's own data shape, real teams and shifts, and their routing rules (on duty, then city, then skill, then workload) |
| Use their mock data | Done | `data/arbio/` loaded by `app/world.py`, with a simulated clock starting at their snapshot |
| Example cases | Done | All 14 situations can be replayed in the ops "Situations" view |

## Known gaps (next)
- Write new repair and cleaning jobs back into Arbio's cleaning and repair plan, and show the plan in ops.
- Compensation limits and Guest Experience approval as an explicit decision-engine rule.
- A relocation flow through Central Ops (situations S06 and S08).
- Vonage calls with a human joining live (issue #1).
