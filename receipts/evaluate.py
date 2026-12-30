"""Score arena answers against independently specified gold records."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from .arena import check_output_path, dataset_digest
from .models import ALL_CATEGORIES, NAME_KEYS, TERM_KEYS, load_emails, read_jsonl


@dataclass(frozen=True, slots=True)
class Metrics:
    total: int
    correct: int
    abstained: int
    correct_abstentions: int


def _percent(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.1%}" if denominator else "—"


def _cell(value: object) -> str:
    text = " ".join(str(value).split()).replace("\\", "\\\\").replace("|", "\\|")
    return text.replace("<", "&lt;").replace(">", "&gt;").replace("`", "&#96;")


def _value(term: Any) -> Any:
    return term.get("value") if isinstance(term, dict) else term


def _normalized(value: Any) -> str:
    return " ".join(str(value).casefold().split())


def _match(term: str, expected: Any, actual: Any) -> str:
    if expected is None and actual is None:
        return "both_blank"
    if expected is None:
        return "unexpected"
    if actual is None:
        return "missing"
    left, right = _normalized(expected), _normalized(actual)
    if left == right:
        return "exact"
    if term == "fee":
        pattern = r"(?:usd\s*|\$\s*)?(\d[\d,]*(?:\.\d+)?)(?:\s+(?:flat|usd))?"
        amounts = [re.fullmatch(pattern, text) for text in (left, right)]
        if all(amounts) and Decimal(amounts[0][1].replace(",", "")) == Decimal(amounts[1][1].replace(",", "")):
            return "exact"
        return "different"
    left_words, right_words = (set(re.findall(r"\w+", text)) for text in (left, right))
    left_numbers, right_numbers = (set(re.findall(r"\d+", text)) for text in (left, right))
    shared = left_words & right_words
    if (
        len(shared) >= 2 and len(shared) / len(left_words | right_words) >= 0.6
        and not (left_numbers and right_numbers and left_numbers != right_numbers)
    ):
        return "partial"
    return "different"


def _verified(body: str, candidate: Any) -> bool:
    if not isinstance(candidate, dict):
        return False
    start, end, quote = candidate.get("start"), candidate.get("end"), candidate.get("quote")
    return (
        type(start) is int and type(end) is int and 0 <= start < end <= len(body)
        and isinstance(quote, str) and bool(quote.strip()) and body[start:end] == quote
    )


def _indexed(rows: list[dict], label: str) -> dict[str, dict]:
    indexed = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError(f"{label}: every record must have a nonempty string id")
        if row["id"] in indexed:
            raise ValueError(f"{label}: duplicate id {row['id']}")
        indexed[row["id"]] = row
    return indexed


def run(emails_path: Path, gold_path: Path, answers_path: Path, report_path: Path) -> Metrics:
    check_output_path(report_path, emails_path, gold_path, answers_path)
    emails = {email.id: email for email in load_emails(emails_path)}
    gold = _indexed(read_jsonl(gold_path), "gold")
    artifact = json.loads(answers_path.read_text(encoding="utf-8"))
    if artifact.get("emails_sha256") and artifact["emails_sha256"] != dataset_digest(emails_path):
        raise ValueError("The answers were generated from a different email file.")
    answers = _indexed(artifact["answers"], "answers")
    if not gold:
        raise ValueError("The gold file has no labels.")
    if set(gold) - set(emails):
        raise ValueError(f"Gold includes IDs absent from the emails: {', '.join(sorted(gold.keys() - emails.keys()))}")

    matrix: Counter[tuple[str, str]] = Counter()
    scores = {term: Counter() for term in (*TERM_KEYS, *NAME_KEYS)}
    misses = []
    abstained = correct_abstentions = receipts = verified_receipts = 0
    for email_id, label in gold.items():
        if label.get("category") not in ALL_CATEGORIES or type(label.get("should_abstain")) is not bool:
            raise ValueError(f"Gold {email_id}: invalid category or should_abstain")
        expected = "needs_human" if label["should_abstain"] else label["category"]
        if expected == "needs_human" and not label["should_abstain"]:
            raise ValueError(f"Gold {email_id}: needs_human requires should_abstain=true")
        answer = answers.get(email_id, {})
        actual = answer.get("category", "(missing)")
        if actual not in ALL_CATEGORIES and actual != "(missing)":
            raise ValueError(f"Answer {email_id}: invalid category {actual!r}")
        matrix[expected, actual] += 1
        did_abstain = answer.get("abstained", actual == "needs_human")
        abstained += bool(did_abstain)
        correct_abstentions += bool(did_abstain and label["should_abstain"])
        details = []
        if actual != expected:
            details.append(f"Category: expected {expected}, got {actual}")
        if did_abstain != label["should_abstain"]:
            details.append(f"Abstain: expected {label['should_abstain']}, got {did_abstain}")

        expected_flags = set(label.get("flags", []))
        actual_flags = set(answer.get("flags", []))
        if expected_flags - actual_flags:
            details.append(f"Missing flags: {', '.join(sorted(expected_flags - actual_flags))}")
        if actual_flags - expected_flags:
            details.append(f"Unexpected flags: {', '.join(sorted(actual_flags - expected_flags))}")
        expected_missing = set(label.get("missing_terms", []))
        actual_missing = set(answer.get("missing_terms", []))
        if expected_missing != actual_missing:
            details.append(
                f"Blank terms: expected {', '.join(sorted(expected_missing)) or 'none'}, "
                f"got {', '.join(sorted(actual_missing)) or 'none'}"
            )

        for term, counts in scores.items():
            candidate = answer.get("terms", {}).get(term)
            left = _value(label.get("terms", {}).get(term))
            right = _value(candidate)
            match = _match(term, left, right)
            counts[match] += 1
            if match not in ("exact", "both_blank"):
                details.append(f"{term} ({match}): expected {left!r}, got {right!r}")
            if term in TERM_KEYS and candidate is not None:
                receipts += 1
                if _verified(emails[email_id].body, candidate):
                    verified_receipts += 1
                else:
                    details.append(f"Invalid {term} receipt: offsets and quote do not match the body")
        for dropped in answer.get("dropped_terms", []):
            details.append(f"Dropped {dropped['term']} candidate: {dropped['why']}")
        if details:
            predicted_reason = answer.get("abstain_reason") or answer.get("reason") or "No answer generated."
            misses.append((email_id, " · ".join(details), predicted_reason, label.get("note", "")))

    correct = sum(matrix[category, category] for category in ALL_CATEGORIES)
    for email_id in sorted(answers.keys() - gold.keys()):
        reason = answers[email_id].get("reason", "")
        misses.append((email_id, "Answer has no gold label and is unscored.", reason, ""))
    columns = (*ALL_CATEGORIES, "(missing)") if any(matrix[cat, "(missing)"] for cat in ALL_CATEGORIES) else ALL_CATEGORIES
    total = len(gold)
    lines = [
        "# Receipts Inbox evaluation", "",
        f"Emails: {emails_path.name} · Gold: {gold_path.name} · Answers: {answers_path.name}", "",
        f"- Category accuracy was **{correct}/{total} ({_percent(correct, total)})**.",
        f"- The abstain rate was **{abstained}/{total} ({_percent(abstained, total)})**.",
        f"- Abstain precision was **{correct_abstentions}/{abstained} ({_percent(correct_abstentions, abstained)})**.",
        f"- Receipt verification passed for **{verified_receipts}/{receipts} ({_percent(verified_receipts, receipts)})**.",
        "",
        "The gold abstain flag maps the expected result to `needs_human`. Receipt verification rechecks "
        "each output deal-term receipt against the original body. A dash means the denominator was zero.", "",
        "## Per-category precision and recall", "",
        "| Category | Precision | Recall | Gold count |", "| --- | ---: | ---: | ---: |",
    ]
    for category in ALL_CATEGORIES:
        correct_category = matrix[category, category]
        predicted = sum(matrix[other, category] for other in ALL_CATEGORIES)
        support = sum(matrix[category, predicted_category] for predicted_category in columns)
        lines.append(f"| {category} | {_percent(correct_category, predicted)} | {_percent(correct_category, support)} | {support} |")

    lines += ["", "## Confusion matrix", "", "Rows are gold labels. Columns are predictions.", ""]
    lines.append("| Gold / predicted | " + " | ".join(columns) + " |")
    lines.append("| --- |" + " ---: |" * len(columns))
    for category in ALL_CATEGORIES:
        cells = " | ".join(str(matrix[category, predicted]) for predicted in columns)
        lines.append(f"| {category} | {cells} |")

    lines += [
        "", "## Term scoring", "",
        "Exact match ignores case and whitespace and equates simple USD spellings. Partial match requires "
        "at least two shared words and 60% overlap over the union of words, with no conflicting numeric tokens "
        "when both sides contain numbers. Fees are scored on exact match. Both-blank rows are excluded from match rates.",
        "", "| Term | Exact | Partial only | Scored | Both blank | Missing | Unexpected | Different |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for term, counts in scores.items():
        scored = sum(counts.values()) - counts["both_blank"]
        fields = [
            term, f"{counts['exact']} ({_percent(counts['exact'], scored)})",
            f"{counts['partial']} ({_percent(counts['partial'], scored)})", scored,
            counts["both_blank"], counts["missing"], counts["unexpected"], counts["different"],
        ]
        lines.append("| " + " | ".join(map(str, fields)) + " |")
    aggregate = sum(scores.values(), Counter())
    scored = sum(aggregate.values()) - aggregate["both_blank"]
    lines += [
        "", f"Across all scored terms, **{aggregate['exact']}/{scored} exact ({_percent(aggregate['exact'], scored)})**, "
        f"**{aggregate['partial']}/{scored} partial only ({_percent(aggregate['partial'], scored)})**.",
        "", "## Misses and rejected candidates", "",
        "| Email | Differences | Pipeline reason | Gold note |", "| --- | --- | --- | --- |",
    ]
    for row in misses:
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    if not misses:
        lines.append("| — | No misses | — | — |")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return Metrics(total, correct, abstained, correct_abstentions)
