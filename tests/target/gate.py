"""The Rust audio gate (pogate) in front of mic, on the po guest, driven from the Mac.

Run with `python3 -I tests/target/run.py host-py gate [--tag T]`. The gate binary is the
gate lane's QNX build of gate/ (path in $PO_GATE_BIN, default
build-qnx/po/pogate, where README step 2 puts it); its SHA-256 is printed. It is never committed.

Path: host/framed_send.py on the Mac serves a WAV as checked frames on 127.0.0.1:7071. The
gate in the guest, started as qnxuser, dials 10.0.2.2:7071 (QEMU's address for the Mac),
checks each frame (CRC, sequence, header fields) and forwards only the PCM to the first
reader on 127.0.0.1:7072. mic reads it (`pullctl source gate`), labelled REPLAY: the input
is a recorded clip.

  1. Ability drop, by effect. The gate drops its abilities before it prints "ready", so its
     own "before" cannot be read. po_abil applies the gate's own drop
     (gate/src/qnx_flags.c, compiled in) with pauses: its `pidin abilities` table before the
     drop equals a plain qnxuser process's, after the drop every ability is denied and
     locked except io-sock's network/jailroot (allowed for nonroot only, locked), and the
     gate's table equals po_abil's after-drop table. po_abil runs as qnxuser and as root.
     After the drop fork, setuid, setgid, spawn, mmap with PROT_EXEC and a priority raise
     above 63 are refused, fork stays refused after asking procmgr_ability to allow it (the
     lock), and socket() works as nonroot and is refused as root.
  2. Dial after the lock: the gate starts while nothing listens on the Mac. Its dials fail,
     reconnects counts them, and the gate keeps running.
  3. The sender starts: frames reach mic through the gate and the listener raises SIREN. The
     sender is killed mid-clip: the gate logs the lost producer, the guest goes to NO SOUND.
     A new sender starts: the gate dials it, mic gets audio again and SIREN is raised again.
  4. Fault injection (a fresh gate, so its counters start at zero): the sender flips the CRC
     of every 50th frame, skips one sequence number and inserts garbage once. The gate's
     counters equal what a model of the sender predicts, and SIREN is still raised.
  5. Under SLM (config/slm/pullover.xml): the gate runs as uid 1000 at priority 40, keeps the
     dropped abilities, is restarted by SLM after kill -9 with a new pid and the same table,
     and the restarted gate carries audio to a SIREN.

No timing figures are printed (QNX licence 4.6(i)): age_ms and since_ms are redacted.
"""
from __future__ import annotations

import hashlib
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "target"))
import run as harness  # noqa: E402

GATE_BIN = Path(os.environ.get("PO_GATE_BIN", str(ROOT / "build-qnx" / "po" / "pogate")))
SENDER = ROOT / "host" / "framed_send.py"
SIREN = harness.CLIPS["siren.wav"]
MAC_PORT = 7071
LIB = ". /tmp/po/tests/lib.sh; "
START_GATE = (f'nohup python3 -c "$DETACH" $B/pogate --connect 10.0.2.2:{MAC_PORT} --forward-port 7072 '
              '> $L/gate.log 2>&1 & ')
ROW = re.compile(r"^\s*([\w/-]+)\s+([R-][N-][L-][\w-])\s*$")
SAMPLES_PER_FRAME = 320  # host/framed_send.py


def guest(cmd: str, timeout: int = 180) -> str:
    p = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "run", "--timeout", str(timeout),
                        "--", LIB + cmd], cwd=ROOT, capture_output=True, text=True, timeout=timeout + 60)
    return (p.stdout + p.stderr).strip()


def redact(text: str) -> str:
    return re.sub(r"\b(age_ms|since_ms)=\d+", r"\1=<redacted>", text)


def table(text: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for line in text.splitlines() if (m := ROW.match(line))}


def section(text: str, start: str, end: str | None) -> str:
    body = text.split(start, 1)[1] if start in text else ""
    return body.split(end, 1)[0] if end and end in body else body


def check(name: str, ok: bool, note: str = "") -> int:
    print(f"{'PASS' if ok else 'FAIL'} {name}{(' ' + note) if note else ''}")
    return 0 if ok else 1


def counters(log: str) -> dict[str, int]:
    lines = [ln for ln in log.splitlines() if ln.startswith("counters ")]
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", lines[-1])} if lines else {}


