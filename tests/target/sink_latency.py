#!/usr/bin/env python3
"""How late does the Mac speaker play what the guest's stereo sends? (rig check, Mac only)

  python3 -I tests/target/sink_latency.py [--sink host/sink.py] [--max-delay 1.0]
  python3 -I tests/target/sink_latency.py --selftest     the scorer on made-up recordings only
  python3 -I tests/target/sink_latency.py --rescore DIR  score a recording kept with --save DIR

Plays 10 short 1 kHz clicks at uneven times (CLICKS) through `--sink` (default host/sink.py,
the stereo stand-in that tests/target/live.py uses) from a stand-in for tunes that sends 64 ms
blocks at real time, records the room with host/mic16k.swift, and finds the one delay (0 to
8 s, in 10 ms steps) at which a click starts within 20 ms of every click sent. The uneven
spacing (on no common grid) makes that delay unique; when more than one delay fits, the run
fails. The delay printed is the median of the matched clicks' own delays, and includes the
microphone's own. Only the Mac is involved (no guest, no QNX part). The speaker is unmuted for
the run and its mute is put back after. The caller holds the shared Mac audio lock. With
--save DIR the recording (room.wav) and the frames the clicks were sent at (sent.txt) are
kept in DIR (a private folder: a room recording is never committed), so the run can be
scored again with --rescore.

Exit 0 when all 10 clicks were heard at that one delay and it is at most --max-delay seconds
(the listener finds the stereo's delay only within about 2 s), 1 otherwise.
"""
from __future__ import annotations

import argparse
import math
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host"))
import framed_send  # noqa: E402  (builds mic16k)
import macaudio  # noqa: E402

RATE = 16000
BLOCK = 1024
SPEAKER = "MacBook Pro Speakers"
MIC = "MacBook Pro Microphone"
PORT = 7099


CLICKS = (0.0, 1.037, 2.311, 3.173, 4.709, 5.663, 7.051, 7.929, 9.417, 10.273)  # seconds into the stream
LENGTH = 11  # seconds of stream


