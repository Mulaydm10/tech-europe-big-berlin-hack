# Stay desk

Guest care for furnished apartments. A guest writes in the help button. Simple cases close themselves from the apartment and the reservation. Everything else becomes a ticket with an owner, a scope, and a way to approach it. When the desk teaches a case, the next one already knows.

This is a sample portfolio in the shape of an Arbio operation: units, reservations, and a playbook. The playbook is the part that usually lives in people’s heads.

## Run it

```bash
npm install
npm run dev
```

Open the site, then **Your stay** for the reservation page, **Help** (bottom right) to write in, or **Desk** for the team.

The dev server uses an in-memory database, so a restart restores the sample stays. On the desk, **Reset sample** does the same thing without a restart. With `DATABASE_URL` set, the app uses Postgres and keeps what the desk teaches.

## Show it

1. As Lena, ask for the Wi-Fi. She gets the network and the password. The ticket is already closed.
2. As Elias, say the heating is still cold. The guide he was given turns into a maintenance case with nobody on it yet.
3. As Mara, report no hot water. As Henrik, report the same thing. There is one building ticket, and both guests hear that someone is already coming.
4. On the heating case, open “Save a lesson for next time”, write the tip, and tick that the next guest hears it. Ask Lena about the heating. Her answer includes it.
5. As Jonas, say the apartment is dirty. The desk has the rate, the channel, and a note not to mention money until cleaning has a time.

Voice in the help panel reads replies aloud and can dictate, in browsers that allow it.

## What the playbook decides

| Case | What happens |
| --- | --- |
| Wi-Fi, door code, bill, late checkout | Closed in the chat, with the rule in front of the answer. A door code stays locked until 15:00 on arrival day. |
| Towels and supplies | The guest is told 18:00. The local team still owns the walk to the door. |
| Heating and noise | A first message tries the known fix. If the guest has already tried it, a person takes the case. |
| Hot water, safety | A person, urgently. A second report in the same building widens the ticket instead of opening another. |
| Dirty arrival, broken appliance, a disputed charge | A person, with the facts and the order of what to say. |
