"""Run the same pipeline against a JSONL dataset and save its answers."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .decide import analyze
from .llm import LLMClient
from .models import load_emails


def dataset_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_output_path(output: Path, *inputs: Path) -> None:
    if output.exists() and any(path.exists() and output.samefile(path) for path in inputs):
        raise ValueError(f"Output would overwrite an input file: {output}")


def run(
    emails_path: Path, gold_path: Path, output_path: Path, client: LLMClient, *, polish: bool = False
) -> dict[str, Any]:
    check_output_path(output_path, emails_path, gold_path)
    emails = load_emails(emails_path)
    digest = dataset_digest(emails_path)
    answers = [analyze(email, client, polish=polish) for email in emails]
    artifact = {
        "schema_version": "1.0",
        "track": "reply-in-5-minutes",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": client.model or "rules-only",
        "emails_sha256": digest,
        "gold_file": gold_path.name,
        "llm_rate_limited": client.rate_limited,
        "answers": answers,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return artifact