def click_stream() -> bytes:
    """Silence with a 20 ms 1 kHz burst (-12 dBFS) at each time in CLICKS."""
    n = LENGTH * RATE
    out = [0] * n
    for t in CLICKS:
        start = round(t * RATE)
        for i in range(RATE // 50):
            out[start + i] = round(8192 * math.sin(2 * math.pi * 1000 * i / RATE))
    return struct.pack(f"<{n}h", *out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sink", default=str(ROOT / "host" / "sink.py"))
    ap.add_argument("--max-delay", type=float, default=1.0)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--save", help="keep the recording and the sent frames in this folder")
    ap.add_argument("--rescore", help="score a recording kept with --save")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.rescore:
        with wave.open(str(Path(a.rescore) / "room.wav"), "rb") as w:
            x = struct.unpack(f"<{w.getnframes()}h", w.readframes(w.getnframes()))
        sent = [int(v) for v in (Path(a.rescore) / "sent.txt").read_text().split()]
        bad = sent_mismatch(sent)
        if bad:
            print(f"recording {a.rescore}: refused: sent.txt {bad}")
            return 2
        print(f"recording {a.rescore}:")
        return report(score(x, sent), a.max_delay)
    pcm = click_stream()
    spk = macaudio.coreaudio_device(SPEAKER)
    was_muted = macaudio.output_mute(spk)
    mic = subprocess.Popen([str(framed_send.mic16k()), MIC], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    got = bytearray()
    starts: list[float] = []  # earliest wall time the first mic sample can have been captured

    def read() -> None:
        while True:
            b = os.read(mic.stdout.fileno(), 65536)
            if not b:
                return
            got.extend(b)
            starts.append(time.monotonic() - len(got) / 2 / RATE)

    threading.Thread(target=read, daemon=True).start()
    sink = subprocess.Popen([sys.executable, "-I", a.sink, "--wav", os.devnull, "--play", "--device", SPEAKER,
                             "--port", str(PORT), "--seconds", str(LENGTH + 5)], stdout=subprocess.PIPE, text=True)
    t0 = 0.0
    try:
        macaudio.output_mute(spk, False)
        while "waiting for the guest" not in (sink.stdout.readline() or "waiting for the guest"):
            pass
        time.sleep(1.0)
        with socket.create_connection(("127.0.0.1", PORT)) as s:
            s.sendall(b"POPCM001\x01")
            t0 = time.monotonic()
            for k in range(len(pcm) // (2 * BLOCK)):
                delay = t0 + k * BLOCK / RATE - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                s.sendall(pcm[k * 2 * BLOCK:(k + 1) * 2 * BLOCK])
        sink.communicate(timeout=30)
        time.sleep(1.0)
    finally:
        mic.terminate()
        mic.wait()
        macaudio.output_mute(spk, was_muted)
    print(f"speaker mute put back: mute={int(macaudio.output_mute(spk))}")
    t_first = min(starts)
    n = len(got) // 2
    x = struct.unpack(f"<{n}h", bytes(got[: n * 2]))
    # Frame (10 ms) of the recording at which click c was sent (the stream's sample s is due at
    # t0 + s / RATE: it is sent paced to that).
    sent = [round((t0 + t - t_first) * 100) for t in CLICKS]
    if a.save:
        keep = Path(a.save)
        keep.mkdir(parents=True, exist_ok=True)
        with wave.open(str(keep / "room.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(bytes(got[: n * 2]))
        (keep / "sent.txt").write_text(" ".join(map(str, sent)) + "\n")
        print(f"recording kept: {n} samples, sent frames {len(sent)}")
    print(f"sink {a.sink}:")
    return report(score(x, sent), a.max_delay)


def sent_mismatch(sent: list[int]) -> str:
    """Why a kept sent.txt cannot be this harness's click times ("" if it can): one frame per
    click, starting at or after the recording's start, and each the rounding of one common
    start time plus the click's time (the harness writes round((t0 + t - t_first) * 100)), so
    some start B must round to every frame: sent[i] - 0.5 <= B + 100 * CLICKS[i] < sent[i] + 0.5."""
    if len(sent) != len(CLICKS):
        return f"holds {len(sent)} frames, not {len(CLICKS)}"
    if sent[0] < 0:
        return "starts before the recording"
    lo = max(v - 100 * t - 0.5 for v, t in zip(sent, CLICKS))
    hi = min(v - 100 * t + 0.5 for v, t in zip(sent, CLICKS))
    if lo > hi + 1e-9:
        return "the frames are not one start time plus the clicks' times"
    return ""


def score(x: "list[int] | tuple[int, ...]", sent: list[int]) -> dict:
    """The clicks in a 16 kHz recording. `sent`: the frame (10 ms) at which each was sent."""
    # The click's 1 kHz power in 10 ms frames (Goertzel). A frame is loud when it is 30 times
    # the recording's median 1 kHz power; a click starts where a loud run starts.
    frame = RATE // 100
    coeff = 2 * math.cos(2 * math.pi * 1000 / RATE)
    power = []
    for f in range(len(x) // frame):
        s1 = s2 = 0.0
        for v in x[f * frame:(f + 1) * frame]:
            s1, s2 = v + coeff * s1 - s2, s1
        power.append(s1 * s1 + s2 * s2 - coeff * s1 * s2)
    floor = sorted(power)[len(power) // 2] if power else 0.0
    loud = [p > 30 * floor and p > 1e6 for p in power]
    starts = [f for f in range(len(loud)) if loud[f] and (f == 0 or not loud[f - 1])]

    def near(c: int, lag: int) -> list[int]:
        return [f for f in starts if abs(f - (sent[c] + lag)) <= 2]

    counts = [sum(bool(near(c, lag)) for c in range(len(sent))) for lag in range(0, 801)]
    best = max(counts)
    fits = [lag for lag, k in enumerate(counts) if k == best]
    # At every delay that fits, each click must have exactly one click start within 20 ms, and
    # the same one: a second start, or another start matched at another fitting delay, makes
    # the match ambiguous. The delay is the median of the matched starts' own delays.
    assigned = None
    one = True
    for lag in fits:
        found = [near(c, lag) for c in range(len(sent))]
        if any(len(f) != 1 for f in found):
            one = False
            break
        here = [f[0] for f in found]
        if assigned is not None and here != assigned:
            one = False
            break
        assigned = here
    delays = sorted(f - sent[c] for c, f in enumerate(assigned)) if one and assigned else []
    n = len(delays)
    delay = None if n == 0 else (delays[(n - 1) // 2] + delays[n // 2]) / 200
    return {"clicks": len(sent), "starts": len(starts), "best": best,
            "unique": fits[-1] - fits[0] <= 4 and one, "fits": (fits[0], fits[-1]), "delay": delay}


def report(r: dict, max_delay: float) -> int:
    print(f"clicks sent {r['clicks']}, click starts in the recording {r['starts']}")
    print(f"most clicks matched at one delay: {r['best']} of {r['clicks']}; delays that fit "
          f"{r['fits'][0] / 100:.2f} to {r['fits'][1] / 100:.2f} s ({'one' if r['unique'] else 'MORE THAN ONE'})")
    if r["delay"] is not None:
        print(f"delay (median of the matched clicks): {r['delay']:.3f} s after sending")
    ok = r["best"] == r["clicks"] and r["unique"] and r["delay"] is not None and r["delay"] <= max_delay
    print(f"{'PASS' if ok else 'FAIL'}: all clicks heard at one delay of at most {max_delay:.2f} s")
    return 0 if ok else 1


def selftest() -> int:
    """The scorer on made-up recordings: clean clicks delayed by known amounts, and a sound that
    is not the clicks (1 kHz bursts every 100 ms). Exit 0 when every verdict is the expected one."""
    pcm = struct.unpack(f"<{LENGTH * RATE}h", click_stream())
    lead = RATE  # 1 s of room before the first click is sent
    sent = [round((lead / RATE + t) * 100) for t in CLICKS]
    bad = 0
    for delay, want_pass in ((0.25, True), (0.99, True), (1.02, False), (4.2, False)):
        d = lead + round(delay * RATE)
        x = [0] * d + list(pcm) + [0] * (8 * RATE)
        print(f"-- clicks delayed {delay:.2f} s (expect {'PASS' if want_pass else 'FAIL'})")
        r = score(x, sent)
        bad += (report(r, 1.0) == 0) != want_pass or abs((r["delay"] or -9) - delay) > 0.011
    # The same 1.02 s clicks with a second, earlier start 40 ms before six of them: ambiguous.
    burst = [round(8192 * math.sin(2 * math.pi * 1000 * i / RATE)) for i in range(RATE // 100)]
    x = [0] * (lead + round(1.02 * RATE)) + list(pcm) + [0] * (8 * RATE)
    for t in CLICKS[:6]:
        at = lead + round((0.98 + t) * RATE)
        x[at:at + len(burst)] = burst
    print("-- clicks delayed 1.02 s plus earlier starts at 0.98 s for six of them (expect FAIL)")
    bad += report(score(x, sent), 1.0) == 0
    # Six clicks 1.02 s late with an earlier start at 0.99 s each, and four 0.99 s late: at
    # 0.97 s and at 1.01 s every click has one start, but not the same one (expect FAIL).
    x = [0] * (lead + 12 * RATE)
    for i, t in enumerate(CLICKS):
        for late in ((0.99, 1.02) if i < 6 else (0.99,)):
            at = lead + round((late + t) * RATE)
            x[at:at + RATE // 50] = list(pcm[round(CLICKS[0] * RATE):round(CLICKS[0] * RATE) + RATE // 50])
    print("-- six clicks 1.02 s late with earlier starts at 0.99 s, four 0.99 s late (expect FAIL)")
    bad += report(score(x, sent), 1.0) == 0
    # Five clicks 0.99 s and five 1.01 s late: the median is 1.00 s.
    x = [0] * (lead + 12 * RATE)
    for i, t in enumerate(CLICKS):
        at = lead + round(((0.99 if i % 2 else 1.01) + t) * RATE)
        x[at:at + RATE // 50] = list(pcm[round(CLICKS[0] * RATE):round(CLICKS[0] * RATE) + RATE // 50])
    print("-- five clicks 0.99 s and five 1.01 s late (expect PASS, delay 1.00 s)")
    r = score(x, sent)
    bad += report(r, 1.0) != 0 or abs((r["delay"] or -9) - 1.0) > 0.006
    x = ([0] * (RATE // 10 - len(burst)) + burst) * 130
    print("-- 1 kHz bursts every 100 ms, no clicks (expect FAIL)")
    bad += report(score(x, sent), 1.0) == 0
    print(f"selftest: {'ok' if bad == 0 else f'{bad} wrong'}")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
