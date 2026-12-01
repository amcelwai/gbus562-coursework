# Failure notes: slot-taken email classified as "not_booking"

## The runs

Both lines are in `capstone/runs/log.jsonl` (line numbers count from 1).

| | Failed run | Fixed run |
|---|---|---|
| Log line | 4 | 17 |
| `timestamp` | `2026-12-01T00:19:00+00:00` | `2026-12-01T00:20:50+00:00` |
| Email | `data/inbox/03-ethan-slot-taken.txt` | same |
| `output.category` | `not_booking` | `booking` |
| `output.reply` | `""` (empty) | full reply offering 8am, 4pm or 4:30pm |
| `output.changes` | none | none (correct: the slot is taken) |
| Tokens (in / out) | 18,035 / 708 | 18,420 / 621 |
| Claude time | 7.1 s | 6.39 s |

**Same input confirmed.** I compared the `input` field of the two lines in Python (`a["input"] == b["input"]`) and got `True`. Both hold the same 200-character raw email from Ethan Brooks, sent Wednesday, December 2, 2026 12:40 PM. The email asks for Saturday, Dec 5 at 10am at Clarendon. The only thing that changed between the runs is the prompt text described below.

The failed run was part of the first full test run (`runs/eval-1.txt`, 14/15). The fixed run came from re-running case 3 with the other no-change cases (`evaluate.py --only 3 4 5 6 7 14 15 2`). Case 3 passed again in the full re-run (`runs/eval-2.txt`, 15/15, log line 39).

## What went wrong

Claude handled the scheduling correctly. It found that Saturday 10am at Clarendon is taken (Priya has it). It looked up the nearest open times (8am, 4pm, 4:30pm). Correctly, it didn't propose a calendar change. Its note to Andrew even says *"Offered 8am, 4pm, 4:30pm alternatives"*.

Then it called `submit_draft` with `category: "not_booking"`. That threw the reply away: the app shows "Not a booking, handle yourself", and the client would have received nothing.

**Cause: the prompt never said what "booking" means when there's nothing to put on the calendar.** The instructions tied the two categories to drafting:

- prompts.py described the non-booking case as: call submit_draft with category "not_booking", an empty reply and **no change_ids**.
- The `submit_draft` tool description read: *"For anything that isn't a booking, reschedule or cancellation, use category=not_booking with an empty reply and no change_ids."*

Ethan's draft had no change_ids. Claude read "booking" as "a booking was made" rather than "the email asks for a booking", so it picked the category that matches an empty change list. Nothing in the prompt said a request that can't be met is still category "booking".

The other no-change cases in that run (Monday, outside hours, too soon, travel buffer) were classified correctly. So this was an ambiguous instruction that the model resolved differently on different emails, not a steady rule it always followed.

## What I changed

### prompts.py (the fix you asked about)

In the `## What you handle` section, I added one bullet between the "Anything else... is NOT yours" bullet and the "An email can hold more than one request" bullet. Nothing else in prompts.py changed.

Before:

```text
- Anything else (new-client inquiries, rate questions, nutrition or training questions, \
complaints) is NOT yours: call submit_draft with category "not_booking", an empty reply, no \
change_ids, and a one-line note telling Andrew what the email is about. Don't draft a reply.
- An email can hold more than one request. Handle each one and put every change in the same draft.
```

After:

```text
- Anything else (new-client inquiries, rate questions, nutrition or training questions, \
complaints) is NOT yours: call submit_draft with category "not_booking", an empty reply, no \
change_ids, and a one-line note telling Andrew what the email is about. Don't draft a reply.
- The category is about what the email ASKS, not whether a change gets made. A booking, \
reschedule or cancellation request is always category "booking" with a full reply, even when \
the time is taken, too soon, on a Monday or outside hours and you propose no change: the reply \
then explains why and offers open times.
- An email can hold more than one request. Handle each one and put every change in the same draft.
```

### tools.py (made in the same step, so it's part of the fix too)

I also reworded the `submit_draft` description in `TOOL_SPECS` so the tool definition says the same thing as the prompt:

Before:

```text
Finish: submit the reply draft and the change_ids to show Andrew. Call this exactly once, last.
For anything that isn't a booking, reschedule or cancellation, use category=not_booking with an
empty reply and no change_ids.
```

After:

```text
Finish: submit the reply draft and the change_ids to show Andrew. Call this exactly once, last.
Any booking, reschedule or cancellation request is category=booking with a reply, even with no
change_ids (e.g. the time is taken and the reply offers others). Only emails that aren't such
requests use category=not_booking with an empty reply.
```

Because both edits went into the same re-run, the log can't show which one alone fixed the failure. They say the same thing in two places, the system prompt and the tool definition.

### Not part of this fix

Between eval-1 and eval-2 I also widened the `must_say` phrases for test case 7 (Tyler, outside hours) in `data/test_cases.csv`. Tyler's reply was correct ("only open 5-9pm"), but the check only accepted "5pm", "5 pm", "5:00" or "hours". That was a change to the grader, not the tool, and it has nothing to do with Ethan's case.

## Takeaway

When a tool has a "flag it, don't draft" path, define the categories by **what the email asks for**, not by **what the tool ends up doing**. Otherwise a valid request that can't be met (taken slot, too soon, day off) can slide into the "no reply" path. A test that expects a reply with no calendar change (cases 3–7) is what caught this.
