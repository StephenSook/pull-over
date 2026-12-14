# With no input selected, the state says so: source NONE, not LIVE (docs/STATE-PROTOCOL.md;
# clients show "No input"). mic is set to no source without the stereo (no --mix), so it
# makes no blocks; then the bridge's /state.json is read from inside the guest.
# Pass (exit 0) when the state object's source is NONE. The old state said LIVE.
# Also: the ring's replay_end (the last block of the clip that plays, 0 when none does) is set
# while a clip plays, and 0 again when the clip ends and when another source takes over.
. /tmp/po/tests/lib.sh

P=/proc/boot/pullctl
[ -x $P ] || P=$B/pullctl
sudo -n $P source none > /dev/null
sleep 2
python3 - << 'EOF2'
import json, socket, sys
s = socket.create_connection(("127.0.0.1", 8080), timeout=10)
s.sendall(b"GET /state.json HTTP/1.1\r\nHost: car\r\n\r\n")
out = b""
while True:
    b = s.recv(4096)
    if not b:
        break
    out += b
obj = json.loads(out.split(b"\r\n\r\n", 1)[1])
print("state=%s source=%s" % (obj["state"], obj["source"]))
sys.exit(0 if obj["source"] == "NONE" else 1)
EOF2
rc=$?
replay_end() { $B/po_ring newest | sed -n 's/.* replay_end=\([0-9]*\)$/\1/p'; }
sudo -n $P source wav $C/siren.wav > /dev/null
r1=$(replay_end)
sleep 6
r2=$(replay_end)
sudo -n $P source wav $C/song.wav --loop > /dev/null
r3=$(replay_end)
sudo -n $P source none > /dev/null
r4=$(replay_end)
if need "replay_end" "$r1" "$r2" "$r3" "$r4" && [ $r1 -gt 0 ] && [ $r2 -eq 0 ] && [ $r3 -gt 0 ] && [ $r4 -eq 0 ]; then
    echo "replay_end: set while a clip plays, 0 after it and after a source change"
else
    echo "FAIL replay_end: playing=$r1 after the clip=$r2 looping=$r3 after the change=$r4"
    rc=1
fi
sudo -n $P source none --mix > /dev/null
echo "SOURCE_NONE verdict rc=$rc"
exit $rc
