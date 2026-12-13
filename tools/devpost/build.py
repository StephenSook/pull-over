"""Render and verify every board before replacing anything under docs/devpost."""

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path

from boards import boards
from capture import capture, digest, require
from PIL import Image
from playwright.sync_api import sync_playwright
from results import CURRENT, PENDING

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "docs/devpost"
BAD = re.compile(
    r"[;\u2013\u2014\u2018\u2019\u201c\u201d]|\b\d+(?:\.\d+)?\s*(?:ms|seconds?|fps)\b",
    re.IGNORECASE,
)
PHONE_HASH = "5a912b819f3736349d90ea33e6b914d5a85a216dd3604f433e1d541a5d836908"

DRAW = """async source => {
  mermaid.initialize({startOnLoad:false, securityLevel:'loose'})
  const box = document.querySelector('.diagram')
  box.innerHTML = (await mermaid.render('graph',source)).svg
  const svg = box.querySelector('svg')
  for (const a of ['style','width','height']) svg.removeAttribute(a)
  await document.fonts.ready
}"""

CHECK = """() => {
  const all = s => [...document.querySelectorAll(s)]
  const rect = e => e.getBoundingClientRect()
  const failures = []
  const within = (r,b) => r.left >= b.left-1 && r.right <= b.right+1 &&
                         r.top >= b.top-1 && r.bottom <= b.bottom+1
  for(const e of all('body *:not(script,style,svg *)')) {
    if(!within(rect(e),rect(document.body))) failures.push('outside page: '+e.outerHTML.slice(0,60))
    if(e.matches('main *') && !within(rect(e),rect(document.querySelector('main'))))
      failures.push('outside main: '+e.outerHTML.slice(0,60))
    if(e.matches('h1,h2,h3,p,.lab,.key,.proof,.big,footer,.note') &&
       (e.scrollWidth>e.clientWidth+1 || e.scrollHeight>e.clientHeight+1))
      failures.push('text overflow: '+e.innerText)
  }
  for (const e of all('.node')) {
    const box = rect(e.querySelector('rect'))
    const label = e.querySelector('foreignObject')
    if(!within(rect(label),box) || !within(box,rect(document.querySelector('.diagram'))))
      failures.push('node overflow: '+label.textContent)
    const range = document.createRange()
    range.selectNodeContents(label.firstElementChild)
    if([...range.getClientRects()].some(r=>!within(r,box)))
      failures.push('label overflow: '+label.textContent)
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  let text = [], node
  while(node=walker.nextNode()) if(!node.parentElement.closest('script,style')) text.push(node.nodeValue)
  return [failures,text.join(' ')]
}"""


def check_text(name, text):
    match = BAD.search(text)
    require(not match, f"{name}: forbidden text {match}")


def render(browser, work, spec, captures):
    html = work / "board.html"
    html.write_text(spec.html(), encoding="utf-8")
    page = browser.new_page(
        viewport={"width": 1200, "height": spec.height}, device_scale_factor=2
    )
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(html.as_uri())
    page.evaluate("document.fonts.ready")
    require(
        page.evaluate("""() => document.fonts.size && [...document.fonts].every(f=>f.status==='loaded')
        && [...document.images].every(i=>i.complete && i.naturalWidth>0)"""),
        spec.name,
    )
    node = page.locator(".diagram")
    if node.count():
        name = node.get_attribute("data-name")
        source = (ROOT / "docs/diagrams" / (name + ".mmd")).read_text()
        if name == "architecture":
            # The gallery also shows the optional live sound path.
            label = "Recorded audio<br/>MsgSendPulse"
            require(source.count(label) == 1, "Check the mic label in the diagram")
            source = source.replace(label, "Live or recorded<br/>MsgSendPulse")
        page.add_script_tag(path=work / "mermaid.min.js")
        page.evaluate(DRAW, source)
        require(page.locator(".node").count() == source.count("<b>"), name)
    issues, text = page.evaluate(CHECK)
    for key in page.locator("img").evaluate_all("els=>els.map(e=>e.alt)"):
        text += " " + captures[key]
    check_text(spec.name, text + " " + spec.caption)
    require(not errors and not issues, (spec.name, errors, issues))
    png = work / (spec.name + ".png")
    page.screenshot(path=png)
    page.close()
    with Image.open(png) as image:
        image.load()
        require(image.format == "PNG" and image.size == (2400, spec.height * 2), png)
    print(png.name, image.size, png.stat().st_size, "bytes")
    return png


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inter", type=Path, required=True)
    parser.add_argument("--mermaid", type=Path, required=True)
    parser.add_argument("--chromium")
    parser.add_argument(
        "--results-dir",
        default=CURRENT,
        help="Repo-relative build 3 directory. The chart also requires build 2.",
    )
    parser.add_argument(
        "--require-final", action="store_true", help="Fail if evidence is pending"
    )
    args = parser.parse_args()
    folder = (ROOT / args.results_dir).resolve()
    require(folder.is_relative_to(ROOT / "evidence"), "Use an evidence directory")
    specs = list(boards(ROOT, folder))
    names = {s.name for s in specs}
    require(len(names) == len(specs), "Duplicate filenames")
    for reason, affected in PENDING.items():
        require(set(affected) <= names, affected)
        print("PENDING", reason, *affected)
    require(
        not args.require_final or not PENDING,
        "Review pending evidence before final export",
    )
    captions = {s.name: s.caption for s in specs if s.name.startswith("gallery-")}
    require(
        10 <= len(captions) <= 13 and 4 <= len(specs) - len(captions) <= 6,
        "Board count",
    )
    require(
        all(
            0 < len(c) <= 140 and re.search(r"\b(I|my)\b", c, re.IGNORECASE)
            for c in captions.values()
        )
        and sum(c.lower().startswith("my ") for c in captions.values()) <= 3,
        captions,
    )
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        work = Path(tmp)
        shutil.copyfile(args.inter, work / "inter.woff2")
        shutil.copyfile(args.mermaid, work / "mermaid.min.js")
        shutil.copyfile(HERE / "boards.css", work / "boards.css")
        phone = ROOT / "evidence/android/live-siren-2.png"
        require(
            digest(phone.read_bytes()) == PHONE_HASH,
            "Inspect new phone capture before cropping",
        )
        # Same screen as the evidence. Exclude Android status and sound age.
        with Image.open(phone) as im:
            im.crop((28, 155, 1052, 1925)).save(work / "phone.png")
        browser = pw.chromium.launch(executable_path=args.chromium)
        captures = capture(browser, ROOT, work)
        captures["phone"] = "REPLAY SIREN PULL OVER RIGHT Wail."
        outputs = [render(browser, work, spec, captures) for spec in specs]
        browser.close()
        index = ["| Image | Pixels | Bytes | Source |", "|---|---|---:|---|"]
        for spec, png in zip(specs, outputs):
            index.append(
                f"| [{png.name}]({png.name}) | 2400x{spec.height * 2} | {png.stat().st_size:,} | "
                f"{spec.detail or spec.source} |"
            )
        readme = (
            (HERE / "index.template.txt").read_text().replace("<!-- files -->", "\n".join(index))
        )
        (work / "README.md").write_text(readme)
        (work / "captions.json").write_text(json.dumps(captions, indent=2) + "\n")
        OUT.mkdir(parents=True, exist_ok=True)
        for file in [*outputs, work / "README.md", work / "captions.json"]:
            shutil.copyfile(file, OUT / file.name)
        print(
            f"Verified {len(outputs)} images, {len(captions)} captions, longest {max(map(len, captions.values()))}"
        )


if __name__ == "__main__":
    main()
