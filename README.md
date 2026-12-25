# Receipts Inbox

**Track 1 · Reply in 5 minutes** · [Demo video (2:28)](https://youtu.be/RHkmmStGWbk)

Receipts Inbox helps a talent manager triage creator outreach and copy a short reply. Each deal term links to a verbatim quote in the original email. The inbox routes uncertain or conflicting offers to a human. For paid and affiliate offers, the draft asks only about blank deal terms. Gifts get a polite reply that states the creator's paid starting rate (a demo default of $500). Emails classified as scam or spam, and messages awaiting review, show no draft. Without a model (including emails pasted in offline mode), the rules alone caught only 2 of the 12 scams in the dev set and labelled 7 as paid deals, which do get a draft (the evaluation report counts 11 and 6, because it expects one of them to go to a human), so check the sender yourself before replying.

## Run it in 3 commands (no API key needed)

Run these from the project folder with Python 3.11 or newer. The repo ships the recorded Gemini answers in `cache/llm/`, so the offline run replays the exact model output.

```sh
python -m receipts arena --offline
python -m receipts eval --offline
python -m receipts serve --offline --answers arena/answers.json
```

Open [the local inbox](http://127.0.0.1:8000). Select an email to start its stopwatch. Hover over a highlight to see the term, or select a term to jump to its quote. Edit the reply before copying it. Copying stops that email's stopwatch. Use **Paste an email** to add a message to the running inbox (offline, a pasted email falls back to the rules; to use the model, set `RECEIPTS_LLM_BASE_URL`, `RECEIPTS_LLM_MODEL` and `RECEIPTS_LLM_API_KEY` below and run the same `serve` command without `--offline`).

## Results

All emails are synthetic. Two sets were scored with the same evaluator:

- **Dev set**, 64 emails: written and labelled by OpenAI Codex. The decision logic was tuned on this set, so its numbers are optimistic.
- **Held-out set**, 24 emails: written and labelled separately by Claude Sonnet, which never saw the code or the dev set. It was scored once, after tuning stopped.

The in-app model is Gemini (`gemini-flash-lite-latest`, free tier) through its OpenAI-compatible endpoint.

| | Rules only (dev) | Rules + Gemini (dev) | Rules + Gemini (held-out) |
| --- | ---: | ---: | ---: |
| Category accuracy ("send to a human" counts as correct where the label says so) | 31/64 (48.4%) | 62/64 (96.9%) | **20/24 (83.3%)** |
| Sent to a human | 23/64 (35.9%) | 7/64 (10.9%) | 7/24 (29.2%) |
| Of those, correctly sent | 3/23 (13.0%) | 6/7 (85.7%) | 3/7 (42.9%) |
| Output deal terms whose quote is in the email word for word | 102/102 (100%) | 184/184 (100%) | 53/53 (100%) |

What the held-out set shows: 20/24 outcomes matched the expected category or review decision. The four misses were unnecessary referrals to the human queue (an affiliate domain that looked like a lookalike, unresolved reuse rights, a forwarded thread, and a request for rates). The model's `check_first` list is too eager. That costs the manager a look, not a wrong reply. Exact matching of deal-term text against the labels is lower on the held-out set (21–50% per term, see the report). The two label writers phrase terms differently, and we have not separated phrasing differences from extraction errors. Category and receipt numbers do not depend on phrasing.

Reports: [dev](arena/eval_report.md) · [held-out](arena/holdout_eval_report.md) · [rules-only baseline](arena/baseline_rules_only/eval_report.md). Answers: [dev](arena/answers.json) · [held-out](arena/holdout_answers.json).

## Pipeline

- Rules classify clear messages and extract terms. The optional model can resolve softer signals and add terms with exact evidence.
- The verifier checks the original body at each reported span. If offsets are wrong, it finds the verbatim quote and repairs them. If the quote is absent, it drops the candidate and records why. If another source (rules or model) found the same term with a verified quote, that one is kept instead. Brand and contact names are optional fields.
- Deterministic scam markers take priority, and a confident model verdict of scam is also kept: an email flagged as a scam gets no reply draft and stays in the inbox with its reason, which is the safe side. Other conflicts between paid, gift and scam go to review, as do model confidence below 0.6, a non-empty `check_first` list from the model (two budgets, a fee promised but not stated, a sender that does not match the brand, an unclear payer), and inconclusive rules without a model verdict.
- Templates ask about blank deal terms and keep the draft local and copy-only. The gifted template uses the demo starting rate of **$500**, configurable with `RECEIPTS_PAID_RATE`. Affiliate outreach asks about a flat fee or guaranteed minimum when one is absent.
- Evaluation uses the separate gold file to measure accuracy, abstention, category precision and recall, term matches, and exact receipt alignment. The report includes the confusion matrix and details every disagreement.

## Your data

For `arena` and `eval`, the defaults are `data/emails.jsonl` and `data/gold.jsonl`. Both accept `--emails`, `--gold`, and `--answers`. Evaluation also accepts `--report`. Arena records the supplied gold filename as provenance. It bases each verdict on the email and its available analysis sources. Evaluation reads the gold labels and email bodies alongside the answers.

Email rows have an `id`, `body`, and optional `from_name`, `from_email`, `subject`, and `received_at`. Gold rows have an `id`, `category`, `should_abstain`, `flags`, `terms`, `missing_terms`, and `note`. Use the same unique ID across the two JSONL files. `should_abstain: true` maps the expected output to `needs_human`.

Run `python -m receipts serve --offline --emails data/emails.jsonl --answers arena/answers.json` to view a custom dataset with its precomputed answers. The default server uses the local full dataset if present and otherwise the bundled sample. Pasted emails and reply edits live in memory.

## Optional language model

Use the following environment variables to configure the chat-completions endpoint.

| Variable | Value |
| --- | --- |
| `RECEIPTS_LLM_BASE_URL` | A compatible base such as `https://completion-gateway.example/v1`, or the full `/chat/completions` endpoint |
| `RECEIPTS_LLM_MODEL` | Model identifier on that endpoint |
| `RECEIPTS_LLM_API_KEY` | Bearer key, read from the environment |
| `RECEIPTS_LLM_MIN_INTERVAL` | Minimum seconds between request starts, default `4` |
| `RECEIPTS_FREEMAIL_DOMAINS` | Optional comma-separated public mail domains used as supporting sender signals |

Live mode sends the email to the configured endpoint. It requests a JSON object where supported and retries once to repair malformed output. Each HTTP request has a 60-second timeout. On HTTP 429 the client waits once (`RECEIPTS_LLM_429_WAIT`, default 65 seconds) for a per-minute window, then retries; a second 429 switches the rest of the run to rules-only. `arena/answers.json` records the cutoff and each row's LLM status.

Validated model responses are stored as JSON under `cache/llm/` by default. `--offline` reads matching entries with the same model name and uses rules on a cache miss. The model name that wrote the cache is stored in `cache/llm/MODEL`, so an offline replay needs no key and no environment variables. The repo ships the cache from the recorded Gemini run, so `--offline` reproduces it exactly. Emails that are not in the cache, such as a pasted email, fall back to rules. `--polish` lets the model choose from approved openings and closings around the same deterministic questions.

## Local API

- `GET /api/emails` returns `{"emails": [...]}` with inbox summaries.
- `GET /api/answer/<id>` returns `{"email": {...}, "answer": {...}}`.
- `POST /api/analyze` takes an email object with a required `body`, assigns an ID, and returns the same detail shape.

Receipt offsets count Unicode code points in `email.body`, starting at zero with an exclusive end. The browser uses those offsets, including when a body contains emoji. The inbox listens on loopback by default.

## MCP over stdio

Add an entry like the following to a client that accepts an `mcpServers` object. Replace the working directory with the project folder.

```json
{
  "mcpServers": {
    "receipts": {
      "command": "python",
      "args": ["-m", "receipts", "mcp", "--offline"],
      "cwd": "/absolute/path/to/receipts-inbox"
    }
  }
}
```

If the client lacks a working-directory setting, install the package in the Python environment that the client launches. The server exposes `triage_email`, `extract_terms`, and `draft_reply`. Each tool accepts `body` plus optional email metadata and returns JSON as MCP text content.

## Tests

```sh
python -m pytest -q
```

Use an environment with pytest available. The suite clears ambient model configuration and mocks HTTP. It exercises cache-only runs, JSON repair, pacing, the 429 wait and cutoff, receipt offsets, abstention, reply questions, the API handlers, MCP, and the sample evaluation. Runtime uses only the Python standard library.

## Demo video

`video/make_video.py` records the video by driving the running app: `video/build_assets.py` fills the slides with the numbers from the evaluation reports, Playwright drives the local inbox at 1280×800, macOS `say` reads `video/scenes.json`, and ffmpeg lays each narration clip at the start of its scene. The model answers come from the shipped cache; only the pasted email in the demo is a live Gemini call.

## How this was built

Built during OVO Hack 48 with AI agents. Claude Code wrote the spec, ran the tests and the evaluation, and fixed the misses. OpenAI Codex wrote most of the code and the dev set. Claude Sonnet wrote the held-out set separately. Gemini is the in-app model. No code from before the hackathon was reused.

