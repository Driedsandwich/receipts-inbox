"""Expose triage, extraction and drafting over newline-delimited MCP stdio."""

import json
import sys
from typing import Any, TextIO

from . import __version__
from .decide import analyze
from .llm import LLMClient
from .models import Email

TOOL_DESCRIPTIONS = {
    "triage_email": "Classify an email, verify its deal terms, and draft a reply when appropriate.",
    "extract_terms": "Return deal terms with exact quotes and offsets into the email body.",
    "draft_reply": "Draft a reply asking only for unfilled deal terms when appropriate.",
}
STRING_FIELDS = ("id", "body", "from_name", "from_email", "subject", "received_at")
INPUT_SCHEMA = {
    "type": "object",
    "properties": {field: {"type": "string"} for field in STRING_FIELDS},
    "required": ["body"],
    "additionalProperties": False,
}
SUPPORTED_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def _error(request_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _result(request_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def handle(request: Any, client: LLMClient, *, polish: bool = False) -> dict | None:
    if not isinstance(request, dict):
        return _error(None, -32600, "Invalid request")
    request_id = request.get("id")
    method = request.get("method")
    if request.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _error(request_id, -32600, "Invalid request")
    if "id" not in request:
        return None
    params = request.get("params", {})
    if not isinstance(params, dict):
        return _error(request_id, -32602, "Expected object params")
    if method == "initialize":
        version = params.get("protocolVersion")
        return _result(request_id, {
            "protocolVersion": version if version in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "receipts-inbox", "version": __version__},
        })
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": [
            {"name": name, "description": description, "inputSchema": INPUT_SCHEMA}
            for name, description in TOOL_DESCRIPTIONS.items()
        ]})
    if method != "tools/call":
        return _error(request_id, -32601, "Method not found")

    name = params.get("name")
    if not isinstance(name, str) or name not in TOOL_DESCRIPTIONS:
        return _error(request_id, -32602, "Unknown tool")
    arguments = params.get("arguments", {})
    try:
        if not isinstance(arguments, dict) or arguments.keys() - set(STRING_FIELDS):
            raise ValueError("Expected email fields from the tool input schema.")
        email = Email.from_dict(arguments, default_id="mcp-email")
    except ValueError as exc:
        return _result(request_id, {"isError": True, "content": [{"type": "text", "text": str(exc)}]})

    answer = analyze(email, client, polish=polish and name != "extract_terms")
    if name == "extract_terms":
        keys = ("terms", "dropped_terms", "flags", "missing_terms")
        answer = {key: answer[key] for key in keys}
    elif name == "draft_reply":
        keys = ("category", "reply_subject", "reply_body", "missing_terms", "abstain_reason")
        answer = {key: answer[key] for key in keys}
    return _result(request_id, {"content": [{"type": "text", "text": json.dumps(answer, ensure_ascii=True)}]})


def serve(
    client: LLMClient, *, polish: bool = False, stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout
) -> None:
    for line in stdin:
        try:
            response = handle(json.loads(line), client, polish=polish)
        except (ValueError, RecursionError):
            response = _error(None, -32700, "Parse error")
        if response is not None:
            print(json.dumps(response), file=stdout, flush=True)
