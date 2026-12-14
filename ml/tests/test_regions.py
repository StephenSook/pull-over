import csv
from pathlib import Path


def test_region_notes_are_single_fields():
    with (Path(__file__).resolve().parents[1] / "fresh/regions.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows
    assert [row["id"] for row in rows if None in row or not row["note"]] == []
