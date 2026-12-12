"""Capture the deployed player without changing the DOM or injecting any state."""

import hashlib
import json
from datetime import datetime, timezone

SITE = "https://pull-over-web.vercel.app"
DASH = SITE + "/dash/?replay=1"
REPLAY = "wow-final.steps.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def capture(browser, root, work):
    folder = root / "web/site/public/evidence/replays"
    entry = json.loads((folder / "index.json").read_text())["replays"][0]
    require(
        entry["file"] == REPLAY and not entry["placeholder"], "Review default replay"
    )
    record = entry["recorded"]
    require(
        digest((root / record["path"]).read_bytes()) == record["sha256"],
        "Stream changed",
    )
    page = browser.new_page(
        viewport={"width": 1350, "height": 975}, device_scale_factor=2
    )
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    require(page.goto(SITE, wait_until="networkidle").ok, "Home page unavailable")
    tokens = page.evaluate("""() => {
      const css = getComputedStyle(document.documentElement)
      return ['ink','signal','font-body','font-display','font-hand'].map(
        k => css.getPropertyValue('--'+k).trim())
    }""")
    print("Site tokens", tokens)
    require(tokens[:2] == ["#0a1633", "#ffd400"], "Site palette changed")
    # Control only the replay clock. Let the player fetch and paint its own steps.
    page.clock.install(time=datetime(2026, 1, 1, tzinfo=timezone.utc))
    page.clock.pause_at(datetime(2026, 1, 2, tzinfo=timezone.utc))
    with page.expect_response(lambda r: r.url.endswith("/" + REPLAY)) as loaded:
        require(page.goto(DASH, wait_until="networkidle").ok, "Dash unavailable")
    response = loaded.value
    require(
        response.ok
        and digest(response.body())
        == entry["sha256"]
        == digest((folder / REPLAY).read_bytes()),
        "Deployed replay differs from repo",
    )
    steps = response.json()["steps"]
    screen = page.locator("#screen")
    page.evaluate("document.fonts.ready")
    targets = {
        ("LISTENING", "OK"): "listening",
        ("SIREN", "OK"): "siren",
        ("CLEARING", "OK"): "clearing",
        ("SIREN", "LOST"): "lost",
    }
    texts = {}
    for index, step in enumerate(steps, 1):
        pos = f"Step {index} of {len(steps)}"
        for _ in range(20):
            page.clock.run_for(250)
            if page.locator("#rp-pos").inner_text() == pos:
                break
        else:
            raise ValueError(f"Player did not show {pos}")
        name = targets.pop((step["state"], step["ref"]), None)
        if not name:
            continue
        page.evaluate("document.fonts.ready")
        label = screen.locator(".po-dash__word").inner_text()
        require(
            label == step["state"]
            and step["ref"] in screen.locator(".po-dash__facts").inner_text(),
            f"Wrong frame at {pos}",
        )
        # Omit the entire sound freshness strip, even the qualitative indicators.
        clip = screen.bounding_box()
        clip["height"] = (
            screen.locator(".po-dash__facts").bounding_box()["y"] - clip["y"]
        )
        if label == "SIREN":
            # Trim the outer white border. Keep both replay chips.
            clip["x"] += 18
            clip["width"] -= 36
            clip["y"] += 18
            clip["height"] -= 18
        text = screen.evaluate("""e => Array.from(e.children)
            .filter(c => !c.hidden && !c.matches('.po-dash__facts,.vh,[aria-live]'))
            .map(c => c.innerText).join(' ')""")
        require(
            "REPLAY" in text and (label != "SIREN" or "PULL OVER RIGHT" in text), text
        )
        texts[name] = text
        page.screenshot(path=work / (name + ".png"), clip=clip)
        print(name, step["seq"], text.splitlines())
        if not targets:
            break
    require(not targets and not errors, (targets, errors))
    page.close()
    return texts
