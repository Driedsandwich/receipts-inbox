"""Enforce verbatim evidence and repair offsets using the original body."""

import math
import re
from decimal import Decimal
from typing import Any

from .models import DroppedTerm, NAME_KEYS, Receipt, TERM_KEYS
from .rules import MONEY

PER_ASSET = re.compile(
    r"[ \t]+(?:per|for each)[ \t]+(?:(?:edited|unedited|short|vertical|user[ -]generated)[ \t]+)*"
    r"(?:video|post|reel|story|photo|clip|asset|article|user[ -]interview)\b"
    r"(?![ \t]+(?:views?|impressions?|clicks?|sales?)\b)", re.I,
)


def fee_with_unit(body: str, fee: Receipt) -> Receipt:
    start, end, quote = fee["start"], fee["end"], fee["quote"]
    amount = re.match(MONEY, quote, re.I)
    if amount and body[start:end] == quote:
        unit = PER_ASSET.match(body, start + amount.end())
        if unit and end <= unit.end():
            quote = body[start:unit.end()]
            return {"value": quote, "quote": quote, "start": start, "end": unit.end()}
    return fee


def _numeric_fee_matches_quote(fee: Receipt) -> bool:
    value, quote = fee["value"], fee["quote"]
    if isinstance(value, str) or not re.fullmatch(MONEY, quote, re.I):
        return True
    amount = re.search(r"\d[\d,]*(?:\.\d+)?", quote)
    assert amount is not None
    expected = Decimal(amount[0].replace(",", ""))
    if re.search(r"\d\s*k\b", quote, re.I):
        expected *= 1000
    return Decimal(str(value)) == expected


def verify_terms(
    body: str, candidates: dict[str, Any], source: str
) -> tuple[dict[str, Receipt | str], list[DroppedTerm]]:
    verified: dict[str, Receipt | str] = {}
    dropped: list[DroppedTerm] = []
    for term in (*TERM_KEYS, *NAME_KEYS):
        candidate = candidates.get(term)
        if candidate is None:
            continue
        if term in NAME_KEYS and isinstance(candidate, str) and candidate.strip():
            verified[term] = candidate.strip()
            continue
        if isinstance(candidate, dict):
            value = candidate.get("value")
            if term in NAME_KEYS and isinstance(value, str) and value.strip():
                if candidate.get("quote") is None:
                    verified[term] = value.strip()
                    continue
            receipt, why = verify_receipt(body, candidate, allow_number=term == "fee")
            if term == "fee" and receipt is not None:
                if source == "llm" and not _numeric_fee_matches_quote(receipt):
                    receipt, why = None, "fee does not match the quoted amount"
                else:
                    receipt = fee_with_unit(body, receipt)
            if receipt is not None:
                verified[term] = receipt["value"].strip() if term in NAME_KEYS else receipt
                continue
        else:
            why = "expected a receipt object"
        dropped.append({"term": term, "why": f"{source}: {why}"})
    return verified, dropped


def verify_receipt(
    body: str, candidate: dict[str, Any], *, allow_number: bool = False
) -> tuple[Receipt | None, str]:
    quote = candidate.get("quote")
    if not isinstance(quote, str) or not quote.strip():
        return None, "missing verbatim quote"
    start, end = candidate.get("start"), candidate.get("end")
    if not (
        type(start) is int and type(end) is int and 0 <= start < end <= len(body)
        and body[start:end] == quote
    ):
        start = body.find(quote)
        if start < 0:
            return None, "quote is absent from the original body"
        end = start + len(quote)
    value = candidate.get("value")
    valid = (
        isinstance(value, str) and bool(value.strip())
        or allow_number and type(value) is int
        or allow_number and type(value) is float and math.isfinite(value)
    )
    if not valid:
        return None, "invalid or empty term value"
    return {"value": value, "quote": quote, "start": start, "end": end}, ""
