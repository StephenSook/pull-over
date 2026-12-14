"""Check the manifests before loading any training audio."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import train  # noqa: E402


@pytest.fixture
def manifests(tmp_path, monkeypatch):
    monkeypatch.setattr(train, "DATA", tmp_path)
    monkeypatch.setattr(sys, "argv", ["train.py", "--out", str(tmp_path / "run")])

    def start(*args):
        raise RuntimeError("started sampling")

    monkeypatch.setattr(train, "Sampler", start)
    (tmp_path / "mixes").mkdir()
    (tmp_path / "splits.csv").write_text("split,path,sha256\ntrain,a.wav,aaa\nval,b.wav,bbb\nheldout,c.wav,ccc\n")
    (tmp_path / "mixes/manifest.csv").write_text(
        "split,path,fg_path,bg_path,sha256\nval,val.wav,b.wav#seg01,,ddd\nheldout,test.wav,c.wav,,eee\n")
    return tmp_path


@pytest.mark.parametrize("file,extra", [
    ("splits.csv", "heldout,a.wav,fff"),
    ("splits.csv", "train,copy.wav,ccc"),
    ("mixes/manifest.csv", "heldout,m.wav,a.wav,,fff"),
    ("mixes/manifest.csv", "heldout,m.wav,c.wav,a.wav#seg02,fff"),
    ("mixes/manifest.csv", "val,m.wav,c.wav#seg02,,fff"),
])
def test_split_overlap_stops_training(manifests, file, extra):
    with (manifests / file).open("a") as f:
        f.write(extra + "\n")
    with pytest.raises(ValueError, match="split"):
        train.main()


def test_matching_mix_inputs_reach_sampler(manifests):
    with pytest.raises(RuntimeError, match="started sampling"):
        train.main()
