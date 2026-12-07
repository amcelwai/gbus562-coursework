## What I Built
My capstone Trainer Booking Assistant reads client booking emails, checks my calendar and client records with tools, and drafts a reply and a calendar change for my approval. This week I compared two models for it, claude-sonnet-5 and claude-haiku-5-5. I built week-07/compare.py, which runs my 8 Week 6 test cases on each model and decides PASS or FAIL entirely in code with my Week 6 checks, with no y/n judging, so both models face exactly the same rules. It logs every run to week-07/runs/compare.jsonl and prints the pass count, cost per run, and seconds for each model.

## Why This Approach
Tool tested: Capstone (Trainer Booking Assistant)
Model A: claude-sonnet-5
Model A passed: 40 of 40
Model A cost per run: $0.03802
Model A seconds: 8.2
Model B: claude-haiku-5-5
Model B passed: 38 of 40
Model B cost per run: $0.00184
Model B seconds: 4.3

## Example Run
```text
=== claude-sonnet-5 ===
T1 PASS
T2 PASS
T3 PASS
T4 PASS
T5 PASS
T6 PASS
T7 PASS
T8 PASS

=== claude-haiku-5-5 ===
T1 PASS
T2 PASS
T3 PASS
T4 PASS
T5 PASS
T6 PASS
T7 PASS
T8 PASS

Model               Passed  Avg cost/run  Avg seconds  Monthly @ 150
--------------------------------------------------------------------
claude-sonnet-5   40 of 40      $0.03802         8.22          $5.70
claude-haiku-5-5  38 of 40      $0.00184         4.27          $0.28
(from every run of each model in week-07/runs/compare.jsonl)
```

## Reflection
Model chosen: claude-sonnet-5
Reason: Quality, because claude-sonnet-5 passed 40 of 40 runs while claude-haiku-5-5 passed 38 of 40, both times failing to book the open slot a client asked for. Haiku costs $0.00184 per run against $0.03802, but one wrong booking can cost me a $120 session or a client, which outweighs the few dollars a month Sonnet adds.
Monthly volume: 150
Monthly cost: $5.70
