"""Mock the urllib transport and exercise live-shaped and cached responses."""

import io
import json
from urllib.error import HTTPError

import pytest

from receipts import arena, llm
from receipts.decide import analyze
from receipts.models import Email


@pytest.fixture
def configured(monkeypatch, tmp_path):
    monkeypatch.setenv("RECEIPTS_LLM_BASE_URL", "https://completion-gateway.example/v1")
    monkeypatch.setenv("RECEIPTS_LLM_MODEL", "fictional-model")
    monkeypatch.setenv("RECEIPTS_LLM_API_KEY", "mock-only-key")
    monkeypatch.setenv("RECEIPTS_LLM_MIN_INTERVAL", "0")
    return tmp_path / "llm"


def response(content):
    if not isinstance(content, str):
        content = json.dumps(content)
    return io.BytesIO(json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8"))


def verdict(category="paid_deal", confidence=0.92, terms=None):
    return {
        "category": category, "confidence": confidence, "terms": terms or {},
        "flags": [], "reason": "Classification from the mocked model.",
    }


def test_json_parsing_repair_cache_and_verified_offsets(configured, monkeypatch):
    calls = []
    model_answer = verdict(terms={
        "timeline": {"value": "by May 1", "quote": "by May 1", "start": 0, "end": 8},
        "usage_rights": {"value": "perpetual", "quote": "made-up evidence"},
    })

    def fake_http(request, *, timeout):
        calls.append(json.loads(request.data))
        assert request.full_url == "https://completion-gateway.example/v1/chat/completions"
        assert timeout == 60
        assert request.get_header("Authorization") == "Bearer mock-only-key"
        if len(calls) == 1:
            return response("malformed")
        return response("```json\nProse " + json.dumps(model_answer) + "\n```")

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_http)
    body = "🌱 We can pay $350. The agreed date is by May 1."
    email = Email("cached", body)
    answer = analyze(email, llm.LLMClient(cache_dir=configured))
    assert answer["source"]["llm_status"] == "live"
    assert answer["terms"]["timeline"]["start"] == body.index("by May 1")
    assert answer["terms"]["usage_rights"] is None
    assert answer["dropped_terms"] == [{"term": "usage_rights", "why": "llm: quote is absent from the original body"}]
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert "verbatim quote is discarded" in calls[0]["messages"][1]["content"]
    assert "Repair" in calls[1]["messages"][-1]["content"]
    cache_files = list(configured.glob("*.json"))
    assert len(cache_files) == 1
    assert "mock-only-key" not in cache_files[0].read_text()
    monkeypatch.delenv("RECEIPTS_LLM_API_KEY")
    cached = analyze(email, llm.LLMClient(offline=True, cache_dir=configured))
    assert cached["source"]["cache_hit"]
    assert cached["terms"] == answer["terms"]
    assert len(calls) == 2
    changed = Email(email.id, email.body + " Different text.")
    assert analyze(changed, llm.LLMClient(offline=True, cache_dir=configured))["source"]["llm_status"] == "offline_cache_miss"


def test_response_format_fallback_and_pacing(configured, monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setenv("RECEIPTS_LLM_MIN_INTERVAL", "4")
    monkeypatch.setattr(llm.time, "monotonic", lambda: 100)
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)

    def fake_http(request, *, timeout):
        payload = json.loads(request.data)
        calls.append(payload)
        if "response_format" in payload:
            raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b"response_format unsupported"))
        return response(verdict())

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_http)
    client = llm.LLMClient(cache_dir=configured)
    assert client.analyze(Email("one", "First")).status == "live"
    assert client.analyze(Email("two", "Second")).status == "live"
    assert ["response_format" in call for call in calls] == [True, False, False]
    assert sleeps == [4, 4]


