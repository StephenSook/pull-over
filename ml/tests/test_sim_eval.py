import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sim_eval  # noqa: E402


def test_median_lead_averages_the_two_middle_hits(tmp_path):
    path = tmp_path / "results.jsonl"
    rows = [dict(kind=kind, code="base", gate="on", ai="off", mode="headroom", drop=0,
                 group="song", ratio=0, onset=32, first_siren=32 + lead)
            for kind in ("pos", "alone") for lead in (5, 6, 9)]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    cells = [line.split("|")[-2].strip() for line in sim_eval.report(path).splitlines()
             if line.startswith("| base |")]
    assert cells == ["5.5", "5.5"]
