"""Command-line entry points for arena, evaluation, HTTP and MCP."""

import argparse
from pathlib import Path

from . import arena, evaluate, mcp_server, server
from .llm import LLMClient


def _model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--offline", action="store_true", help="Read the LLM cache and use rules on a miss.")
    parser.add_argument("--cache-dir", type=Path, default=Path("cache/llm"))
    parser.add_argument("--polish", action="store_true", help="Let the LLM choose wording around fixed questions.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m receipts", description="Receipts Inbox")
    commands = parser.add_subparsers(dest="command", required=True)
    arena_parser = commands.add_parser("arena", help="Triage a JSONL dataset.")
    eval_parser = commands.add_parser("eval", help="Evaluate saved answers against gold labels.")
    for subparser in (arena_parser, eval_parser):
        subparser.add_argument("--emails", type=Path, default=Path("data/emails.jsonl"))
        subparser.add_argument("--gold", type=Path, default=Path("data/gold.jsonl"))
        subparser.add_argument("--answers", type=Path, default=Path("arena/answers.json"))
    _model_options(arena_parser)
    eval_parser.add_argument("--report", type=Path, default=Path("arena/eval_report.md"))
    eval_parser.add_argument("--offline", action="store_true", help="Accepted for consistency. Evaluation uses local files.")
    serve_parser = commands.add_parser("serve", help="Start the local inbox and API.")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--emails", type=Path, help="Email JSONL. Defaults to local data or the bundled sample.")
    serve_parser.add_argument("--answers", type=Path, help="Optional precomputed arena answers.")
    _model_options(serve_parser)
    _model_options(commands.add_parser("mcp", help="Run the MCP stdio server."))
    args = parser.parse_args(argv)

    try:
        if args.command == "eval":
            metrics = evaluate.run(args.emails, args.gold, args.answers, args.report)
            print(f"Evaluated {metrics.total} emails. Category accuracy {metrics.correct}/{metrics.total} ({metrics.correct / metrics.total:.1%}).")
            print(f"Wrote {args.report}\n")
            print(args.report.read_text(encoding="utf-8"), end="")
            return 0
        client = LLMClient(offline=args.offline, cache_dir=args.cache_dir)
        if args.command == "arena":
            artifact = arena.run(args.emails, args.gold, args.answers, client, polish=args.polish)
            print(f"Triaged {len(artifact['answers'])} emails. Wrote {args.answers}")
        elif args.command == "serve":
            server.serve(args.host, args.port, args.emails, args.answers, client, polish=args.polish)
        else:
            mcp_server.serve(client, polish=args.polish)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"receipts: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
