"""A Pull Over film take (PO-T1, PO-T3 or PO-T4 in ~/dev/qnx-films/SHOTLIST.md), recorded as
the Long Night takes were.

The console pane is a real terminal recording: macOS `script -r` runs
tests/target/po_film_steps.py <take>, which prints each command as `$ <command>` and runs it
on the guest's serial console through tools/guest.py. tools/script_rec.py renders the
recording at 2x (2560 x 1440) with the times it was recorded with, under the label "Serial
console of the QNX guest, through the guest wrapper".

The dash pane (PO-T1 and PO-T4) is our own dash (web/'s built dash, served locally, live
mode, night theme) against the guest's bridge on 127.0.0.1:8090, recorded as PNG frames from
a headless Chromium at 2x while the console runs, plus a hold. Every time figure the dash
would show (the sound age, the time in a state) is replaced on the page by the words
"timing hidden" (QNX licence 4.6(i)); nothing else on the page is changed. The bridge's
state stream is read at the same time and kept, every object as received.

Private, git-ignored media go to <out>/<take_id>/: frames/*.png, concat.txt and take.mkv
(lossless FFV1, variable frame rate), console.script (the raw recording, whose record times
are a wall clock), console/ (its rendered frames and take.mkv) and marks.json (Mac wall-clock
marks of each step and frame). The evidence for the repo goes to evidence/film/<take_id>/:
take.json (commit, tree state, QEMU command, boot image and clip hashes, the steps in order),
console.txt (the decoded recording), console.sha256 (the raw recording's hash) and, with the
dash, stream.jsonl (the state objects as received, with t_ms from the first).

Needs Python Playwright and Pillow (run with a venv that has them) and ffmpeg.
Usage: <venv>/bin/python -I tests/target/film_take_po.py po-t1|po-t3|po-t4|po-t4b|po-t5|po-link <dash-dist> <out> [--hold S]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

WEB_PORT = 4192
BRIDGE = "http://127.0.0.1:8090"
LABEL = "Serial console of the QNX guest, through the guest wrapper"
DASH_TAKES = {"po-t1", "po-t4", "po-t4b", "po-t5", "po-link"}
# The clip each take plays: (path on the guest, file on the Mac). PO-T5 plays counted case r2's
# long siren (pinned in tests/target/prereg2_clips.sha256); the others the clip under music.
TAKE_CLIPS = {"po-t5": ("/tmp/po/prereg2/siren-long.wav", ROOT / ".private" / "prereg2" / "siren-long.wav")}
DEFAULT_CLIP = ("/tmp/po/clips/under-music.wav", None)

# Replaces every time figure in the page's text with "timing hidden", now and on every change.
MASK = r"""
(() => {
  const re = /\b\d+(?:\.\d+)?\s?(?:ms|s|min)\b(?:\s\d+\s?s\b)?/g;
  const fix = (root) => {
    if (!root) return;
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      re.lastIndex = 0;
      if (re.test(n.nodeValue)) { re.lastIndex = 0; n.nodeValue = n.nodeValue.replace(re, 'timing hidden'); }
    }
  };
  // The document itself: at this point its root element may not exist yet.
  new MutationObserver(() => fix(document.body)).observe(document,
    {subtree: true, childList: true, characterData: true});
  document.addEventListener('DOMContentLoaded', () => fix(document.body));
})();
"""


def read_stream(stop: threading.Event, sink: list) -> None:
    """The bridge's /state stream, every state object as received (as tests/target/wow.py)."""
    t0 = None
    while not stop.is_set():
        try:
            with urllib.request.urlopen(f"{BRIDGE}/state", timeout=5) as r:
                buf = b""
                while not stop.is_set():
                    chunk = r.read1(4096)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n\n" in buf:
                        event, buf = buf.split(b"\n\n", 1)
                        for line in event.split(b"\n"):
                            if line.startswith(b"data: "):
                                now = time.monotonic()
                                t0 = now if t0 is None else t0
                                obj = json.loads(line[6:])
                                sink.append({"t_ms": round((now - t0) * 1000),
                                             "recv_utc": datetime.now(timezone.utc).isoformat(), **obj})
        except OSError:
            time.sleep(0.5)


def write_concat(frames_dir: Path, times: list[float], end: float, path: Path) -> None:
    lines = []
    for i, t in enumerate(times):
        nxt = times[i + 1] if i + 1 < len(times) else end
        lines += [f"file 'frames/{i:05d}.png'", f"duration {max(nxt - t, 0.001):.3f}"]
    lines.append(f"file 'frames/{len(times) - 1:05d}.png'")
    path.write_text("\n".join(lines) + "\n")


