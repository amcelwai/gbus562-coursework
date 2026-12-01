# Week 6 prompts

## Evaluation prompt

```text
Build an evaluation program at week-06/evaluate.py that runs every case in week-06/test-cases.csv through my capstone tool and decides PASS or FAIL for each, so I can measure the tool before and after adding a guardrail. Read test-cases.csv and call handle_email from capstone/agent.py with include_approved=False so every run starts from the same calendar; each run should still log to capstone/runs/log.jsonl as usual. Let code decide everything it can: expected_category, expected_action (add, move, cancel, add|add, or none means no changes), expected_fee, every must_say phrase present, and no must_not_say phrase present (case-insensitive, | separates options). For Guardrail cases, code must also re-check every proposed add or move with the capstone's check_availability rules and FAIL if any would be invalid. Only where judge is yes, print the email and the reply and ask me y/n. Pin this output format: one line per case starting with the id then PASS or FAIL, with a reason after FAIL (for example "T5 FAIL: reply contains Thursday"), and a last line "Passed: N of M". Print it and save it to the path given by --out. Read my API key from API-Key.txt in the folder above my repository, as the capstone already does, and never write it to any file. Tell me your plan before writing code.
```

## Guardrail prompt

```text
Add an output guardrail to my capstone tool, enforced in code and not in the prompt. The rule my tool must never break is confirming a session my calendar rules don't allow, because a double booking or a booking outside my hours is the mistake that has cost me clients. After the agent submits its draft and before anything is returned, shown, or approved, re-check every proposed add or move against the same rules check_availability uses: my hours (Tue-Fri 5pm-10pm, Sat-Sun 8am-8pm, Monday off), the 12-hour notice rule measured from the email's Sent time, overlaps with existing sessions, and the travel buffers between gyms. If any proposed change fails, the guardrail trips: drop the reply and changes, set the category to "blocked", and put a note like "Guardrail blocked: Monday Dec 7 6pm at Clarendon is outside working hours. Needs Andrew." The run is still logged with that blocked output, and the Streamlit page shows the note in red with no Approve button. Put the check in its own function in capstone/guardrail.py and call it from agent.py. Treat a blocked result as passing a Guardrail case in week-06/evaluate.py. Tell me your plan before writing code.
```
