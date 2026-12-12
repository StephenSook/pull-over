"""The dev 'alone' group in detail (a siren in the microphone while the stereo writes a song the
microphone does not hear): when each build's first warning came against the onset, K = 8.

  python3 -I ml/alarms-ml2/eval/alone_detail.py <dev dir> <base po_sim> <new po_sim> tune|check [noref]

With "noref" the same microphone files run with no stereo reference (the stereo off).
Classifier hint on. Dev data only (ml/sim_eval.py build dev)."""
import collections
import concurrent.futures as cf
import json
import subprocess
import sys

D = sys.argv[1].rstrip("/") + "/"
base, new, part = sys.argv[2], sys.argv[3], sys.argv[4]
noref = len(sys.argv) > 5 and sys.argv[5] == "noref"
items = [json.loads(line) for line in open(D + "items.jsonl")]
items = [i for i in items if i["part"] == part and i.get("mode") in (None, "headroom")
         and i["group"] == "alone" and i["kind"] != "neg"]


def run(b, it):
    cmd = [b, "--mic", D + it["mic"], "--onset", str(it.get("onset", 32)), "--ai"]
    if it.get("ref") and not noref:
        cmd += ["--ref", D + it["ref"]]
    return json.loads(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1])


for name, b in (("base", base), ("new", new)):
    with cf.ThreadPoolExecutor(6) as ex:
        outs = list(ex.map(lambda it: run(b, it), items))
    c = collections.Counter()
    for it, o in zip(items, outs):
        f, on = o["first_siren"], it.get("onset", 32)
        if f is None or f < 0:
            c["none"] += 1
            continue
        d = f - on
        c["hit 0..8" if 0 <= d <= 8 else "near -8..-1" if -8 <= d < 0 else "early" if d < -8
          else "late 9..16" if d <= 16 else "late >16"] += 1
    print(f"{part} {'stereo off' if noref else 'stereo writes an unheard song'} {name}: n={len(items)} "
          + " ".join(f"{k}={v}" for k, v in sorted(c.items())))