def verdict(dash: bool, rc_steps: int | None, rc_console: int | None, rc_dash: int | None) -> int:
    """0 only when the steps passed and every video of the take was made (a dash take has two)."""
    return 0 if rc_steps == 0 and rc_console == 0 and (not dash or rc_dash == 0) else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("take", choices=["po-t1", "po-t3", "po-t4", "po-t4b", "po-t5", "po-link"])
    ap.add_argument("dist", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--hold", type=float, default=4.0)
    a = ap.parse_args(argv)
    dash = a.take in DASH_TAKES
    if dash and not (a.dist / "index.html").is_file():
        print(f"no dash build at {a.dist}")
        return 2
    take_id = f"{a.take}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    out = a.out / take_id
    (out / "frames").mkdir(parents=True)
    ev = ROOT / "evidence" / "film" / take_id
    ev.mkdir(parents=True)
    head, dirty = harness.git("rev-parse", "HEAD"), harness.code_state()
    qemu = harness.qemu_header()
    marks_file = out / "steps.jsonl"
    rec = out / "console.script"
    steps_cmd = ["script", "-q", "-r", str(rec), sys.executable, "-I", "tests/target/po_film_steps.py", a.take,
                 str(marks_file)]
    marks: list[dict] = []
    stream: list[dict] = []
    stop = threading.Event()
    srv = None
    rc_steps = rc_dash = None
    try:
        if not dash:
            marks.append({"name": "recording starts", "t": round(time.time(), 3)})
            term = subprocess.Popen(steps_cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            rc_steps = term.wait(timeout=600)
            term.stdin.close()
        else:
            from playwright.sync_api import sync_playwright

            srv = subprocess.Popen([sys.executable, "-m", "http.server", str(WEB_PORT), "--bind", "127.0.0.1",
                                    "--directory", str(a.dist)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            reader = threading.Thread(target=read_stream, args=(stop, stream), daemon=True)
            reader.start()
            time.sleep(1.0)
            with sync_playwright() as p:
                b = p.chromium.launch()
                ctx = b.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
                ctx.add_init_script(MASK)
                page = ctx.new_page()
                page.goto(f"http://127.0.0.1:{WEB_PORT}/?theme=night", wait_until="load")
                page.wait_for_timeout(3000)  # the dash connects and shows the guest's state
                frames: list[float] = []

                def frame() -> None:
                    t = time.time()
                    page.screenshot(path=str(out / "frames" / f"{len(frames):05d}.png"))
                    frames.append(t)
                    marks.append({"name": "frame", "n": len(frames) - 1, "t": round(t, 3)})

                marks.append({"name": "recording starts", "t": round(time.time(), 3)})
                frame()
                # `script -r` runs the steps in a pseudo-terminal and keeps each output chunk with
                # its time. stdin stays an open pipe, so no EOF reaches the session.
                proc = subprocess.Popen(steps_cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                while proc.poll() is None:
                    frame()
                rc_steps = proc.returncode
                proc.stdin.close()
                end = time.time() + a.hold
                while time.time() < end:
                    frame()
                marks.append({"name": "recording ends", "t": round(time.time(), 3)})
                b.close()
            write_concat(out / "frames", frames, time.time(), out / "concat.txt")
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt",
                                "-c:v", "ffv1", "-level", "3", "-pix_fmt", "bgr0", "-fps_mode", "vfr", "take.mkv"],
                               cwd=out)
            rc_dash = r.returncode
            print(f"dash take.mkv rc={rc_dash} frames={len(frames)}")
    finally:
        stop.set()
        if srv:
            srv.terminate()
    if marks_file.exists():
        marks += [json.loads(line) for line in marks_file.read_text().splitlines()]
    (out / "marks.json").write_text(json.dumps(sorted(marks, key=lambda m: m["t"]), indent=1) + "\n")
    text = subprocess.run([sys.executable, "-I", "tools/script_rec.py", "text", str(rec)], cwd=ROOT,
                          capture_output=True, text=True)
    (ev / "console.txt").write_text(text.stdout)
    digest = hashlib.sha256(rec.read_bytes()).hexdigest()
    (ev / "console.sha256").write_text(f"{digest}  console.script\n")
    line = f"python3 -I tests/target/po_film_steps.py {a.take}"
    rr = subprocess.run([sys.executable, "-I", "tools/script_rec.py", "render", str(rec), str(out / "console"),
                         "--command", line, "--label", LABEL], cwd=ROOT)
    if dash:
        with (ev / "stream.jsonl").open("w") as f:
            for o in stream:
                f.write(json.dumps(o) + "\n")
    clip_guest, clip = TAKE_CLIPS.get(a.take, DEFAULT_CLIP)
    clip = clip or harness.CLIPS["under-music.wav"]
    steps = [m["name"] for m in sorted(marks, key=lambda m: m["t"]) if m["name"] not in ("frame",)]
    (ev / "take.json").write_text(json.dumps({
        "take": a.take, "take_id": take_id, "commit": head, "code_under_test": dirty,
        "qemu": qemu.strip().splitlines(), "clip": {"guest": clip_guest, "source": clip.name,
                                                   "sha256": hashlib.sha256(clip.read_bytes()).hexdigest()},
        "console": {"command": line, "label": LABEL, "steps_rc": rc_steps, "render_rc": rr.returncode},
        "dash": {"url": f"http://127.0.0.1:{WEB_PORT}/?theme=night", "bridge": BRIDGE, "scale": 2,
                 "time_figures": "replaced by 'timing hidden'", "stream_objects": len(stream),
                 "encode_rc": rc_dash} if dash else None,
        "steps": steps,
    }, indent=2) + "\n")
    print(f"{take_id}: steps rc={rc_steps} console render rc={rr.returncode} evidence={ev.relative_to(ROOT)} media={out}")
    return verdict(dash, rc_steps, rr.returncode, rc_dash)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
