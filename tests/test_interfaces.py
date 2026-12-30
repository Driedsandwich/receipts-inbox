"""Exercise the CLI, HTTP handlers and MCP without network access."""

import io
import json
import os

import pytest

from receipts.__main__ import main
from receipts.llm import LLMClient
from receipts.mcp_server import serve as mcp_serve
from receipts.server import Inbox, make_handler


def test_cli_arena_and_eval(tmp_path, sample_emails, sample_gold, capsys):
    output, report = tmp_path / "answers.json", tmp_path / "eval.md"
    args = ["--emails", str(sample_emails), "--gold", str(sample_gold), "--answers", str(output), "--offline"]
    assert main(["arena", *args, "--cache-dir", str(tmp_path / "cache")]) == 0
    assert main(["eval", *args, "--report", str(report)]) == 0
    assert "Category accuracy 7/8 (87.5%)" in capsys.readouterr().out
    text = report.read_text()
    assert "Confusion matrix" in text
    assert "Abstain precision was **1/2 (50.0%)**" in text
    assert "Receipt verification passed for **15/15 (100.0%)**" in text
    assert "E008" in text and "nine hundred dollars" in text.lower()
    assert json.loads(output.read_text())["llm_rate_limited"] is False


def test_eval_reports_bad_spans_and_partial_term_matches(tmp_path, sample_emails, sample_gold):
    output, report = tmp_path / "answers.json", tmp_path / "eval.md"
    args = ["--emails", str(sample_emails), "--gold", str(sample_gold), "--answers", str(output), "--offline"]
    assert main(["arena", *args, "--cache-dir", str(tmp_path)]) == 0
    document = json.loads(output.read_text())
    terms = document["answers"][0]["terms"]
    terms["fee"]["start"] = 0
    terms["usage_rights"]["value"] = "perpetual worldwide usage rights and unpaid whitelisting"
    output.write_text(json.dumps(document))
    assert main(["eval", *args, "--report", str(report)]) == 0
    text = report.read_text()
    assert "Receipt verification passed for **14/15 (93.3%)**" in text
    assert "usage_rights (partial)" in text
    assert "Invalid fee receipt" in text


def test_http_routes_in_memory(tmp_path, sample_emails):
    inbox = Inbox(sample_emails, None, LLMClient(offline=True, cache_dir=tmp_path))

    class Handler(make_handler(inbox, b"<html>Inbox</html>")):
        def setup(self):
            self.rfile = self.request
            self.wfile = io.BytesIO()

        def finish(self):
            pass

        def log_message(self, *args):
            pass

    def send(method, path, data=None):
        body = json.dumps(data).encode() if data is not None else b""
        raw = (
            f"{method} {path} HTTP/1.0\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\n\r\n"
        ).encode() + body
        handler = Handler(io.BytesIO(raw), ("127.0.0.1", 0), None)
        headers, payload = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        status = int(headers.split()[1])
        return status, json.loads(payload) if b"application/json" in headers else payload

    assert send("GET", "/") == (200, b"<html>Inbox</html>")
    status, data = send("GET", "/api/emails")
    assert status == 200
    assert len(data["emails"]) == 8
    assert data["emails"][0]["fee"]["value"] == 1500
    assert "body" not in data["emails"][0]
    status, data = send("GET", "/api/answer/E001")
    assert status == 200
    fee = data["answer"]["terms"]["fee"]
    assert data["email"]["body"][fee["start"]:fee["end"]] == "$1,500"
    assert send("GET", "/api/answer/absent")[0] == 404
    assert send("POST", "/api/analyze", {"body": ""})[0] == 400
    status, data = send("POST", "/api/analyze", {"body": "🌱 Paid campaign. We can pay $210 for 2 posts."})
    assert status == 200
    assert data["answer"]["category"] == "paid_deal"
    assert send("GET", "/api/answer/" + data["email"]["id"])[0] == 200


def test_mcp_handshake_and_all_tools(tmp_path):
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    for request_id, name in enumerate(("triage_email", "extract_terms", "draft_reply"), 3):
        requests.append({
            "jsonrpc": "2.0", "id": request_id, "method": "tools/call",
            "params": {"name": name, "arguments": {"body": "Our budget is $400 for 1 short video."}},
        })
    requests.append({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "triage_email"}})
    source = io.StringIO("garbage\n" + "\n".join(map(json.dumps, requests)))
    sink = io.StringIO()
    mcp_serve(LLMClient(offline=True, cache_dir=tmp_path), stdin=source, stdout=sink)
    output = [json.loads(line) for line in sink.getvalue().splitlines()]
    assert output[0]["error"]["code"] == -32700
    assert [row["id"] for row in output[1:]] == [1, 2, 3, 4, 5, 6]
    assert output[1]["result"]["protocolVersion"] == "2024-11-05"
    assert {tool["name"] for tool in output[2]["result"]["tools"]} == {"triage_email", "extract_terms", "draft_reply"}

    def tool_output(index):
        return json.loads(output[index]["result"]["content"][0]["text"])

    assert tool_output(3)["category"] == "paid_deal"
    assert tool_output(4)["terms"]["fee"]["quote"] == "$400"
    assert "What posting date" in tool_output(5)["reply_body"]
    assert output[6]["result"]["isError"]


def test_fee_keeps_per_video_unit_in_new_and_saved_answers(tmp_path, sample_emails):
    root = sample_emails.parent.parent
    inbox = Inbox(
        root / "data/emails.jsonl", root / "arena/answers.json",
        LLMClient(offline=True, cache_dir=tmp_path),
    )
    saved = inbox.detail("E007")
    quote = "$975 per edited video"
    fee = saved["answer"]["terms"]["fee"]
    assert fee["value"] == fee["quote"] == quote
    assert saved["email"]["body"][fee["start"]:fee["end"]] == quote
    assert next(row for row in inbox.summaries() if row["id"] == "E007")["fee"] == fee
    pasted = inbox.paste({"body": "We pay $450 per video for 3 videos."})
    fee = pasted["answer"]["terms"]["fee"]
    assert fee["value"] == fee["quote"] == "$450 per video"


@pytest.mark.parametrize(("command", "target"), [
    ("arena", "emails"), ("arena", "gold"),
    ("eval", "emails"), ("eval", "gold"), ("eval", "answers"),
])
def test_cli_output_cannot_overwrite_an_input(tmp_path, sample_emails, sample_gold, command, target):
    files = {name: tmp_path / name for name in ("emails", "gold", "answers")}
    files["emails"].write_bytes(sample_emails.read_bytes())
    files["gold"].write_bytes(sample_gold.read_bytes())
    args = ["--offline", "--emails", str(files["emails"]), "--gold", str(files["gold"])]
    arena = ["arena", *args, "--cache-dir", str(tmp_path)]
    assert main([*arena, "--answers", str(files["answers"])]) == 0
    before = files[target].read_bytes()
    output = tmp_path / "alias"
    os.link(files[target], output)
    if command == "arena":
        call = [*arena, "--answers", str(output)]
    else:
        call = ["eval", *args, "--answers", str(files["answers"]), "--report", str(output)]
    with pytest.raises(SystemExit) as stopped:
        main(call)
    assert stopped.value.code == 1
    assert files[target].read_bytes() == before