def test_rate_limit_stops_every_later_call_and_records_arena_metadata(
    configured, monkeypatch, tmp_path, sample_emails, sample_gold
):
    calls = []

    def fake_http(request, *, timeout):
        calls.append(request)
        raise HTTPError(request.full_url, 429, "Rate Limited", {}, io.BytesIO(b""))

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_http)
    output = tmp_path / "answers.json"
    arena.run(sample_emails, sample_gold, output, llm.LLMClient(cache_dir=configured), polish=True)
    saved = json.loads(output.read_text())
    assert saved["llm_rate_limited"] is True
    assert len(calls) == 2  # one wait-and-retry, then the run stops calling the LLM
    assert [answer["source"]["llm_status"] for answer in saved["answers"]] == ["rate_limited"] * 8
    assert saved["answers"][0]["category"] == "paid_deal"
    assert saved["answers"][0]["source"]["polish_status"] == "rate_limited"
    assert saved["answers"][-1]["category"] == "needs_human"


@pytest.mark.parametrize(("body", "category", "confidence", "expected", "reason"), [
    ("We request a $50 upfront fee.", "paid_deal", 0.9, "scam", None),
    ("We can pay $400 for 2 posts.", "gifted", 0.7, "needs_human", "Rules classified"),
    ("A product-only offer.", "paid_deal", 0.9, "needs_human", "Rules classified"),
    ("We can pay $400 for 2 posts.", "paid_deal", 0.59, "needs_human", "below 0.60"),
    ("We're interested in discussing details.", "affiliate", 0.6, "affiliate", None),
])
def test_verdict_merge(configured, monkeypatch, body, category, confidence, expected, reason):
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: response(verdict(category, confidence)))
    answer = analyze(Email("merge", body), llm.LLMClient(cache_dir=configured))
    assert answer["category"] == expected
    if reason:
        assert reason in answer["abstain_reason"]


def test_polish_keeps_fixed_questions(configured, monkeypatch):
    responses = iter([verdict(), {"opening": 1, "closing": 1}])
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: response(next(responses)))
    email = Email("polish", "We can pay $400 for 2 posts.")
    plain = analyze(email, llm.LLMClient(offline=True, cache_dir=configured))
    polished = analyze(email, llm.LLMClient(cache_dir=configured), polish=True)
    assert polished["source"]["polish_status"] == "live"
    assert polished["reply_body"] != plain["reply_body"]
    assert [line for line in polished["reply_body"].splitlines() if line.endswith("?")] == [
        line for line in plain["reply_body"].splitlines() if line.endswith("?")
    ]


def test_invalid_category_only_gets_one_repair_retry(configured, monkeypatch):
    calls = []

    def fake_http(request, *, timeout):
        calls.append(request)
        return response(verdict("needs_human"))

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_http)
    answer = analyze(Email("retry", "General inquiry."), llm.LLMClient(cache_dir=configured))
    assert len(calls) == 2
    assert answer["source"]["llm_status"] == "invalid_response"
    assert answer["category"] == "needs_human"
    assert not list(configured.glob("*.json"))


def test_model_scam_verdict_wins_over_rules_paid(configured, monkeypatch):
    """Calling a scam a scam sends no reply, so the model's scam verdict is not treated as a conflict."""
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: response(verdict("scam", 0.9)))
    answer = analyze(Email("scam", "We can pay $400 for 2 posts once you verify your login."), llm.LLMClient(cache_dir=configured))
    assert answer["category"] == "scam"
    assert not answer["abstained"]


def test_check_first_items_route_to_a_human(configured, monkeypatch):
    data = verdict("paid_deal", 0.9)
    data["check_first"] = ["Two different final budgets ($900 and $1,400) appear in the thread."]
    monkeypatch.setattr(llm.urllib.request, "urlopen", lambda *a, **k: response(data))
    answer = analyze(Email("check", "We can pay $400 for 2 posts."), llm.LLMClient(cache_dir=configured))
    assert answer["category"] == "needs_human"
    assert "Two different final budgets" in answer["abstain_reason"]
