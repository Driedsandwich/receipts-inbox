"""Merge verified evidence, decide whether to abstain and draft a reply."""

import time

from .llm import LLMClient
from .models import Answer, Category, Email, FLAGS, NAME_KEYS, TERM_KEYS, RuleResult
from .reply import draft
from .rules import classify, non_cash_or_commission
from .verify import verify_terms

CONFLICT_CATEGORIES = {"paid_deal", "gifted", "scam"}
MIN_CONFIDENCE = 0.6


def _decision(rules: RuleResult, llm: dict | None) -> tuple[Category, float, str, str | None]:
    if rules.category == "scam":
        return "scam", rules.confidence, rules.reason, None
    if rules.conflict:
        return "needs_human", rules.confidence, rules.reason, rules.reason
    if llm is not None:
        category = llm["category"]
        confidence = float(llm["confidence"])
        reason = " ".join(llm["reason"].split())[:300]
        if confidence < MIN_CONFIDENCE:
            return "needs_human", confidence, reason, f"LLM confidence {confidence:.2f} is below {MIN_CONFIDENCE:.2f}."
        if category == "scam":
            # Asymmetric risk: calling a scam a scam means no reply goes out, which is the safe side.
            return "scam", confidence, reason, None
        checks = [" ".join(str(c).split())[:160] for c in (llm.get("check_first") or []) if str(c).strip()]
        if checks:
            return "needs_human", confidence, reason, "Check first: " + "; ".join(checks[:3])
        if rules.category in CONFLICT_CATEGORIES and category in CONFLICT_CATEGORIES and rules.category != category:
            conflict = f"Rules classified {rules.category}, while the LLM classified {category}."
            return "needs_human", confidence, reason, conflict
        return category, confidence, reason, None
    if rules.category is not None:
        return rules.category, rules.confidence, rules.reason, None
    return "needs_human", rules.confidence, rules.reason, f"{rules.reason} No LLM verdict was available."


def analyze(email: Email, client: LLMClient, *, polish: bool = False) -> Answer:
    started = time.monotonic()
    rules = classify(email)
    result = client.analyze(email)
    llm = result.data
    rule_terms, dropped_rules = verify_terms(email.body, rules.terms, "rules")
    model_terms, dropped_model = verify_terms(email.body, llm["terms"] if llm else {}, "llm")
    model_fee = model_terms.get("fee")
    if isinstance(model_fee, dict) and non_cash_or_commission(email.body, model_fee["start"], model_fee["end"]):
        del model_terms["fee"]
        dropped_model.append({"term": "fee", "why": "llm: store credit or commission is not a fixed cash fee"})
    category, confidence, reason, abstain_reason = _decision(rules, llm)

    # Prefer the model's interpretation of supported, descriptive terms.
    # Keep numeric parser output for a rules-supported fee and keep inferred names below labeled names.
    merged = {**rule_terms, **model_terms}
    for key in ("fee", *NAME_KEYS):
        if key in rule_terms:
            merged[key] = rule_terms[key]
    rule, model = rule_terms.get("usage_rights"), model_terms.get("usage_rights")
    if isinstance(rule, dict) and isinstance(model, dict) and rule["quote"].lower().startswith("no "):
        if rule["start"] < model["start"] < model["end"] <= rule["end"]:
            merged["usage_rights"] = rule
    terms = {key: merged.get(key) for key in (*TERM_KEYS, *NAME_KEYS)}
    missing = [term for term in TERM_KEYS if terms[term] is None]
    llm_flags = llm["flags"] if llm else []
    flags = [flag for flag in FLAGS if flag in rules.flags or flag in llm_flags]
    reply_subject, reply_body, polish_status = draft(
        category, missing, email.subject, client=client if polish else None
    )
    return {
        "id": email.id,
        "category": category,
        "confidence": confidence,
        "abstained": category == "needs_human",
        "abstain_reason": abstain_reason,
        "terms": terms,
        "dropped_terms": [*dropped_rules, *dropped_model],
        "flags": flags,
        "missing_terms": missing,
        "reply_subject": reply_subject,
        "reply_body": reply_body,
        "reason": reason,
        "source": {
            "rules": True, "llm": llm is not None, "cache_hit": result.cache_hit,
            "llm_status": result.status, "polish_status": polish_status,
        },
        "latency_ms": round((time.monotonic() - started) * 1000),
    }
