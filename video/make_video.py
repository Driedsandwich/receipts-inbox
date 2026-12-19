"""Record the demo video: narrated scenes over a live run of the local app.

Each scene has narration text and a list of browser steps. The narration is
synthesised with macOS `say`, the page is recorded with Playwright at 1280x800,
and ffmpeg places each narration clip at the moment its scene started.

Usage: python video/make_video.py video/scenes.json out.mp4
The app must already be running (python -m receipts serve --offline --port 8538).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

WORK = Path(__file__).parent / "_work"
VOICE = "Samantha"
RATE = "178"


def tts(text: str, out: Path) -> float:
    aiff = out.with_suffix(".aiff")
    subprocess.run(["say", "-v", VOICE, "-r", RATE, "-o", str(aiff), text], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "48000", "-ac", "2", str(out)], check=True)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        check=True, capture_output=True, text=True,
    )
    return float(probe.stdout.strip())


def run_step(page, step: dict) -> None:
    kind = step["do"]
    if kind == "goto":
        page.goto(step["url"].replace("SLIDES", (Path(__file__).parent / "slides.html").as_uri()))
    elif kind == "click":
        page.locator(step["sel"]).first.click()
    elif kind == "hover":
        page.locator(step["sel"]).first.hover()
    elif kind == "fill":
        page.locator(step["sel"]).first.fill(step["text"])
    elif kind == "scroll":
        page.locator(step["sel"]).first.evaluate(f"e => e.scrollBy(0, {int(step['y'])})")
    elif kind == "eval":
        page.evaluate(step["js"])
    elif kind == "wait":
        pass
    page.wait_for_timeout(int(step.get("ms", 600)))


def main(scenes_path: str, out_path: str) -> None:
    WORK.mkdir(exist_ok=True)
    scenes = json.loads(Path(scenes_path).read_text())
    for i, scene in enumerate(scenes):
        scene["audio"] = str(WORK / f"s{i:02d}.wav")
        scene["dur"] = tts(scene["say"], Path(scene["audio"]))

    starts: list[float] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 800},
                                  record_video_dir=str(WORK), record_video_size={"width": 1280, "height": 800})
        page = ctx.new_page()
        t0 = time.monotonic()
        for scene in scenes:
            begin = time.monotonic()
            starts.append(begin - t0)
            for step in scene.get("steps", []):
                run_step(page, step)
            left = scene["dur"] + float(scene.get("pad", 0.6)) - (time.monotonic() - begin)
            if left > 0:
                page.wait_for_timeout(int(left * 1000))
        total = time.monotonic() - t0
        video_path = page.video.path()
        ctx.close()
        browser.close()

    inputs = ["-i", str(video_path)]
    filters = []
    for i, scene in enumerate(scenes):
        inputs += ["-i", scene["audio"]]
        ms = int(starts[i] * 1000)
        filters.append(f"[{i + 1}:a]adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(scenes)))
    filters.append(f"{mix}amix=inputs={len(scenes)}:normalize=0[aout]")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters),
         "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.2f}", out_path],
        check=True,
    )
    (WORK / "timeline.json").write_text(json.dumps(
        [{"scene": s.get("name"), "start": round(st, 2), "dur": round(s["dur"], 2)} for s, st in zip(scenes, starts)], indent=1))
    print(f"wrote {out_path} ({total:.1f}s)")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
