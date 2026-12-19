# Receipts Inbox — build spec (OVO Hack 48, Track 1 "Reply in 5 minutes")

## Problem
Creators get hundreds of brand emails. Some are real paid deals, some are product-only gifts dressed up as "collabs",
some are affiliate offers, some are spam, some are scams. Good deals go cold if nobody answers fast.
A talent manager needs, for each email: what kind of offer it is, the deal terms, and a reply that can go out in under 5 minutes.

## What makes this different (must be visible in code, UI and README)
1. **Receipts.** Every extracted deal term carries the exact quote from the email that supports it, with character offsets.
   A term whose quote is not a verbatim substring of the email is rejected and left blank. No quote, no term.
2. **Abstain.** If confidence is low or signals conflict, the system does not answer. It routes the email to a human with the reason.
3. **Ask only for the blanks.** The reply draft asks the brand only for the terms that are still blank (for paid/affiliate deals),
   so the reply is short and specific. Gifts get a polite "our paid rate starts at" reply; scams get no reply.
4. **Honest error analysis.** An evaluation script compares answers against gold labels written independently, and prints a
   confusion matrix plus a table of every miss with the reason.

## Categories (exactly these strings)
- `paid_deal` — brand offers money for content.
- `gifted` — product only, no money (including "collab"/"partnership" wording with no fee = disguised gift; set flag `disguised_gift`).
- `affiliate` — commission / code / revenue share only.
- `spam` — newsletters, mass outreach, irrelevant.
- `scam` — asks for fees, shipping payment, crypto, Telegram/WhatsApp moves, credential "verification", lookalike domains.
- `needs_human` — only produced by the abstain step, never by the classifier directly.

## Deal terms (the "card"; each is `{ "value": ..., "quote": "...", "start": int, "end": int }` or `null`)
- `fee` (value: number in USD, or text like "$1,500 flat")
- `deliverables` (e.g. "1 TikTok + 2 IG stories")
- `timeline` (post date / deadline)
- `usage_rights` (duration/scope of brand reuse, whitelisting / Spark Ads)
- `exclusivity`
- `payment_terms` (e.g. Net 30)
- `brand_name`, `contact_name` (plain strings, quote optional)

## Flags (list of strings)
`disguised_gift`, `perpetual_usage`, `unpaid_whitelisting`, `broad_exclusivity`, `slow_payment` (Net 60+),
`upfront_fee`, `off_platform_move`, `lookalike_domain`, `credential_request`, `urgency_pressure`.

## Pipeline
1. `rules.py` — deterministic signals: regex for money amounts, Net terms, usage-rights wording, exclusivity wording,
   scam markers (fees, crypto, Telegram/WhatsApp, "verify your account", free-mail or lookalike sender domains),
   each returning quote + offsets. Pure Python, no network.
2. `llm.py` — optional LLM layer using an **OpenAI-compatible chat completions endpoint** configured by env vars
   `RECEIPTS_LLM_BASE_URL`, `RECEIPTS_LLM_MODEL`, `RECEIPTS_LLM_API_KEY` (read the key from env only, never log it).
   Asks for JSON: category, confidence 0–1, terms with verbatim quotes, flags, one-line reason.
   Uses only the Python standard library (`urllib`), 60 s timeout, one JSON-repair retry.
   **Disk cache** keyed by sha256(model + prompt) under `cache/llm/` as JSON files, committed to the repo,
   so the project runs with no key (`--offline` uses cache only; a cache miss falls back to rules-only).
3. `verify.py` — receipt check: for every term from rules or LLM, confirm `email_text[start:end] == quote`
   (if offsets are wrong but the quote is found verbatim, repair offsets; if not found, drop the term and record why).
4. `decide.py` — merge rules + LLM. Scam markers from rules always win. Abstain → `needs_human` when:
   LLM confidence < 0.6, or rules and LLM disagree on paid vs gifted vs scam, or LLM unavailable and rules are inconclusive.
5. `reply.py` — deterministic reply templates per category; for paid/affiliate, list only the missing terms as questions.
   Max ~120 words. Never auto-send. Optional LLM polish behind a flag, still must keep the same questions.
6. `arena.py` — runs the pipeline over `data/emails.jsonl` and writes `arena/answers.json`.
7. `evaluate.py` — compares `arena/answers.json` with `data/gold.jsonl`; writes `arena/eval_report.md`
   (accuracy, per-category precision/recall, confusion matrix, abstain rate and abstain precision,
   term-level exact/partial match, receipt verification rate, and a table of every miss with the reason).
8. `server.py` — stdlib `http.server` serving `ui/index.html` and a JSON API (`/api/emails`, `/api/answer/<id>`, `/api/analyze` POST for a pasted email).
9. `mcp_server.py` — minimal MCP server over stdio (JSON-RPC 2.0, hand-written, no deps) exposing tools
   `triage_email`, `extract_terms`, `draft_reply`. Document how to add it to an MCP client.

## Data format
`data/emails.jsonl` — one object per line:
`{"id": "E001", "from_name": "...", "from_email": "...", "subject": "...", "received_at": "2026-12-15T10:20:00Z", "body": "..."}`
All names, brands, domains and addresses are made up (use `.example` domains or obviously fictional brands). No real people.

`data/gold.jsonl` — `{"id": "E001", "category": "...", "should_abstain": bool, "flags": [...], "terms": {"fee": "...", ...}, "missing_terms": [...], "note": "why"}`

## answers.json shape
```
{ "schema_version": "1.0", "track": "reply-in-5-minutes", "generated_at": "...", "model": "...",
  "answers": [ { "id": "E001", "category": "...", "confidence": 0.0, "abstained": false, "abstain_reason": null,
                 "terms": {...with quotes and offsets...}, "dropped_terms": [ {"term": "...", "why": "..."} ],
                 "flags": [...], "missing_terms": [...], "reply_subject": "...", "reply_body": "...",
                 "reason": "...", "source": {"rules": true, "llm": true, "cache_hit": true}, "latency_ms": 0 } ] }
```

## UI (single file `ui/index.html`, no build step, no external CDN)
Three columns: inbox list (category chip, flags, fee) → selected email with **highlighted receipt spans** colored by term
and hover showing which term → card of terms (blank terms shown as "asked in reply") + reply draft (editable) + "Copy reply" button.
Top bar: counts per category, abstain queue count, and "time to reply" stopwatch per email. A "Paste an email" box calls `/api/analyze`.
Clean, high-contrast, not default-looking. Light theme. Must work at 1280×800 for screen recording.

## Engineering rules
- Python 3.11+, standard library only for runtime; `pytest` for tests (tests run without network).
- `python -m receipts arena`, `python -m receipts eval`, `python -m receipts serve`, `python -m receipts mcp` via `receipts/__main__.py`.
- README "Run it in 3 commands". Code is readable, typed, small functions, docstrings on modules.
- No real personal data, no private messages, no real emails or phone numbers anywhere.
