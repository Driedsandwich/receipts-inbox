"""Exercise rule decisions, receipt verification and missing-term replies."""

import pytest

from receipts.decide import analyze
from receipts.llm import LLMClient
from receipts.models import Email, TERM_KEYS, load_emails
from receipts.reply import QUESTIONS
from receipts.rules import classify
from receipts.verify import verify_terms

SAMPLE_CATEGORIES = {
    "E001": "paid_deal",
    "E002": "gifted",
    "E003": "affiliate",
    "E004": "spam",
    "E005": "scam",
    "E006": "scam",
    "E007": "needs_human",
    "E008": "needs_human",
}


@pytest.mark.parametrize("email_id,category", SAMPLE_CATEGORIES.items())
def test_sample_rules(tmp_path, sample_emails, email_id, category):
    email = next(email for email in load_emails(sample_emails) if email.id == email_id)
    answer = analyze(email, LLMClient(offline=True, cache_dir=tmp_path))
    assert answer["category"] == category
    assert answer["abstained"] == (category == "needs_human")
    assert bool(answer["abstain_reason"]) == answer["abstained"]
    assert answer["source"]["llm_status"] == "offline_cache_miss"
    for key in TERM_KEYS:
        receipt = answer["terms"][key]
        if receipt:
            assert email.body[receipt["start"]:receipt["end"]] == receipt["quote"]
    assert len(answer["reply_body"].split()) <= 120
    if category in {"spam", "scam", "needs_human"}:
        assert answer["reply_body"] == answer["reply_subject"] == ""


def test_sample_exact_terms_and_reply(tmp_path, sample_emails, monkeypatch):
    monkeypatch.setenv("RECEIPTS_PAID_RATE", "$600")
    client = LLMClient(offline=True, cache_dir=tmp_path)
    paid, gifted, affiliate, _, fee_scam, login_scam, *_ = [
        analyze(email, client) for email in load_emails(sample_emails)
    ]
    assert paid["terms"]["deliverables"]["quote"] == "1 short video + 2 story frames"
    assert paid["terms"]["fee"]["value"] == 1500
    assert paid["missing_terms"] == []
    assert "?" not in paid["reply_body"]
    assert set(paid["flags"]) == {"perpetual_usage", "unpaid_whitelisting", "broad_exclusivity", "slow_payment"}
    assert gifted["flags"] == ["disguised_gift"]
    assert gifted["terms"]["fee"] is None
    assert "Our paid rate starts at $600" in gifted["reply_body"]
    assert "?" not in gifted["reply_body"]
    assert affiliate["missing_terms"] == ["fee", "timeline", "usage_rights", "exclusivity"]
    assert "Is there a flat fee or guaranteed minimum?" in affiliate["reply_body"]
    assert QUESTIONS["timeline"] in affiliate["reply_body"]
    assert QUESTIONS["deliverables"] not in affiliate["reply_body"]
    assert QUESTIONS["payment_terms"] not in affiliate["reply_body"]
    assert affiliate["reply_body"].count("?") == len(affiliate["missing_terms"])
    assert set(fee_scam["flags"]) == {"upfront_fee", "off_platform_move", "urgency_pressure"}
    assert set(login_scam["flags"]) == {"lookalike_domain", "credential_request"}


def test_receipt_repair_rejection_and_names():
    body = "🌱 They requested 2 posts. Exact quote. Exact quote."
    quote = "Exact quote."
    last_start = body.rfind(quote)
    verified, dropped = verify_terms(body, {
        "fee": {"value": 300, "quote": "$300"},
        "deliverables": {"value": "2 posts", "quote": "2 posts", "start": -1, "end": 6},
        "timeline": {"value": "Exact quote", "quote": quote, "start": last_start, "end": len(body)},
        "usage_rights": {"value": "forever", "quote": ""},
        "payment_terms": {"value": "Exact quote", "quote": quote, "start": True, "end": 13},
        "brand_name": "Wispburl",
        "contact_name": {"value": 123},
    }, "llm")
    assert verified["deliverables"]["start"] == body.index("2 posts")
    assert verified["timeline"]["start"] == last_start
    assert verified["payment_terms"]["start"] == body.index(quote)
    assert verified["brand_name"] == "Wispburl"
    assert {failure["term"] for failure in dropped} == {"fee", "usage_rights", "contact_name"}


def test_rules_scam_signals_preserve_source_spans(sample_emails):
    email = load_emails(sample_emails)[5]
    result = classify(email)
    for signal in result.signals:
        assert getattr(email, signal.field)[signal.start:signal.end] == signal.quote
    assert any(signal.field == "from_email" for signal in result.signals)


def test_negated_scam_and_public_mail(monkeypatch):
    monkeypatch.setenv("RECEIPTS_FREEMAIL_DOMAINS", "reedpostbox.example")
    email = Email(
        "test", "No upfront fee is required. We cover the shipping fee. Our budget is $800, including taxes, for 1 short video.",
        from_email="pitch@reedpostbox.example",
    )
    rules = classify(email)
    assert rules.category == "paid_deal"
    assert rules.terms["fee"]["value"] == 800
    assert "upfront_fee" not in rules.flags
    assert any(signal.name == "free_mail_sender" for signal in rules.signals)



def test_collab_outreach_without_a_fee_is_disguised_gift():
    rules = classify(Email("collab", "We would love to explore a collab with you."))
    assert rules.category == "gifted"
    assert rules.flags == ["disguised_gift"]
    assert "fee" not in rules.terms
