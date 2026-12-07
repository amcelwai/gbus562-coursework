# Week 07

A model comparison for my capstone Trainer Booking Assistant. It runs my Week 6 test cases on claude-sonnet-5 and claude-haiku-5-5, checks every result in code, and compares the models on pass count, cost per run, and monthly cost.

## What's here

- `compare.py`: runs every case in `week-06/test-cases.csv` through the capstone's `handle_email` on each model, decides PASS or FAIL with `check_case` from `week-06/evaluate.py`, appends one line per case to `runs/compare.jsonl`, and prints a summary table.
- `prices.csv`: input and output prices per million tokens for each model.
- `runs/`: the run log (`compare.jsonl`) and the saved output of each run (`compare-1.txt` to `compare-4.txt`).
- `writeup.md`: results and the model I chose.
- `prompts.md`: the prompt used to build `compare.py`.
- `orders.py`, `ridgeway-compare.py`, `ridgeway/`, `runs/ridgeway-compare.jsonl`: a warm-up exercise that reads restaurant supply orders and compares the same two models on Ridgeway Restaurant Supply's test orders.

## Run it

From the repo root:

```
.venv/bin/python week-07/compare.py --models claude-sonnet-5 claude-haiku-5-5 --out week-07/runs/compare-5.txt
```

`--volume` sets requests a month for the monthly cost (default 150). The API key is read from `API-Key.txt` in the folder above the repository and is never written to a file.
