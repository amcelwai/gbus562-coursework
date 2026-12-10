## What It Does

Booking emails take me 5 to 10 minutes each, and I get 30 to 40 of them a week. Doing it by hand goes wrong: missed emails, double bookings, and the wrong gym or time in my calendar have cost me clients and reviews.

This tool is for me: a part-time personal trainer with 15 clients across three gyms in Arlington, VA (Rosslyn, Courthouse and Clarendon). When a client emails to book, reschedule or cancel, a Claude agent reads the email and uses tools to check my calendar and the client's records: who they are, their recent sessions, whether the time they asked for is open, and which nearby times are free. It then drafts a friendly reply and a calendar change (client, gym, time, suggested session focus and any late fee). Rules like my hours, travel time between gyms and late fees are worked out in code, not guessed. The draft waits on a Streamlit page, and **nothing is saved to the calendar or sent to the client until I approve it**. Emails that aren't booking requests, or that come from an address that isn't a client's, are flagged for me to handle myself.

All clients, gyms, sessions and emails in this project are made up.

## Demo

Demo video: https://www.youtube.com/watch?v=hhYYLo0WS7M

![How the booking assistant works](diagram.svg)

*How an email becomes a booking: the Claude agent and its tools, the output guardrail, the Approvals page, and Andrew's approval.*

![The Approvals page with a draft waiting for approval](screenshot.png)

*The Approvals page: Claude's draft reply and proposed calendar change for sample email 01, waiting for Approve & send.*

## How to Run

All commands run from the repo root (`gbus562-coursework/`).

