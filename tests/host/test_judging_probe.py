"""Tests for tools/judging_probe.py: the right pages pass, a wrong page fails."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import judging_probe  # noqa: E402

PNG = (ROOT / "web" / "site" / "public" / "art" / "og.png").read_bytes()


def _saved(tmp_path: Path) -> Path:
    """One small page per route, each carrying only its own expected string."""
    for r in judging_probe.load_table()["routes"]:
        (tmp_path / f"{r['name']}.html").write_text(f"<!doctype html><html><head>{r['expect']}</head></html>")
    (tmp_path / "og.png").write_bytes(PNG)
    return tmp_path


def test_right_pages_pass(tmp_path, capsys):
    assert judging_probe.main(["--saved", str(_saved(tmp_path))]) == 0
    assert "0 problem(s)" in capsys.readouterr().out


def test_a_route_serving_the_home_page_fails(tmp_path, capsys):
    d = _saved(tmp_path)
    (d / "how.html").write_bytes((d / "home.html").read_bytes())
    assert judging_probe.main(["--saved", str(d)]) == 1
    out = capsys.readouterr().out
    assert "FAIL /how/ (how)" in out
    assert "how: answered 200 but is not this page" in out


def test_a_missing_page_fails(tmp_path, capsys):
    d = _saved(tmp_path)
    (d / "judge.html").unlink()
    assert judging_probe.main(["--saved", str(d)]) == 1
    assert "judge: HTTP 404, want 200" in capsys.readouterr().out


def test_a_small_stub_instead_of_the_image_fails(tmp_path, capsys):
    d = _saved(tmp_path)
    (d / "og.png").write_bytes(b"<html>" + b"x" * 200 + b"</html>")
    assert judging_probe.main(["--saved", str(d)]) == 1
    assert "og: answered 200 but is not a PNG" in capsys.readouterr().out


def test_a_cut_short_png_fails(tmp_path, capsys):
    d = _saved(tmp_path)
    (d / "og.png").write_bytes(PNG[:2000])
    assert judging_probe.main(["--saved", str(d)]) == 1
    assert "og: PNG of 2000 bytes" in capsys.readouterr().out


def test_a_failed_fetch_is_not_a_pass(monkeypatch, capsys):
    monkeypatch.setattr(judging_probe, "fetch", lambda url: (0, b""))
    assert judging_probe.main(["--base", "http://127.0.0.1:9"]) == 1
    assert "HTTP 0, want 200" in capsys.readouterr().out


def _answers(monkeypatch, answers):
    """fetch_once gives these answers in order. Returns the list of pauses slept."""
    left, slept = list(answers), []
    monkeypatch.setattr(judging_probe, "fetch_once", lambda url: left.pop(0))
    monkeypatch.setattr(judging_probe.time, "sleep", slept.append)
    return slept


def test_a_short_outage_is_asked_again(monkeypatch):
    slept = _answers(monkeypatch, [(0, b""), (502, b""), (200, b"page")])
    assert judging_probe.fetch("http://x") == (200, b"page")
    assert slept == [5, 20]


def test_a_lasting_outage_still_fails(monkeypatch):
    slept = _answers(monkeypatch, [(503, b"")] * 3)
    assert judging_probe.fetch("http://x") == (503, b"")
    assert slept == [5, 20]


def test_a_missing_page_is_not_asked_again(monkeypatch):
    slept = _answers(monkeypatch, [(404, b"")])
    assert judging_probe.fetch("http://x") == (404, b"")
    assert slept == []
