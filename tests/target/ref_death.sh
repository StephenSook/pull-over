# The stereo reference goes LOST as soon as the stereo process dies (fact sheet: after
# kill -9 of tunes the dash kept ref OK for about 10 s and showed LOST only when the next
# clip started). The stack runs with the stereo mixed in (source none --mix: LISTENING,
# MIXED, ref OK); tunes is killed with -9; the bridge's /state.json is read every 250 ms.
# Pass (exit 0) when ref is OK before the kill and an answer that says LOST is here within 2 s
# after it. Under our SLM instance the stereo comes back by itself after a pause; a second one
# started by hand would then write the same reference ring.
. /tmp/po/tests/lib.sh

P=/proc/boot/pullctl
[ -x $P ] || P=$B/pullctl
sudo -n $P source none --mix > /dev/null
sleep 3
tp=$(po_pid tunes)
echo "tunes pid=$tp"
python3 - "$tp" << 'EOF2'
import json, socket, subprocess, sys, time

def state():
    s = socket.create_connection(("127.0.0.1", 8080), timeout=5)
    s.sendall(b"GET /state.json HTTP/1.1\r\nHost: car\r\n\r\n")
    out = b""
    while True:
        b = s.recv(4096)
        if not b:
            break
        out += b
    return json.loads(out.split(b"\r\n\r\n", 1)[1])

before = state()
print("before the kill: state=%s ref=%s source=%s" % (before["state"], before["ref"], before["source"]))
subprocess.run(["sudo", "-n", "kill", "-9", sys.argv[1]], check=True)
deadline = time.monotonic() + 2
in_time = False
while not in_time:
    time.sleep(0.25)
    last = state()["ref"]
    late = time.monotonic() > deadline  # when the answer was here, not when it was asked for
    in_time = last == "LOST" and not late
    if late:
        break
# Only whether LOST came within the bound is printed (no timing figure, QNX licence 4.6(i)).
print("ref LOST within 2 s of the kill:", "yes" if in_time else "no", "| last read:", last)
ok = before["ref"] == "OK" and in_time
print("REF_DEATH probe %s" % ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
EOF2
rc=$?
[ -n "$(po_slm_pid)" ] || po_start_tunes > /dev/null 2>&1  # no SLM to bring it back
echo "REF_DEATH verdict rc=$rc"
exit $rc
