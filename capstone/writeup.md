## What I Built

I built a booking assistant for my personal-training business: a Claude agent reads a client's email, checks my calendar and client records with tools, and drafts a reply and a calendar change that I approve before anything is saved or sent. It started as a command-line agent (`agent.py`, with its tools in `tools.py`) and a one-page Streamlit approval page. In Week 6 I added an output guardrail in code (`guardrail.py`) that blocks any proposed time that breaks a calendar rule, plus an evaluation set checked in code. Its first full run passed 14 of 15, because a slot-taken email was flagged as not a booking (`capstone/notes/failure-notes.md`); a prompt fix brought it to 15 of 15. In Week 7 I compared claude-sonnet-5 with claude-haiku-5-5 on the same cases (40 of 40 against 38 of 40) and kept Sonnet. Then I rebuilt the app as several pages (calendar, approvals and a Sent folder, AI activity, settings) and added a dashboard. Last, a test email from a stranger signed "Maya" showed that Claude would cancel a real client's session, so I added sender verification: only a client's exact email address can change their calendar, and that is enforced in code. The evaluation set now has 23 cases and passes 23 of 23.

## Why This Approach

Techniques: Agent and Prompt engineering. Agent, because every email needs different lookups in a different order (a vague date, a taken slot, two requests in one email), so Claude chooses which tools to call (find_client, get_recent_sessions, check_availability, find_open_slots, propose_change) instead of following a fixed script; Prompt engineering, because the system prompt carries my hours, travel buffers, notice and fee rules, tone, sign-off, and example replies.
Human oversight: Approval required, because a wrong time, gym, or fee in a reply means a missed session or a lost client, so I approve every draft and calendar change before anything is sent or saved.

## Business Case

Who uses it: Me, Andrew McElwain, a part-time personal trainer with 15 clients across three Arlington gyms (Rosslyn, Courthouse and Clarendon), every time a booking email arrives, about 30 to 40 times a week.
Problem: Each booking email takes me 5 to 10 minutes to read, check against my calendar and answer, which adds up to 3 to 6 hours a week, and missed emails, double bookings, and wrong gyms or times in my calendar have cost me clients and reviews.
Model: claude-sonnet-5
Prices used: $2.00 per million input tokens and $10.00 per million output tokens
Cost per run: $0.0398 (average of 322 claude-sonnet-5 runs in capstone/runs/log.jsonl, from cost.py)
Monthly volume: 150
Monthly cost: $5.97 ($0.0398 × 150)

## Example Run

Line 313 of `capstone/runs/log.jsonl` (test case 1 in the 23-of-23 run on December 9, 2026), copied exactly:

```json
{"timestamp": "2026-12-09T19:42:47+00:00", "model": "claude-sonnet-5", "input": "From: Maya Torres <maya.torres@example.com>\nSent: Wednesday, December 2, 2026 10:00 AM\nSubject: Session next Thursday?\n\nHi Andrew,\n\nCould I book a session next Thursday, December 10, at 5pm at Rosslyn? Trying to get an extra one in before my long run that weekend.\n\nThanks!\nMaya\n", "output": {"category": "booking", "reply": "Hi Maya,\n\nYou're booked for Thursday, Dec 10 at 5pm at Rosslyn. Since you've got a long run that weekend, we'll keep it light with some running-focused strength work and mobility, nothing too taxing on the legs. See you then!\n\nBest,\nAndrew McElwain", "changes": [{"change_id": "chg-1", "action": "add", "client_id": "c01", "client_name": "Maya Torres", "fee": 0, "fee_reason": "New session, $120.", "gym": "rosslyn", "start": "2026-12-10T17:00", "focus": "Running-focused strength + mobility (light legs)", "when": "Thursday, Dec 10, 5:00 PM", "gym_name": "Ironleaf Fitness Rosslyn"}], "note_for_andrew": "Added Maya's Dec 10 5pm session at Rosslyn; kept focus light on legs given her long run that weekend and her Dec 9 session the day before."}, "input_tokens": 19916, "output_tokens": 1036, "seconds": 13.56}
```

## Reflection

Failed run: 2026-12-01T00:19:00+00:00
What went wrong: The slot-taken email (Ethan asking for Saturday at 10am at Clarendon, which Priya already had) was classified as not_booking, so the reply offering other times was thrown away and the client would have received nothing; the cause was that the prompt and the submit_draft description tied the category to whether a change was made, not to what the email asked for.
How I fixed it: I added one bullet to prompts.py saying the category is about what the email asks, not whether a change gets made, so a booking, reschedule or cancellation request is always category "booking" with a full reply even when no change is proposed, and I reworded the submit_draft description in tools.py to say the same thing.
Fixed run: 2026-12-01T00:20:50+00:00
