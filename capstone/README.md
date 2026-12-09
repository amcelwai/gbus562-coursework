# Capstone: Trainer Booking Assistant

A tool for a part-time personal trainer in Arlington, VA who books clients by email at three gyms (Rosslyn, Courthouse, Clarendon). It reads a client's email asking to book, reschedule or cancel, checks the calendar and client records, and drafts **a friendly reply** and **a calendar change** (client, gym, time, suggested session focus, any late fee). The draft appears on a Streamlit page. **Nothing is saved until the trainer clicks Approve.** Emails that aren't booking requests (new-client inquiries, questions) are flagged "Not a booking, handle yourself", with no draft. So are emails from an address that isn't a client's address on file, even when they're signed with a client's name: those are labeled "Unknown sender: might be Maya Torres" so the trainer can check.

Full spec: [`SPEC.md`](SPEC.md). All clients, gyms, sessions and emails are made up.

## How it works

| Technique | Where | Why |
|---|---|---|
| **Agent with tool use** | `agent.py`, `tools.py` | Claude decides which lookups to make (client, recent sessions, availability, open slots) and in what order. Every email is different: vague dates, taken slots, two requests at once. |
| **Prompt engineering** | `prompts.py` | The system prompt holds the business rules, tone, sign-off and four example emails with ideal replies. |
| **Rules in code** | `tools.py` | Hours, Mondays off, 12-hour notice, travel buffers and late fees ($60 / $30) are worked out in Python, never guessed by Claude. All time rules use the email's **Sent:** time, not the computer clock, so runs repeat exactly. |
| **Guardrails in code** | `tools.py`, `guardrail.py` | Only the client's own email address can change their calendar: `propose_change` refuses any add, move or cancel otherwise. After Claude finishes, `guardrail.py` re-checks every proposed time against the calendar rules and turns any draft from an unknown address into "not a booking". Neither depends on Claude following the prompt. |
| **Human oversight** | `approvals.py`, `app_pages/approvals.py` | Claude can only *propose* changes. `apply_change` is not a Claude tool; only Approve & send / Edit then send call it, after checking the calendar again at that moment. |
| **Evaluation** | `evaluate.py`, `data/test_cases.csv` | 16 test cases, checked in code: the 14 from the spec, a client question (15), and an email from an unknown address signed "Maya" asking to cancel (21). Latest run: 16/16. |

Claude's tools: `find_client` (only an exact email-address match is an existing client; name-only matches come back as unverified `possible_matches`), `get_recent_sessions`, `check_availability`, `find_open_slots`, `propose_change` (validates and holds a change; never saves) and `submit_draft` (finishes the draft).

## Files

```
capstone/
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
├── data/
│   ├── clients.json    15 fictional clients (goals, injury notes)
│   ├── gyms.json       3 fictional gyms, hours, travel buffers, fee rules
│   ├── calendar_original.json  The fixed starting calendar: Nov 24 – Dec 13, 2026 (26 sessions)
│   ├── calendar.json   The live calendar (approvals and manual edits); Reset copies the original back
│   ├── inbox/          01–15 sample emails from the spec, 16–20 made with Simulate incoming email,
│   │                   21 the unknown-sender test (From, Sent, Subject, body)
│   ├── approvals.json  Approval statuses (local, not committed; Reset clears it)
│   ├── sent.json       The Sent folder (local, not committed; Reset clears it)
│   ├── settings.json   Model and prices from the Settings page (local, not committed)
│   └── test_cases.csv  Expected result for each sample email
└── runs/
    ├── log.jsonl       One line per handled email (written only by the tool)
    ├── calls.jsonl     One line per Claude API call (full request/response, tokens, latency, cost)
    ├── eval-1.txt      First test run (14/15: slot-taken email wrongly flagged as not a booking)
    └── eval-2.txt      After the prompt fix (15/15)
```

Approved changes and manual edits are saved to `data/calendar.json`. `data/calendar_original.json` never changes: **Reset test data** (Settings page) copies it back over `calendar.json`, so reruns of the same email start from the same calendar. `evaluate.py` always reads the original. Manual edits block overlaps and travel-buffer clashes, and warn (but still save) when a time is outside working hours. They never call Claude or write to the run log.

## Who can change a client's calendar

A client is recognized **only by the exact email address on file** in `data/clients.json` (any capitalization). A matching first name or a similar-looking address is never enough, so `maya.t.personal@gmail.com` signed "Maya" is not Maya Torres (`maya.torres@example.com`).

1. **`find_client`** returns an existing client only for an exact address match. Name-only matches come back separately as `possible_matches`, marked unverified.
2. **`propose_change`** refuses to add, move or cancel a session for a client unless the email's From address is that client's address on file. The refusal goes back to Claude as a tool error, so the change never reaches a draft.
3. **`guardrail.check_sender`** runs after Claude finishes. If the From address isn't any client's, the draft becomes "not a booking" with no reply and no changes. Its note says who it might be, e.g. *"Sent from Maya <maya.t.personal@gmail.com>, which isn't a client's address on file. It might be Maya Torres (maya.torres@example.com): check with them at that address before changing anything."*
4. **In the app**, the Dashboard's Needs attention and the Approvals page label these emails **"Unknown sender: might be Maya Torres"** (orange shield). A sender with no name match is a **"New customer"**.

Test case 21 covers this. Before the fix, Claude cancelled Maya's Saturday session for the impostor; now it's flagged.

## Run it

From the repo root (`gbus562-coursework/`):

```bash
.venv/bin/pip install -r capstone/requirements.txt
.venv/bin/streamlit run capstone/app.py                     # the app (opens on the Dashboard)
.venv/bin/python capstone/agent.py capstone/data/inbox/01-maya-simple-booking.txt   # one email, no UI
.venv/bin/python capstone/evaluate.py                       # all test cases
.venv/bin/python capstone/evaluate.py --only 3 9            # just some
.venv/bin/python capstone/cost.py --model claude-sonnet-5   # average cost per run
```

The API key is read from the `ANTHROPIC_API_KEY` environment variable, or from `API-Key.txt` in the folder above the repo. It is never written to any file. In the app the model is chosen on the Settings page (default `claude-sonnet-5`); the command-line tools use `MODEL` in `agent.py`.

No packages were added for the app: it uses only what is in `requirements.txt` (`anthropic` and `streamlit`; pandas comes with Streamlit). The Streamlit minimum is now 1.67, the version the app was built and tested on.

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

## Run log

Each handled email (in the app, the command line or `evaluate.py`) appends one JSON line to `runs/log.jsonl` with `timestamp`, `model`, `input` (the raw email text), `output` (the draft: category, reply, changes, note), `input_tokens`, `output_tokens` and `seconds`. Tokens and seconds are totals across every Claude call for that email. Approve, Edit and Reset don't write to the log.

## AI Activity (`runs/calls.jsonl`)

Every Claude API call adds one line to `runs/calls.jsonl` (separate from `log.jsonl`, which keeps its seven fields): `timestamp`, `request_id` (shared by every call in one draft), `turn`, `trigger` (e.g. `Draft: 03-ethan-slot-taken.txt`, `Simulated email: …`, `Evaluate: case 3 (…)`), `model`, `input_tokens`, `output_tokens`, `latency_seconds`, `cost_usd`, `prices_per_mtok`, `stop_reason`, `api_request_id` (Anthropic's own request id), `error`, the full `request` and `response`, and `log_line` / `log_timestamp`, which point to the matching `log.jsonl` line. Cost is the token counts from each API response × the per-million-token prices entered in Settings; no prices are built in. Reset never touches either log.