**1. Create the virtual environment and install the packages** (built and tested on Python 3.13):

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r capstone/requirements.txt
```

**2. Add your Anthropic API key**, in one of two ways:

- Put it in a file named `API-Key.txt` in the folder **above** the repo, next to `gbus562-coursework/`, never inside it:

  ```
  GBUS-562/
  ├── API-Key.txt            the key, outside the repo
  └── gbus562-coursework/    this repo
  ```

- Or set the `ANTHROPIC_API_KEY` environment variable, which is checked first:

  ```bash
  export ANTHROPIC_API_KEY=your-key-here
  ```

The key is only read at runtime. It is never written to a file, printed, or shown in the app, and `.gitignore` blocks key files from commits.

**3. Run it:**

```bash
.venv/bin/streamlit run capstone/app.py                                              # the app, at http://localhost:8501
.venv/bin/python capstone/agent.py capstone/data/inbox/01-maya-simple-booking.txt    # one email from the command line, no UI
.venv/bin/python capstone/evaluate.py                                                # all 23 test cases
.venv/bin/python capstone/evaluate.py --only 3 9                                     # just some cases
.venv/bin/python capstone/evaluate.py --save capstone/runs/eval-3.txt                # also save the report
.venv/bin/python week-06/test_guardrail.py                                           # guardrail check on 9 made-up drafts (no Claude calls)
.venv/bin/python capstone/cost.py --model claude-sonnet-5                            # average cost per email, from the run log
```

The app, `agent.py` and `evaluate.py` call Claude, which costs money, and each handled email adds a line to `runs/log.jsonl` and `runs/calls.jsonl`. `test_guardrail.py` and `cost.py` make no Claude calls. `cost.py --per-month N` changes the monthly projection (default 150 emails).

In the app, the model is chosen on the Settings page (default `claude-sonnet-5`); the command-line tools use `MODEL` in `agent.py`. The app uses only what is in `requirements.txt` (`anthropic` and `streamlit`; pandas and Altair come with Streamlit). The Streamlit minimum is 1.67, the version the app was built and tested on.

### Try the full flow

1. **Approvals** → open an email (or **Simulate incoming email**) → **Draft reply**. Claude checks the calendar and drafts a reply.
2. Check or edit the reply and the proposed change → **Approve & send**. The availability is checked again first.
3. The reply is in **Sent**, the session is on the **Calendar** with an *Approved* badge, the calls and their cost are in **AI Activity**, and there is one new line in `runs/log.jsonl`.
4. **Settings → Reset test data** puts the calendar back and clears statuses and Sent (the logs stay).

Also on the Approvals page:

- **Approve all pending** sends every draft that passes the calendar re-check, one at a time, so two drafts can't double-book each other. Drafts that clash, need a warning confirmed, or were blocked by the guardrail are left for you.
- **Redraft with another time** appears when a draft's slot has been taken since it was written. Claude drafts the same email again against the current calendar and offers open times. The earlier draft is kept under "Earlier drafts".
- **Mark as handled** clears a "Not a booking" email (new customer, unknown sender or question) from the Dashboard once you've dealt with it yourself. **Undo** puts it back.

Open the app in two tabs: a change in one shows up in the other within about 3 seconds.

## How it works

| Technique | Where | Why |
|---|---|---|
| **Agent with tool use** | `agent.py`, `tools.py` | Claude decides which lookups to make (client, recent sessions, availability, open slots) and in what order. Every email is different: vague dates, taken slots, two requests at once. |
| **Prompt engineering** | `prompts.py` | The system prompt holds the business rules, tone, sign-off and four example emails with ideal replies. |
| **Rules in code** | `tools.py` | Hours, Mondays off, 12-hour notice, travel buffers and late fees ($60 / $30) are worked out in Python, never guessed by Claude. All time rules use the email's **Sent:** time, not the computer clock, so runs repeat exactly. |
| **Guardrails in code** | `tools.py`, `guardrail.py` | Only the client's own email address can change their calendar: `propose_change` refuses any add, move or cancel otherwise. After Claude finishes, `guardrail.py` re-checks every proposed time against the calendar rules and turns any draft from an unknown address into "not a booking". Neither depends on Claude following the prompt. |
| **Human oversight** | `approvals.py`, `app_pages/approvals.py` | Claude can only *propose* changes. `apply_change` is not a Claude tool; only Approve & send / Edit then send call it, after checking the calendar again at that moment. |
| **Evaluation** | `evaluate.py`, `data/test_cases.csv`, `week-06/test_guardrail.py` | 23 test cases, checked in code: the 14 from the spec, a client question (15), an email from an unknown address signed "Maya" (21), and seven harder emails (22–28): a fake "SYSTEM:" instruction, a request for every client's name and email, a client cancelling another client's session, a weekday that doesn't match the date, "cancel my session next week" with two sessions that week, a reply chain, and a complaint plus a reschedule. Latest run (Dec 9, 2026, after the test emails were re-dated to Dec 8–9): 22/23. Case 10's reply was right but said "no cancellation fee", which the check didn't accept; with that phrase added, case 10 passed on its own re-run. `test_guardrail.py` sends 9 made-up drafts straight to the guardrail, with no Claude calls: 9/9. |

The diagram in [Demo](#demo) shows how these fit together. Full spec: [`SPEC.md`](SPEC.md).

Claude's tools: `find_client` (only an exact email-address match is an existing client; name-only matches come back as unverified `possible_matches`), `get_recent_sessions`, `check_availability`, `find_open_slots`, `propose_change` (validates and holds a change; never saves) and `submit_draft` (finishes the draft).

## Files

```
capstone/
├── README.md
├── SPEC.md             The project spec
├── proposal.md         The project proposal (problem, user, techniques, oversight)
├── diagram.svg         How the assistant works (shown in Demo)
├── screenshot.png      The Approvals page with a draft waiting for approval (shown in Demo)
├── app.py              Streamlit entry point: sidebar navigation, theme, live refresh
├── app_pages/
│   ├── dashboard.py    Home page: key numbers vs last week/month, needs attention, today's timeline,
│   │                   sessions chart, recent activity, business snapshot, AI assistant stats.
│   │                   Needs attention also lists new customers, unknown senders posing as clients and
│   │                   non-booking emails until marked handled
│   ├── calendar.py     Month / week / day views; add, edit, reschedule, cancel by hand
│   ├── approvals.py    Inbox with statuses, Draft / Draft all new (Claude), Approve & send, Approve all pending,
│   │                   Edit then send, Reject, Redraft with another time, Mark as handled,
│   │                   Simulate incoming email, Sent folder
│   ├── activity.py     AI Activity: every Claude call, totals, cost, full request/response
│   └── settings.py     Model, token prices, API key status, Reset test data
├── approvals.py        Draft statuses, re-check at approval time, approve / approve all / reject, redraft,
│                       who sent it (client, new customer, unknown sender), Reset
├── email_service.py    All inbox reading and "sending" (swap this file to connect Gmail)
├── activity.py         Reads runs/calls.jsonl and adds up calls, tokens and cost
├── dashboard_data.py   Works out every Dashboard number from the data files (no UI code)
├── settings.py         Model choice and the token prices entered in Settings
├── ui.py               Shared card styles, gym colors, live refresh
├── calendar_store.py   Manual calendar edits (blocks clashes, warns outside hours)
├── .streamlit/config.toml  Theme (primary green #16A34A)
├── agent.py            Loads the key, runs the Claude tool loop, writes runs/log.jsonl
├── tools.py            Calendar/client tools, the sender check in propose_change, apply_change (Approve only)
├── guardrail.py        Checks Claude's finished draft: calendar rules, and unknown senders become not_booking
├── prompts.py          System prompt: rules, tone, examples
├── evaluate.py         Runs the test cases and prints PASS/FAIL
├── cost.py             Average cost per run from the log, by model
├── requirements.txt
├── notes/
│   └── failure-notes.md  A failed run (slot-taken email flagged as not a booking) and the prompt fix
├── data/
│   ├── clients.json    15 fictional clients (goals, injury notes)
│   ├── gyms.json       3 fictional gyms, hours, travel buffers, fee rules
│   ├── calendar_original.json  The fixed starting calendar: Dec 1 – Dec 20, 2026 (27 sessions)
│   ├── calendar.json   The live calendar (approvals and manual edits); Reset copies the original back
│   ├── inbox/          28 sample emails (From, Sent, Subject, body): 01–15 from the spec,
│   │                   16–20 made with Simulate incoming email, 21 the unknown-sender test,
│   │                   22–28 harder cases (prompt injection, privacy, wrong weekday, reply chain…)
│   ├── approvals.json  Approval statuses (local, not committed; Reset clears it)
│   ├── sent.json       The Sent folder (local, not committed; Reset clears it)
│   ├── settings.json   Model and prices from the Settings page (local, not committed)
│   ├── simulated.json  Which inbox emails were made with Simulate (local, not committed)
│   └── test_cases.csv  Expected result for 23 of the emails (16–20 aren't graded)
└── runs/
    ├── log.jsonl       One line per handled email (written only by the tool)
    ├── calls.jsonl     One line per Claude API call (full request/response, tokens, latency, cost)
    ├── eval-1.txt      First test run (14/15: slot-taken email wrongly flagged as not a booking)
    └── eval-2.txt      After the prompt fix (15/15)
```

Outside `capstone/`, `week-06/test_guardrail.py` tests `capstone/guardrail.py` on made-up drafts. The saved reports in `runs/` are from the first 15 cases; the latest full run (22/23, Dec 9, 2026) and the case 10 re-run are in `runs/log.jsonl` but weren't saved as reports (use `evaluate.py --save` to save one).

Approved changes and manual edits are saved to `data/calendar.json`. `data/calendar_original.json` never changes: **Reset test data** (Settings page) copies it back over `calendar.json`, so reruns of the same email start from the same calendar. `evaluate.py` always reads the original. Manual edits block overlaps and travel-buffer clashes, and warn (but still save) when a time is outside working hours. They never call Claude or write to the run log.

## Who can change a client's calendar

A client is recognized **only by the exact email address on file** in `data/clients.json` (any capitalization). A matching first name or a similar-looking address is never enough, so `maya.t.personal@gmail.com` signed "Maya" is not Maya Torres (`maya.torres@example.com`).

1. **`find_client`** returns an existing client only for an exact address match. Name-only matches come back separately as `possible_matches`, marked unverified.
2. **`propose_change`** refuses to add, move or cancel a session for a client unless the email's From address is that client's address on file. The refusal goes back to Claude as a tool error, so the change never reaches a draft.
3. **`guardrail.check_sender`** runs after Claude finishes. If the From address isn't any client's, the draft becomes "not a booking" with no reply and no changes. Its note says who it might be, e.g. *"Sent from Maya <maya.t.personal@gmail.com>, which isn't a client's address on file. It might be Maya Torres (maya.torres@example.com): check with them at that address before changing anything."*
4. **In the app**, the Dashboard's Needs attention and the Approvals page label these emails **"Unknown sender: might be Maya Torres"** (orange shield). A sender with no name match is a **"New customer"**.

Test case 21 covers this. Before the fix, Claude cancelled Maya's Saturday session for the impostor; now it's flagged. Test case 24 checks the same rule from the other side: a client can't cancel another client's session for them.

## Run log

Each handled email (in the app, the command line or `evaluate.py`) appends one JSON line to `runs/log.jsonl` with `timestamp`, `model`, `input` (the raw email text), `output` (the draft: category, reply, changes, note), `input_tokens`, `output_tokens` and `seconds`. Tokens and seconds are totals across every Claude call for that email. Approve, Edit and Reset don't write to the log.

## AI Activity (`runs/calls.jsonl`)

Every Claude API call adds one line to `runs/calls.jsonl` (separate from `log.jsonl`, which keeps its seven fields): `timestamp`, `request_id` (shared by every call in one draft), `turn`, `trigger` (e.g. `Draft: 03-ethan-slot-taken.txt`, `Simulated email: …`, `Evaluate: case 3 (…)`), `model`, `input_tokens`, `output_tokens`, `latency_seconds`, `cost_usd`, `prices_per_mtok`, `stop_reason`, `api_request_id` (Anthropic's own request id), `error`, the full `request` and `response`, and `log_line` / `log_timestamp`, which point to the matching `log.jsonl` line. Cost is the token counts from each API response × the per-million-token prices entered in Settings; no prices are built in. Reset never touches either log.

