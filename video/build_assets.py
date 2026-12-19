"""Fill the slide template with measured numbers and pick demo emails for the video.

Reads arena/eval_report.md, arena/holdout_eval_report.md and arena/answers.json,
writes video/slides.html and video/scenes.json. Every number on the slides comes
from those files; nothing is typed in by hand.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VID = ROOT / "video"


def metric(report: str, label: str) -> tuple[str, str]:
    m = re.search(rf"{label} was \*\*(\d+)/(\d+) \(([\d.]+)%\)\*\*", report)
    if not m:
        raise SystemExit(f"metric not found: {label}")
    return f"{float(m.group(3)):.0f}%", f"{m.group(1)}/{m.group(2)}"


def main() -> None:
    dev = (ROOT / "arena/eval_report.md").read_text()
    hold = (ROOT / "arena/holdout_eval_report.md").read_text()
    answers = json.loads((ROOT / "arena/answers.json").read_text())["answers"]
    emails = {e["id"]: e for e in map(json.loads, (ROOT / "data/emails.jsonl").read_text().splitlines())}
    gold = {g["id"]: g for g in map(json.loads, (ROOT / "data/gold.jsonl").read_text().splitlines())}

    h_acc, h_frac = metric(hold, "Category accuracy")
    d_acc, d_frac = metric(dev, "Category accuracy")
    h_rec, h_rec_frac = metric(hold, "Receipt verification passed for")
    h_abs, h_abs_frac = metric(hold, "The abstain rate")

    misses = []
    for a in answers:
        g = gold[a["id"]]
        expected = "needs_human" if g["should_abstain"] else g["category"]
        if a["category"] != expected:
            misses.append((expected, a["category"]))
    from collections import Counter
    rows = []
    for (exp, got), n in Counter(misses).most_common(3):
        why = {
            ("scam", "needs_human"): "Rules and model disagreed, so it went to a human instead of being blocked.",
            ("needs_human", "paid_deal"): "A hidden conflict (two budgets, unsigned versions) was not caught.",
        }.get((exp, got), "See the per-email list in the evaluation report.")
        rows.append(f"<tr><td>{n} × expected {exp}, got {got}</td><td>{why}</td></tr>")

    html = (VID / "slides.template.html").read_text()
    fill = {
        "{{N_EMAILS}}": str(len(answers)),
        "{{N_HOLDOUT}}": h_frac.split("/")[1],
        "{{CAT_ACC}}": h_acc,
        "{{RECEIPT_RATE}}": h_rec,
        "{{ABSTAIN_RATE}}": h_abs,
        "{{DEV_ACC}}": d_acc,
        "{{MISS_ROWS}}": "\n    ".join(rows),
    }
    for k, v in fill.items():
        html = html.replace(k, v)
    assert "{{" not in html, "unfilled placeholder"
    (VID / "slides.html").write_text(html)

    def pick(pred):
        for a in answers:
            if pred(a, gold[a["id"]]):
                return a, emails[a["id"]]
        raise SystemExit("no demo email found")

    paid, paid_e = pick(lambda a, g: a["category"] == "paid_deal" == g["category"] and not g["should_abstain"]
                        and 1 <= len(a.get("missing_terms") or []) <= 3)
    scam, scam_e = pick(lambda a, g: a["category"] == "scam" == g["category"])
    hold_a, hold_e = pick(lambda a, g: a["category"] == "needs_human" and g["should_abstain"])
    summary = {"dev": d_frac, "holdout": h_frac, "holdout_receipts": h_rec_frac, "holdout_abstain": h_abs_frac,
               "paid": paid["id"], "scam": scam["id"], "hold": hold_a["id"], "missing": paid.get("missing_terms")}
    (VID / "_work").mkdir(exist_ok=True)
    (VID / "_work/picks.json").write_text(json.dumps({
        "summary": summary,
        "paid_subject": paid_e.get("subject"), "scam_subject": scam_e.get("subject"), "hold_subject": hold_e.get("subject"),
        "paid_from": paid_e.get("from_name"), "hold_reason": hold_a.get("abstain_reason"),
    }, indent=1))
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
