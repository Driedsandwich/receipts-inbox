"""Serve the inbox UI and its JSON API with the standard library."""

import json
import sysconfig
import threading
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from .arena import dataset_digest
from .decide import analyze
from .llm import LLMClient
from .models import Answer, Email, load_emails
from .verify import fee_with_unit

MAX_REQUEST_BYTES = 128_000
SOURCE_ROOT = Path(__file__).resolve().parent.parent
INSTALLED_ASSETS = Path(sysconfig.get_path("data")) / "share" / "receipts-inbox"


def asset_path(relative: str) -> Path:
    source = SOURCE_ROOT / relative
    return source if source.is_file() else INSTALLED_ASSETS / relative


class Inbox:
    def __init__(
        self, emails_path: Path, answers_path: Path | None, client: LLMClient, *, polish: bool = False
    ):
        self.emails = {email.id: email for email in load_emails(emails_path)}
        self.answers: dict[str, Answer] = {}
        self.client = client
        self.polish = polish
        self._lock = threading.Lock()
        if answers_path is not None:
            artifact = json.loads(answers_path.read_text(encoding="utf-8"))
            digest = artifact.get("emails_sha256")
            if digest and digest != dataset_digest(emails_path):
                raise ValueError("The answers file belongs to a different email dataset.")
            self.answers = {answer["id"]: answer for answer in artifact["answers"] if answer["id"] in self.emails}
            for answer in self.answers.values():
                fee = answer["terms"]["fee"]
                if isinstance(fee, dict):
                    answer["terms"]["fee"] = fee_with_unit(self.emails[answer["id"]].body, fee)

    def _answer(self, email: Email) -> Answer:
        if email.id not in self.answers:
            self.answers[email.id] = analyze(email, self.client, polish=self.polish)
        return self.answers[email.id]

    def summaries(self) -> list[dict[str, Any]]:
        with self._lock:
            summaries = []
            for email in self.emails.values():
                answer = self._answer(email)
                summary = {key: value for key, value in email.to_dict().items() if key != "body"}
                summary.update(category=answer["category"], flags=answer["flags"], fee=answer["terms"]["fee"])
                summaries.append(summary)
            return summaries

    def detail(self, email_id: str) -> dict[str, Any] | None:
        with self._lock:
            email = self.emails.get(email_id)
            if email is None:
                return None
            return {"email": email.to_dict(), "answer": self._answer(email)}

    def paste(self, data: object) -> dict[str, Any]:
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object with a body field.")
        email = Email.from_dict({**data, "id": f"paste-{uuid.uuid4().hex}"})
        with self._lock:
            answer = self._answer(email)
            self.emails = {email.id: email, **self.emails}
        return {"email": email.to_dict(), "answer": answer}


def make_handler(inbox: Inbox, index: bytes) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: HTTPStatus, content: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def _json(self, status: HTTPStatus, data: dict) -> None:
            self._send(status, json.dumps(data, ensure_ascii=True).encode("utf-8"), "application/json")

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/":
                self._send(HTTPStatus.OK, index, "text/html")
            elif path == "/api/emails":
                self._json(HTTPStatus.OK, {"emails": inbox.summaries()})
            elif path.startswith("/api/answer/"):
                result = inbox.detail(unquote(path.removeprefix("/api/answer/")))
                if result is not None:
                    self._json(HTTPStatus.OK, result)
                else:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "Email not found."})
            else:
                self._json(HTTPStatus.NOT_FOUND, {"error": "Route not found."})

        def do_POST(self) -> None:
            if urlsplit(self.path).path != "/api/analyze":
                self._json(HTTPStatus.NOT_FOUND, {"error": "Route not found."})
                return
            if self.headers.get_content_type() != "application/json":
                self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Use application/json."})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                size = 0
            if size > MAX_REQUEST_BYTES:
                self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "The pasted message is too large."})
                return
            if size <= 0:
                self._json(HTTPStatus.BAD_REQUEST, {"error": "A JSON request body is required."})
                return
            try:
                data = json.loads(self.rfile.read(size))
                result = inbox.paste(data)
            except (ValueError, RecursionError) as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._json(HTTPStatus.OK, result)

    return Handler


def serve(
    host: str, port: int, emails_path: Path | None, answers_path: Path | None,
    client: LLMClient, *, polish: bool = False,
) -> None:
    if emails_path is None:
        default = Path("data/emails.jsonl")
        emails_path = default if default.is_file() else asset_path("data/sample_emails.jsonl")
        if answers_path is None:
            candidate = Path("arena/answers.json")
            if candidate.is_file() and not (client.configured and not client.offline) and not polish:
                artifact = json.loads(candidate.read_text(encoding="utf-8"))
                if artifact.get("emails_sha256") == dataset_digest(emails_path):
                    answers_path = candidate
    inbox = Inbox(emails_path, answers_path, client, polish=polish)
    handler = make_handler(inbox, asset_path("ui/index.html").read_bytes())
    with ThreadingHTTPServer((host, port), handler) as httpd:
        print(f"Receipts Inbox at http://{host}:{httpd.server_port}", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