def sender(wav: Path, *extra: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-I", str(SENDER), str(wav), "--serve", str(MAC_PORT), *extra],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def finish(proc: subprocess.Popen, timeout: float) -> int:
    """The sender's exit code, or -9 after killing it when no gate connected in time."""
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        print(f"sender never got a client within {timeout:.0f} s: killed")
        return -9
    if rc != 0 and proc.stdout is not None:
        print(f"sender rc={rc}: {proc.stdout.read().strip()}")
    return rc


def expected(frames: int, corrupt_every: int, gap_at: int, garbage_at: int) -> dict[str, int]:
    """What the gate should count, modelled on host/framed_send.py, independent of gate/."""
    sent = []  # (sequence, corrupt) in order
    seq = 0
    for n in range(1, frames + 1):
        if n == gap_at:
            seq += 1
        sent.append((seq, n % corrupt_every == 0))
        seq += 1
    ok = gaps = 0
    last = None
    for s, bad in sent:
        if bad:
            continue
        ok += 1
        if last is not None and s - last > 1:
            gaps += 1
        last = s
    return {"frames_ok": ok, "gaps": gaps, "bad_crc": sum(b for _, b in sent),
            "bad_magic": 1 if 1 <= garbage_at <= frames else 0, "bad_sequence": 0, "truncated": 0}


def state_is(line: str, state: str) -> bool:
    """The watch line's own state field. A plain substring test would also match
    block_state=SIREN on a NO_SOUND line."""
    return re.search(rf"(?:^|\s)state={state}\b", line) is not None


def watch_lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.startswith(("watch ", "watch-held "))]


def siren_after_no_sound(lines: list[str]) -> bool:
    seen_quiet = False
    for ln in lines:
        if state_is(ln, "NO_SOUND"):
            seen_quiet = True
        elif seen_quiet and state_is(ln, "SIREN"):
            return True
    return False


