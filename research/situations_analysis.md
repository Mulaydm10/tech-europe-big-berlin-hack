# Arbio's 14 situations: what each one really tests

The data is from `data/arbio/situations.json`. Each situation hides a trap beyond "answer the guest".

| # | Situation | The real test | FixFlow feature |
|---|---|---|---|
| S01 | Heating, 2-year-old | It gets worse over time: no safe fix, owner out of office, hotel or money requests, then a move or refund | Diagnosis loop, Property Management decides the surcharge, decision engine (vulnerable guest, money → assist), watcher updates |
| S02 | Late arrival at night | Lock battery critical at 18:30, five hours before the guest arrives at 23:46. Only the night phone (Marek) is staffed | Proactive outside event → case before the guest notices; on-duty routing at night |
| S03 | Mould, child with asthma | Health risk → move. The owner blames the guests and won't pay a move. We promised an answer before 18:00 | Safety and health triggers, routing step to Central Ops for the move, owner contact |
| S04 | Cold shower | A building-level fault (central heating works) that also hits the arrival in Studio 11 (S02) | Building-scope tickets linked across guests |
| S05 | Five friends | Cleaning marked "Finished" but the flat is dirty. The washer is out of order in the equipment data, while the auto-reply said yes. The building code changes on 1 Dec | Agents read equipment status and the plan; proactive warning |
| S06 | Late checkout vs early check-in | Same flat, two guests, and the cleaner is delayed. A beeping smoke detector is a safety item (never remove the battery). In German | Routing loop (cleaning), safety trigger, multilingual |
| S07 | Stay one more week | Clashes with S14 (Laura arrives in Top 3 on 2 Dec). Company invoice. Alternative: Penthouse | Next-arrival check in the context, Central Ops routing |
| S08 | New Expedia booking | Hidden double booking: Robert (Expedia, 3–6 Dec) vs Mei (Airbnb, 4–7 Dec), both in Kanalblick 1.2 | **Conflict detector** opens a case at 10:00, days before anyone arrives |
| S09 | Internet down | The auto-reply's knowledge was outdated (FRITZ!Box since 15.11). Provider outage. Compensation the next day | Diagnosis plus Tavily web search, newest knowledge wins |
| S10 | Police and noise | Owner and building management need a statement by Monday. Damage after checkout → deposit | Property Management routing, owner contacts, FinOps |
| S11 | Bed bugs | The guest booked a €148 hotel herself. The next guest arrives tomorrow at 11:00. The owner says nobody enters without him | Pest routing (block, pest control, move, compensation), next-arrival flag |
| S12 | Old promise | 40% compensation demand plus a review threat. Arbio rule: a threat does not change the amount | Money → assist, Guest Experience approves |
| S13 | Dog | Booking.com says "pets on request", but the building says no dogs | Agent checks the unit rules and knowledge, Guest Communication decides |
| S14 | Italian | Travel cot, high chair, parking, arrival at 01:00 with a baby, and the Top 3 clash with S07 | Multilingual, item routing to cleaning, parking via FinOps |
