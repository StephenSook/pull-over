# With no input selected, the state says so: source NONE, not LIVE (docs/STATE-PROTOCOL.md;
# clients show "No input"). mic is set to no source without the stereo (no --mix), so it
# makes no blocks; then the bridge's /state.json is read from inside the guest.
# Pass (exit 0) when the state object's source is NONE. The old state said LIVE.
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
sudo -n $P source none --mix > /dev/null
echo "SOURCE_NONE verdict rc=$rc"
exit $rc
