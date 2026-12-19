"""Draft short, deterministic replies and optionally vary their wording."""

import os

from .llm import LLMClient
from .models import Category

QUESTIONS = {
    "fee": "What is the budget for the content?",
    "deliverables": "What content and how many pieces would you like?",
    "timeline": "What posting date or deadline are you aiming for?",
    "usage_rights": "What reuse or ad rights do you need, and for how long?",
    "exclusivity": "Do you need exclusivity, and what scope and duration?",
    "payment_terms": "What payment schedule do you use?",
}
AFFILIATE_FEE_QUESTION = "Is there a flat fee or guaranteed minimum?"
OPENINGS = {
    "paid_deal": ("Thanks for reaching out about the campaign.", "Thanks for sending over the campaign brief."),
    "affiliate": ("Thanks for sharing the affiliate offer.", "I appreciate you thinking of us for the affiliate program."),
}
CLOSINGS = ("Thanks!", "Appreciate your time.")


def draft(
    category: Category, missing: list[str], subject: str, *, client: LLMClient | None = None
) -> tuple[str, str, str]:
    if category in ("scam", "spam", "needs_human"):
        return "", "", "not_applicable"
    # A reply subject stays on one line even for a pasted message.
    subject = " ".join(subject.split())[:180]
    reply_subject = subject if subject.lower().startswith("re:") else f"Re: {subject or 'Your outreach'}"
    if category == "gifted":
        rate = " ".join(os.getenv("RECEIPTS_PAID_RATE", "$500").split())[:40] or "$500"
        body = (
            "Hi, thanks for thinking of us and for the offer. "
            f"Our paid rate starts at {rate}. "
            "If a paid campaign opens up, we'd be happy to hear from you. Thanks!"
        )
        return reply_subject, body, "not_applicable"

    opening_index = closing_index = 0
    polish_status = "disabled"
    if client is not None:
        prompt = (
            "Choose the more natural opening and closing for this draft. "
            "Return JSON with integer fields opening and closing, each 0 or 1. "
            f"Opening options: {OPENINGS[category]}. Closing options: {CLOSINGS}. "
            f"Terms to ask about: {', '.join(missing) or 'none'}."
        )

        def valid(data: dict) -> bool:
            return all(type(data.get(name)) is int and data[name] in (0, 1) for name in ("opening", "closing"))

        polished = client.complete(prompt, valid)
        polish_status = polished.status
        if polished.data is not None:
            opening_index = polished.data["opening"]
            closing_index = polished.data["closing"]

    paragraphs = ["Hi,", OPENINGS[category][opening_index]]
    if missing:
        questions = [
            AFFILIATE_FEE_QUESTION if category == "affiliate" and term == "fee" else QUESTIONS[term]
            for term in missing
        ]
        paragraphs.append("\n".join(f"- {question}" for question in questions))
    else:
        paragraphs.append("The details you shared are enough for us to review the offer.")
    paragraphs.append(CLOSINGS[closing_index])
    return reply_subject, "\n\n".join(paragraphs), polish_status
