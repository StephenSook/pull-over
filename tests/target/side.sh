# Who may change the pull-over side (Codex review 3.2). The test runs with no warning up
# (source none --mix, LISTENING), because a side request is refused during a warning.
#   1. An ordinary process (qnxuser, uid 1000) opens /dev/pullover (for writing if the mode
#      lets it) and asks for left: refused with EPERM. It is not the bridge.
#   2. The running bridge, asked over HTTP with the pairing code: accepted (controls 2, 3).
#   3. root (pullctl side): accepted.
# Ends with the side back on right (the default). Pass (exit 0) when all three hold.
. /tmp/po/tests/lib.sh

P=/proc/boot/pullctl
[ -x $P ] || P=$B/pullctl
bad=0
sudo -n $P source none --mix > /dev/null
sleep 2
echo "== 1. an ordinary process"
out=$($B/po_side left)
echo "$out"
echo "$out" | grep -q "DCMD_PO_SIDE rc=1 " || { echo "FAIL 1: not refused with EPERM"; bad=$((bad + 1)); }
echo "== 2. the bridge, with the pairing code"
PO_CODE="$(sudo -n cat /tmp/po/secret/pair-code)" python3 - << 'EOF2'
import os, socket, sys
code = (os.environ["PO_CODE"].splitlines() or [""])[0].strip()
body = b'{"v":1,"side":"left"}'
req = ("POST /settings HTTP/1.1\r\nHost: car\r\nAuthorization: Bearer " + code +
       "\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body)).encode() + body
s = socket.create_connection(("127.0.0.1", 8080), timeout=10)
s.sendall(req)
out = b""
while True:
    b = s.recv(4096)
    if not b:
        break
    out += b
print(out.split(b"\r\n", 1)[0].decode(), out.split(b"\r\n\r\n", 1)[-1].decode())
sys.exit(0 if b'"accepted":true' in out else 1)
EOF2
[ $? -eq 0 ] || { echo "FAIL 2: the bridge was not accepted"; bad=$((bad + 1)); }
echo "== 3. root"
sudo -n $P side right
[ $? -eq 0 ] || { echo "FAIL 3: root was not accepted"; bad=$((bad + 1)); }
$P status | sed 's/age_ms=[0-9]*//' | head -1
echo "SIDE verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
