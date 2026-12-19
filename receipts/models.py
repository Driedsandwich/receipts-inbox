"""Shared email, receipt and result types."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

CATEGORIES = ("paid_deal", "gifted", "affiliate", "spam", "scam")
ALL_CATEGORIES = (*CATEGORIES, "needs_human")
TERM_KEYS = ("fee", "deliverables", "timeline", "usage_rights", "exclusivity", "payment_terms")
NAME_KEYS = ("brand_name", "contact_name")
FLAGS = (
    "disguised_gift", "perpetual_usage", "unpaid_whitelisting", "broad_exclusivity",
    "slow_payment", "upfront_fee", "off_platform_move", "lookalike_domain",
    "credential_request", "urgency_pressure",
)
Category = Literal["paid_deal", "gifted", "affiliate", "spam", "scam", "needs_human"]


@dataclass(frozen=True, slots=True)
class Email:
    """Keep the original body unchanged so offsets refer to a stable string."""

    id: str
    body: str
    from_name: str = ""
    from_email: str = ""
    subject: str = ""
    received_at: str = ""

    @classmethod
    def from_dict(cls, data: object, *, default_id: str = "") -> "Email":
        if not isinstance(data, dict):
            raise ValueError("An email must be a JSON object.")
        values = {key: data.get(key, "") for key in cls.__dataclass_fields__}
        if not all(isinstance(value, str) for value in values.values()):
            raise ValueError("Email fields must be strings.")
        values["id"] = values["id"].strip() or default_id
        if not values["id"] or not values["body"].strip():
            raise ValueError("Email id and body are required.")
        return cls(**values)

    def to_dict(self) -> dict[str, str]:
        return {key: getattr(self, key) for key in self.__dataclass_fields__}


class Receipt(TypedDict):
    value: str | int | float
    quote: str
    start: int
    end: int


class DroppedTerm(TypedDict):
    term: str
    why: str


class Source(TypedDict):
    rules: bool
    llm: bool
    cache_hit: bool
    llm_status: str
    polish_status: str


class Answer(TypedDict):
    id: str
    category: Category
    confidence: float
    abstained: bool
    abstain_reason: str | None
    terms: dict[str, Receipt | str | None]
    dropped_terms: list[DroppedTerm]
    flags: list[str]
    missing_terms: list[str]
    reply_subject: str
    reply_body: str
    reason: str
    source: Source
    latency_ms: int


@dataclass(frozen=True, slots=True)
class Signal:
    name: str
    quote: str
    start: int
    end: int
    field: Literal["body", "from_email"] = "body"


@dataclass(slots=True)
class RuleResult:
    category: Category | None
    confidence: float
    reason: str
    terms: dict[str, Receipt | str]
    signals: list[Signal]
    flags: list[str]
    conflict: bool = False


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read object records with file and line context on malformed data."""
    import json

    records = []
    with path.open(encoding="utf-8", newline="") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError("expected a JSON object")
            except ValueError as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc
            records.append(record)
    return records


def load_emails(path: Path) -> list[Email]:
    emails = [Email.from_dict(record) for record in read_jsonl(path)]
    if len({email.id for email in emails}) != len(emails):
        raise ValueError(f"{path}: duplicate email ids")
    return emails
