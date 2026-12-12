#!/usr/bin/env python3
"""Search Freesound (CC0 filter) for lane PO-ML3's new test clips; titles and ids only.

  python3 -I ml/alarms-ml3/search.py ml/alarms-ml3/candidates.csv

Runs every query below on pages 1 and 2 of Freesound's search with the licence filter
"Creative Commons 0", and writes each result in order (group, query, page, rank, id, author,
title). Fetches no audio and runs no detector. No login. Paced at one request every 3 s.
Groups: car (car alarms), other (other non-siren alarms), siren (emergency-vehicle sirens, for
recall).
"""
import csv, html, re, sys, time, urllib.parse, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (research client)"}
QUERIES = {
    "car": ["car alarm", "vehicle alarm", "car alarm going off", "auto alarm", "car security alarm",
            "car alarm chirp", "motorcycle alarm"],
    "other": ["reversing alarm", "reverse beeper", "reversing beeps", "backup alarm", "truck backing up",
              "forklift beep", "smoke alarm", "smoke detector beep", "carbon monoxide alarm", "fire alarm",
              "alarm clock", "alarm clock beep", "digital alarm clock", "alarm beep", "beeping alarm",
              "house alarm", "burglar alarm", "intruder alarm", "security alarm", "shop alarm",
              "kitchen timer", "timer alarm", "watch alarm", "door alarm", "evacuation alarm", "klaxon",
              "buzzer alarm", "railroad crossing bell", "level crossing", "pedestrian crossing beep"],
    "siren": ["ambulance siren", "police siren", "fire truck siren", "fire engine siren", "siren passing",
              "emergency vehicle siren", "two tone siren", "wail siren", "yelp siren", "siren driving by"],
}
LINK = re.compile(r'<a [^>]*href="/people/([^/"]+)/sounds/(\d+)/"[^>]*title="([^"]*)"')

rows = []
for group, queries in QUERIES.items():
    for q in queries:
        for page in (1, 2):
            url = ("https://freesound.org/search/?q=" + urllib.parse.quote_plus(q)
                   + "&f=license%3A%22Creative+Commons+0%22&page=" + str(page))
            try:
                h = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read().decode("utf8", "replace")
            except Exception as e:  # a page past the last one, or a network error: recorded, not hidden
                print(group, q, page, "error", e, flush=True)
                rows.append({"group": group, "query": q, "page": page, "rank": "", "id": "", "author": "",
                             "title": f"ERROR {e}"})
                time.sleep(3)
                continue
            found = 0
            seen = set()
            for m in LINK.finditer(h):
                author, sid, title = m.group(1), m.group(2), html.unescape(m.group(3))
                if sid in seen:
                    continue
                seen.add(sid)
                found += 1
                rows.append({"group": group, "query": q, "page": page, "rank": found, "id": sid, "author": author,
                             "title": title})
            print(group, q, page, found, flush=True)
            time.sleep(3)
            if found == 0:
                break
with open(sys.argv[1], "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["group", "query", "page", "rank", "id", "author", "title"])
    w.writeheader()
    w.writerows(rows)
print(len(rows), "rows")
