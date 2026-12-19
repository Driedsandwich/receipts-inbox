# Design decisions

- **Original body as evidence.** All card receipts use offsets in the unmodified body, with an exclusive end. The verifier repairs incorrect offsets to the first verbatim occurrence when necessary. Sender-domain evidence stays in the sender field.
- **Conservative classification.** Rules supply useful verdicts without a model. A rule-detected scam takes priority and ambiguous offers enter the review queue. The sender heuristic compares domains with the claimed brand and treats public mail as a supporting signal.
- **Small reply surface.** Six negotiable terms drive the list of questions. The optional model can choose an opening and closing from approved phrases. The user can edit the draft before copying it.
- **Offline and reproducible.** The local JSON cache is keyed by model and prompt and written atomically. Each analysis process shares one paced client. A rate-limit response disables LLM use for the rest of the process.
- **Gold independent of predictions.** The eight synthetic gold rows describe the email content and were specified before the sample arena run. The report scores matched IDs, calls out review errors, and recomputes each receipt from the original body. The small fixture covers each category and illustrates one offline miss.
- **One-page UI with a shared analysis pipeline.** CLI, HTTP, and MCP call the same decision function. Browser code uses code-point offsets for receipt colors and keeps edits and timers per email.
