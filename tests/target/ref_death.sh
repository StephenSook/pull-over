# The stereo reference goes LOST as soon as the stereo process dies (fact sheet: after
# kill -9 of tunes the dash kept ref OK for about 10 s and showed LOST only when the next
# clip started). The stack runs with the stereo mixed in (source none --mix: LISTENING,
# MIXED, ref OK); tunes is killed with -9; the bridge's /state.json is read every 250 ms.
# Pass (exit 0) when ref is OK before the kill and LOST within 2 s after it.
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
seen = []
lost_at = None
for i in range(8):  # 2 s in steps of 250 ms
    time.sleep(0.25)
    st = state()
    seen.append(st["ref"])
    if st["ref"] == "LOST" and lost_at is None:
        lost_at = i + 1
# Only whether LOST came within the bound is printed (no timing figure, QNX licence 4.6(i)).
print("ref LOST within 2 s of the kill:", "yes" if lost_at is not None else "no", "| last read:", seen[-1])
ok = before["ref"] == "OK" and lost_at is not None
print("REF_DEATH probe %s" % ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
EOF2
rc=$?
po_start_tunes > /dev/null 2>&1  # the stereo is not repaired by SLM; start it again
echo "REF_DEATH verdict rc=$rc"
exit $rc