def main() -> int:
    bad = 0
    if not GATE_BIN.exists() or not SENDER.exists() or not SIREN.exists():
        print(f"missing input: gate={GATE_BIN.exists()} sender={SENDER.exists()} siren={SIREN.exists()}")
        return 2
    print(f"gate binary sha256 {hashlib.sha256(GATE_BIN.read_bytes()).hexdigest()}")
    print(f"sender host/framed_send.py sha256 {hashlib.sha256(SENDER.read_bytes()).hexdigest()}")
    with socket.socket() as s:
        busy = s.connect_ex(("127.0.0.1", MAC_PORT)) == 0
    if busy:
        print(f"port {MAC_PORT} is already in use on the Mac; stop that first")
        return 2

    work = Path(tempfile.mkdtemp(prefix="po-gate-"))
    long_wav = work / "siren-x4.wav"  # the 3 s held-out siren clip, four times: still REPLAY input
    with wave.open(str(SIREN), "rb") as r:
        params, pcm = r.getparams(), r.readframes(r.getnframes())
    with wave.open(str(long_wav), "wb") as w:
        w.setparams(params)
        w.writeframes(pcm * 4)
    frames = -(-params.nframes * 4 // SAMPLES_PER_FRAME)
    print(f"input: siren_alone__sound_668.wav x4, {frames} frames of {SAMPLES_PER_FRAME} samples, REPLAY")

    out = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / "guest.py"), "push", str(GATE_BIN),
                          "/tmp/po/bin/pogate", "--exec"], cwd=ROOT, capture_output=True, text=True)
    bad += check("gate binary pushed (hashes match)", out.returncode == 0)

    print("\n== 1. ability drop, by effect ==")
    base = guest("sleep 30 & p=$!; pidin -p $p abilities; kill $p")
    t0 = table(base)
    out = guest("$B/po_abil 2 3 > $L/abil.log 2>&1 & p=$!; sleep 1; pidin -p $p abilities > $L/ab-before.txt; "
                "sleep 3; pidin -p $p abilities > $L/ab-after.txt; wait $p; echo abil_rc=$?; cat $L/abil.log; "
                "echo '#before'; cat $L/ab-before.txt; echo '#after'; cat $L/ab-after.txt")
    print("\n".join(ln for ln in out.splitlines() if not ROW.match(ln) and not ln.startswith("#")))
    t_before, t_after = table(section(out, "#before", "#after")), table(section(out, "#after", None))
    out = guest("po_stop; po_start; " + START_GATE +
                "i=0; while [ $i -lt 10 ] && ! grep -q ready $L/gate.log; do sleep 1; i=$((i+1)); done; "
                "p=$(po_pid pogate); echo gate_pid=$p; sudo -n pidin -p pogate -F '%a %U %p %N'; "
                "echo '#gate'; pidin -p $p abilities")
    gate_lines = [ln for ln in out.splitlines() if not ROW.match(ln)]
    print("\n".join(gate_lines))
    t_gate = table(section(out, "#gate", None))
    changed = sorted(k for k in t_before if t_before.get(k) != t_after.get(k))
    print(f"abilities: {len(t0)} rows; changed by the drop: {len(changed)}; "
          f"fork {t_before.get('fork')} -> {t_after.get('fork')}, spawn {t_before.get('spawn')} -> "
          f"{t_after.get('spawn')}, gate fork {t_gate.get('fork')}")
    bad += check("table read for baseline, helper and gate", len(t0) > 40 and len(t_after) > 40 and len(t_gate) > 40)
    bad += check("helper before the drop equals a plain qnxuser process", t_before == t0)
    bad += check("the drop changes the table", bool(changed))
    jail = t_after.get("network/jailroot", "")
    print(f"network/jailroot {t_before.get('network/jailroot')} -> {jail}")
    bad += check("every ability but network/jailroot denied and locked after the drop",
                 bool(t_after) and all(v[:3] == "--L" for k, v in t_after.items() if k != "network/jailroot"))
    bad += check("network/jailroot allowed for nonroot only, locked", jail[:3] == "-NL")
    bad += check("the gate's table equals the helper's after the drop", t_gate == t_after)
    abil = guest("cat $L/abil.log")
    bad += check("fork before the drop works (control)", "fork before drop: ok" in abil)
    bad += check("fork after the drop gets EPERM", "fork after drop: errno=1 " in abil)
    bad += check("fork after asking to re-allow it still gets EPERM (locked)", "fork after re-allow: errno=1 " in abil)
    for what in ("spawn", "mmap exec"):
        bad += check(f"{what} before the drop works (control)", f"{what} before drop: errno=0 " in abil)
        bad += check(f"{what} after the drop is refused", re.search(rf"^{what} after drop: errno=[1-9]", abil, re.M) is not None)
    for what in ("setuid", "setgid", "priority raise"):
        bad += check(f"{what} after the drop is refused", re.search(rf"^{what} after drop: errno=[1-9]", abil, re.M) is not None)
    bad += check("socket after the drop works as nonroot (network/jailroot kept)", "socket after drop: errno=0 " in abil)
    bad += check("po_abil verdict PASS as qnxuser", "po_abil verdict PASS" in abil)
    root = guest("sudo -n $B/po_abil 0 0; echo root_abil_rc=$?")
    print(root)
    for what in ("setuid", "setgid", "priority raise"):
        bad += check(f"as root, {what} before the drop works (control)", f"{what} before drop (child): errno=0 " in root)
    for what in ("fork", "spawn", "mmap exec", "setuid", "setgid", "priority raise", "socket"):
        bad += check(f"as root, {what} after the drop is refused",
                     re.search(rf"^{what} after drop: errno=[1-9]", root, re.M) is not None)
    bad += check("po_abil verdict PASS as root", "po_abil verdict PASS" in root and "root_abil_rc=0" in root)
    bad += check("gate runs as uid 1000", re.search(r"\b1000\b", " ".join(gate_lines)) is not None)

    print("\n== 2. dial after the lock (nothing listens on the Mac yet) ==")
    time.sleep(6)
    log = guest("grep -E 'connect failed|ready|counters' $L/gate.log | tail -8; echo alive=$(po_pid pogate)")
    print(log)
    c = counters(log)
    bad += check("dials failed and were counted", log.count("connect failed") >= 2 and c.get("reconnects", 0) >= 1,
                 f"reconnects={c.get('reconnects')}")
    errors = sorted(set(re.findall(r"connect failed: (.*)", log)))
    bad += check("dials fail only because nothing listens yet (not refused by the drop)",
                 bool(errors) and all("refused" in e.lower() for e in errors), "; ".join(errors))
    bad += check("gate still running after failed dials", re.search(r"alive=\d+", log) is not None)

    print("\n== 3. sender, kill, new sender ==")
    out = guest("sudo -n $B/pullctl source gate; nohup $B/pullctl watch 45 > $L/gate-watch.log 2>&1 & echo watching")
    print(out)
    bad += check("mic takes the gate source", "source kind=gate" in out and " rc=0 " in out)
    first = sender(long_wav)
    time.sleep(5)
    first.kill()
    first.wait()
    time.sleep(7)
    second = sender(long_wav)
    finish(second, 60)
    time.sleep(7)
    out = guest("i=0; while [ $i -lt 30 ] && ! grep -q 'watch done' $L/gate-watch.log; do sleep 1; i=$((i+1)); done; "
                "cat $L/gate-watch.log; echo '#gate'; grep -vE '^gap ' $L/gate.log | tail -14; echo '#mic'; "
                "grep -E 'source' $L/mic.log | tail -4")
    print(redact(out))
    lines = watch_lines(out.split("#gate", 1)[0])
    gate_log = section(out, "#gate", "#mic")
    bad += check("second sender exited cleanly", second.returncode == 0, f"rc={second.returncode}")
    bad += check("mic connected to the gate, labelled REPLAY", "gate source 127.0.0.1:7072 connected (REPLAY)" in out)
    bad += check("SIREN raised from the first sender", any(state_is(ln, "SIREN") and "source=REPLAY" in ln
                                                           for ln in lines))
    bad += check("NO SOUND after the sender was killed, then SIREN again from the new sender",
                 siren_after_no_sound(lines))
    bad += check("gate saw the producer go and dialled again",
                 "producer disconnected" in gate_log or counters(gate_log).get("reconnects", 0) >= 2)
    watch_done = re.search(r"siren_raises=(\d+)", out)
    bad += check("two SIREN raises over the run", watch_done is not None and int(watch_done.group(1)) >= 2,
                 f"siren_raises={watch_done.group(1) if watch_done else '?'}")

    print("\n== 4. fault injection (fresh gate) ==")
    every, gap_at, garbage_at = 50, 125, 175
    want = expected(frames, every, gap_at, garbage_at)
    print("expected " + " ".join(f"{k}={v}" for k, v in want.items()))
    # Stop the old gate first: it keeps dialling, and would otherwise take the fault
    # sender's one connection before it is killed.
    guest("sudo -n slay -f -Q pogate; sleep 1; echo stopped")
    faulty = sender(long_wav, "--corrupt-every", str(every), "--gap-at", str(gap_at), "--garbage-at", str(garbage_at))
    time.sleep(1)  # the sender is listening before the fresh gate's first dial
    guest(START_GATE + "nohup $B/pullctl watch 22 > $L/gate-watch2.log 2>&1 & echo started")
    finish(faulty, 60)
    time.sleep(7)
    out = guest("i=0; while [ $i -lt 30 ] && ! grep -q 'watch done' $L/gate-watch2.log; do sleep 1; i=$((i+1)); done; "
                "cat $L/gate-watch2.log; echo '#gate'; grep -vE '^gap |^drop reason=bad_crc' $L/gate.log | tail -8")
    print(redact(out))
    got = counters(section(out, "#gate", None))
    print("counted  " + " ".join(f"{k}={got.get(k)}" for k in want))
    bad += check("fault sender exited cleanly", faulty.returncode == 0, f"rc={faulty.returncode}")
    bad += check("gate counters equal the model", all(got.get(k) == v for k, v in want.items()))
    bad += check("SIREN still raised through the gate with faults",
                 any(state_is(ln, "SIREN") for ln in watch_lines(out.split("#gate", 1)[0])))

    print("\n== 5. under SLM: uid, priority, restart ==")
    out = guest("po_stop; po_start_supervised; i=0; while [ $i -lt 10 ] && [ -z \"$(po_pid pogate)\" ]; "
                "do sleep 1; i=$((i+1)); done; p=$(po_pid pogate); echo gate_pid=$p; "
                "sudo -n pidin -p pogate -F '%a %U %p %N'; echo '#gate'; pidin -p $p abilities")
    print("\n".join(ln for ln in out.splitlines() if not ROW.match(ln)))
    pid1 = re.search(r"gate_pid=(\d+)", out)
    slm_table = table(section(out, "#gate", None))
    bad += check("SLM started the gate as uid 1000 at priority 40", re.search(r"\b1000\s+40[rf]\b", out) is not None)
    bad += check("the SLM-started gate has the dropped table", slm_table == t_after)
    if check("SLM's gate has a pid to kill", pid1 is not None):  # "kill -9 0" would hit our own shell
        guest("po_stop; echo stopped")
        print(f"\nGATE verdict failed_checks={bad + 1} rc=1")
        return 1
    out = guest(f"kill -9 {pid1.group(1)}; i=0; while [ $i -lt 15 ]; do q=$(po_pid pogate); "
                f"[ -n \"$q\" ] && [ \"$q\" != \"{pid1.group(1)}\" ] && break; sleep 1; i=$((i+1)); "
                "done; p=$(po_pid pogate); echo gate_pid=$p; sudo -n pidin -p pogate -F '%a %U %p %N'; "
                "echo '#gate'; pidin -p $p abilities")
    print("\n".join(ln for ln in out.splitlines() if not ROW.match(ln)))
    pid2 = re.search(r"gate_pid=(\d+)", out)
    bad += check("SLM restarted the gate with a new pid",
                 bool(pid2 and pid2.group(1) != pid1.group(1)))
    bad += check("the restarted gate has the dropped table", table(section(out, "#gate", None)) == t_after)
    guest("sudo -n $B/pullctl source gate; nohup $B/pullctl watch 20 > $L/gate-watch3.log 2>&1 & echo started")
    third = sender(long_wav)
    finish(third, 60)
    out = guest("i=0; while [ $i -lt 30 ] && ! grep -q 'watch done' $L/gate-watch3.log; do sleep 1; i=$((i+1)); done; "
                "cat $L/gate-watch3.log")
    print(redact(out))
    bad += check("the restarted gate carries audio to SIREN",
                 any(state_is(ln, "SIREN") for ln in watch_lines(out)))

    guest("po_stop; echo stopped")
    rc = 0 if bad == 0 else 1
    print(f"\nGATE verdict failed_checks={bad} rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
