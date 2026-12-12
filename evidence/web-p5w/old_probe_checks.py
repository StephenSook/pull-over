# The checks the old judging-probe.yml made (main at 199d12a), applied to saved files:
# HTTP 200 for each page and for /art/og.png, and the home page contains "Pull Over".
# A saved file stands for an HTTP 200; a missing file for a 404.
import sys
from pathlib import Path
d = Path(sys.argv[1])
fail = 0
for name, path in [("home", "/"), ("evidence", "/evidence/"), ("how", "/how/"), ("app", "/app/"), ("judge", "/judge/"), ("dash", "/dash/")]:
    code = 200 if (d / f"{name}.html").is_file() else 404
    print(f"{code} {path}")
    fail |= code != 200
code = 200 if (d / "og.png").is_file() else 404
print(f"{code} /art/og.png")
fail |= code != 200
if "Pull Over" in (d / "home.html").read_text():
    print("home page names the project")
else:
    print("home page is missing: Pull Over"); fail = 1
sys.exit(fail)
