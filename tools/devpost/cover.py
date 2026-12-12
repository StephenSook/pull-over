"""Render the Devpost cover and the YouTube thumbnail from slide 1.

Run after build.py. The red card is cut from docs/devpost/gallery-01-title.png,
which is a capture of the deployed dash replay. It keeps its REPLAY label.
No generated art is used.
"""

import argparse
import shutil
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/devpost"

CSS = """@font-face{font-family:Inter;src:url(inter.woff2) format("woff2-variations");font-weight:100 900}
*{box-sizing:border-box;margin:0;padding:0}
body{position:relative;overflow:hidden;font-family:Inter,sans-serif;color:#fff;
background:radial-gradient(120% 120% at 80% 40%,#14254d 0%,#0a1633 55%,#060d22 100%)}
.rule{position:absolute;height:8px;border-radius:4px;background:#ffd400}
.name{position:absolute;font-weight:800;letter-spacing:-.04em;line-height:.95;white-space:nowrap}
.tag{position:absolute;font-weight:700;color:#ffd400;letter-spacing:-.02em;white-space:nowrap}
.line{position:absolute;font-weight:500;color:#dfe7f5;line-height:1.35;white-space:nowrap}
.foot{position:absolute;font-weight:500;color:#9fb0d0}
.card{position:absolute;filter:drop-shadow(0 18px 40px rgba(0,0,0,.45))}"""

BOARDS = {
    "thumbnail-3x2": (
        1200,
        800,
        2,
        """<div class="rule" style="left:64px;top:186px;width:84px"></div>
<div class="name" style="left:60px;top:212px;font-size:112px">Pull Over</div>
<div class="tag" style="left:64px;top:346px;font-size:44px">See the siren.</div>
<div class="line" style="left:64px;top:416px;font-size:23px">A siren warning for Deaf and<br>hard-of-hearing drivers, on QNX&nbsp;8.0.</div>
<img class="card" src="card.png" style="left:610px;top:236px;width:546px">
<div class="foot" style="left:64px;top:736px;font-size:18px">Prototype, not for real-world use. Bench replay of a recorded siren.</div>""",
    ),
    "youtube-thumbnail": (
        1280,
        720,
        1,
        """<div class="rule" style="left:64px;top:150px;width:96px"></div>
<div class="name" style="left:58px;top:178px;font-size:150px">Pull Over</div>
<div class="tag" style="left:64px;top:356px;font-size:60px">See the siren.</div>
<img class="card" src="card.png" style="left:640px;top:330px;width:580px">
<div class="foot" style="left:64px;top:660px;font-size:20px">Prototype, not for real-world use</div>""",
    ),
}


def cut_card(slide, out):
    """Find the red dash card on slide 1 and round its corners."""
    with Image.open(slide) as im:
        rgb = im.convert("RGB")
    px = rgb.load()
    w, h = rgb.size
    hits = [
        (x, y)
        for y in range(0, h, 2)
        for x in range(w // 3, w, 2)
        if px[x, y][0] > 140 and px[x, y][1] < 40 and px[x, y][2] < 60
    ]
    if len(hits) < 10000:
        raise SystemExit("Red dash card not found on slide 1")
    xs, ys = zip(*hits)
    card = rgb.crop((min(xs), min(ys), max(xs) + 1, max(ys) + 1)).convert("RGBA")
    mask = Image.new("L", card.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, card.size[0] - 1, card.size[1] - 1), 44, fill=255
    )
    card.putalpha(mask)
    card.save(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inter", type=Path, required=True)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        work = Path(tmp)
        shutil.copyfile(args.inter, work / "inter.woff2")
        cut_card(OUT / "gallery-01-title.png", work / "card.png")
        browser = pw.chromium.launch(executable_path=args.chromium)
        for name, (w, h, scale, body) in BOARDS.items():
            src = work / f"{name}.html"
            src.write_text(
                f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
                f"<style>{CSS}</style></head>"
                f'<body style="width:{w}px;height:{h}px">{body}</body></html>'
            )
            page = browser.new_page(
                viewport={"width": w, "height": h}, device_scale_factor=scale
            )
            page.goto(src.as_uri())
            page.evaluate("document.fonts.ready")
            if not page.evaluate("document.fonts.check('800 40px Inter')"):
                raise SystemExit("Inter did not load")
            page.screenshot(path=str(OUT / f"{name}.png"))
            page.close()
            print(name, Image.open(OUT / f"{name}.png").size)
        browser.close()


if __name__ == "__main__":
    main()
