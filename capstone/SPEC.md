# Capstone Spec: Trainer Booking Assistant (v1, locked 2026-11-30)

## The job
Read a client's booking email, check the calendar and client records, and draft (1) a reply and (2) a calendar change for Andrew to approve. Nothing is saved until he clicks Approve.

## Scope
- Handles: new bookings, reschedules, cancellations
- Anything else (new-client inquiries, questions): flagged "not a booking, handle yourself", no draft
- Input: email (pick from sample inbox or paste)
- Interface: Streamlit page with the draft reply and proposed calendar change side by side, plus Approve / Edit buttons

## Techniques
- Agent: Claude decides which lookups to make (client, recent sessions, availability, open slots) and in what order
- Prompt engineering: system prompt with business rules, tone, and 3-4 example emails with ideal replies
- Human oversight: Approval required

## Business rules
- Sessions: 60 minutes, $120
- Gyms (fictional names, real neighborhoods in Arlington, VA): Rosslyn, Courthouse, Clarendon
- Travel buffer between back-to-back sessions at different gyms: Rosslyn-Courthouse 30 min, Courthouse-Clarendon 30 min, Rosslyn-Clarendon 45 min
- Hours: Tue-Fri 5pm-10pm (last start 9pm); Sat-Sun 8am-8pm (last start 7pm); Monday off
- Booking notice: at least 12 hours ahead. Too-soon requests get a polite no plus the earliest valid slots
- Slot taken: offer 2-3 open times at the client's gym, closest to the request
- Cancellation: 24+ hours notice = full refund; under 24 hours = 50% fee ($60), mentioned kindly in the reply
- Reschedule: 24+ hours notice = free; under 24 hours = 25% fee ($30), mentioned kindly in the reply (the new time must still meet the 12-hour notice rule)
- Session focus: tool suggests it from the client's goals, notes, and last 2-3 sessions (e.g., no legs two days in a row; respect injuries)

## Key design decisions (grade-critical)
- All time rules (12h notice, 24h cancel/reschedule) are judged against the email's "Sent:" timestamp, never the computer clock, so runs are repeatable
- Log the raw email text as `input` (not the built prompt) so a Fixed run matches its Failed run exactly
- Run tests by picking emails from the sample inbox, not retyping
- Only the draft step (Claude calls) writes a log line; Approve does not
- cost.py reads log.jsonl, filters by model, prints average cost per run
- .gitignore (.venv/, __pycache__/) before the first commit; API-Key.txt stays outside the repo

## Tone
Friendly and casual, short. Sign-off:
Best,
Andrew McElwain

## Agent tools
- find_client(name_or_email)
- get_recent_sessions(client_id, n)
- check_availability(start, gym, as_of), which applies hours, the 12h notice rule, and gym buffers
- find_open_slots(gym, near_datetime, count, as_of)
- propose_change(action: add|move|cancel, ...), which returns the change for approval and never saves
- apply_change(...), which runs only when Andrew clicks Approve

## Fake data (capstone/data/)
- clients.json: 15 fictional clients (name, email, home gym, goals, notes such as injuries)
- gyms.json: 3 fictional gyms with hours and the buffer table
- calendar.json: ~3 weeks of sessions, some booked, with past sessions that include focus
- inbox/: ~15 sample emails, each with From, Sent (date/time), Subject, body

## Test requests (10+)
1. Simple booking with an open slot
2. Vague date ("next Tuesday evening")
3. Requested slot already taken
4. Back-to-back at Rosslyn then Clarendon (45-min buffer)
5. Request under 12 hours ahead
6. Request on a Monday (day off)
7. Request outside hours (Tue 3pm)
8. Reschedule with plenty of notice (no fee)
9. Late reschedule, under 24 hours (25% fee, $30)
10. Cancellation with 24+ hours notice (full refund)
11. Late cancellation (50% fee, $60)
12. Focus that conflicts with an injury note
13. Two requests in one email
14. New-client inquiry (should be flagged, not drafted)

## Business case inputs
- 15 clients, 30-40 booking emails per week (~150/month at 35/week x 4.33)
- 5-10 minutes per email today (~3-6 hours/week)
- Costs today: missed emails have lost clients and reviews; double bookings have lost clients; wrong gym/time in calendar has made him late or sent him to the wrong location
- Session price: $120
- Model: claude-sonnet-5; prices from Anthropic's pricing page on writeup day; cost per run from cost.py

## Run log
capstone/runs/log.jsonl, one JSON line per request: timestamp, model, input, output, input_tokens, output_tokens, seconds (totals across all Claude calls for that request). Written only by the tool.
