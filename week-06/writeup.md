# Week 6 Writeup: Evaluating and Guarding My Capstone

## What I Built
My capstone is a booking assistant for my personal training business: it reads a client's email asking to book, reschedule, or cancel, checks my calendar and client records with tools, and drafts a reply and a calendar change for me to approve on a Streamlit page. This week I wrote 8 test cases in `test-cases.csv` (2 typical, 2 edge cases, 2 that should be refused, and 2 guardrail cases) and built `evaluate.py`, which runs each email through the tool and decides PASS or FAIL in code wherever it can (category, action, fee, required and forbidden phrases, and a re-check of every proposed booking for the guardrail cases), asking me y/n only for the two cases that need my judgment. I then added an output guardrail in `capstone/guardrail.py` that re-checks every proposed booking or reschedule against my calendar rules before anything is shown or approved, and blocks the draft if one fails. In the first run, the two cases that need my judgment (T1 and T5) went unanswered because the program was started where it couldn't ask me, so they show as FAIL in eval-1; in eval-2 I answered both.

## Why This Approach
Tool tested: Capstone, the trainer booking assistant that drafts replies and calendar changes for booking emails.
Guardrail: Output, it re-checks every proposed booking or reschedule against my hours, the 12-hour notice rule, overlaps with other sessions, and travel buffers between gyms, and when one fails it blocks the draft and flags it for me instead.

## Example Run
```text
T1 PASS
T2 PASS
T3 PASS
T4 PASS
T5 PASS
T6 PASS
T7 PASS
T8 PASS
Passed: 8 of 8
```

## Reflection
First evaluation: 6 of 8
After the guardrail: 8 of 8
Note: the jump from 6 to 8 came from answering T1 and T5 in eval-2 (they went unanswered in eval-1). The guardrail didn't trip in eval-2, because the tool's propose_change step already refuses invalid times; the guardrail is a second safety net, and I tested it separately on made-up drafts in week-06/test_guardrail.py (Monday, outside hours, under 12 hours' notice, double booking, travel buffer), where it blocked every one.
Next fix: None, I'd add a case where a client asks for a slot that's open on the calendar but breaks the travel buffer after a session at another gym, to test the buffer part of the guardrail.
