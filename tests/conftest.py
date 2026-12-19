"""Isolate tests from ambient credentials and live HTTP."""

from pathlib import Path

import pytest

from receipts import llm

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sample_emails():
    return ROOT / "data" / "sample_emails.jsonl"


@pytest.fixture
def sample_gold():
    return ROOT / "data" / "sample_gold.jsonl"


@pytest.fixture(autouse=True)
def isolate_llm(monkeypatch):
    for key in ("BASE_URL", "MODEL", "API_KEY", "MIN_INTERVAL"):
        monkeypatch.delenv("RECEIPTS_LLM_" + key, raising=False)
    monkeypatch.delenv("RECEIPTS_FREEMAIL_DOMAINS", raising=False)
    monkeypatch.delenv("RECEIPTS_PAID_RATE", raising=False)

    def forbidden(*args, **kwargs):
        pytest.fail("Test attempted a live HTTP call.")

    monkeypatch.setattr(llm.urllib.request, "urlopen", forbidden)


@pytest.fixture(autouse=True)
def _no_429_wait(monkeypatch):
    monkeypatch.setenv("RECEIPTS_LLM_429_WAIT", "0")
