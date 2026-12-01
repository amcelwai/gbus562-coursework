# Week 06

An evaluation set, an evaluation program, and an output guardrail for my capstone booking assistant ([`../capstone/`](../capstone/)).

- [`test-cases.csv`](test-cases.csv): 8 test emails (typical, edge case, should refuse, guardrail) with the expected result for each.
- [`evaluate.py`](evaluate.py): runs every case through the capstone tool and prints PASS or FAIL per case, asking me y/n only where a case needs my judgment. Run from the repo root: `.venv/bin/python week-06/evaluate.py --out week-06/runs/eval-N.txt`
- [`runs/eval-1.txt`](runs/eval-1.txt): first run, before the guardrail (6 of 8).
- [`runs/eval-2.txt`](runs/eval-2.txt): after adding the guardrail (8 of 8).
- [`../capstone/guardrail.py`](../capstone/guardrail.py): the output guardrail, which blocks any proposed booking or reschedule that breaks my calendar rules.
- [`test_guardrail.py`](test_guardrail.py): checks the guardrail on made-up drafts (no Claude calls), confirming it blocks rule-breaking bookings and lets valid ones through. Run from the repo root: `.venv/bin/python week-06/test_guardrail.py`
- [`prompts.md`](prompts.md): the prompts I used for the evaluation and guardrail steps.
- [`writeup.md`](writeup.md): what I built, why, an example run, and reflection.
- [`alder-creek/`](alder-creek/): the Alder Creek service desk assistant from the lecture, with its own evaluation and run.
