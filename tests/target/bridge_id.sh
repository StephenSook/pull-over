# pullover's trust in the bridge's entry in /po_dir ends when that bridge dies (security
# review of d1e53a7). Plays the case a real system reaches only by chance, with a root test
# helper (po_bridgeslot) writing the entry:
#   1. A short-lived ordinary process D (uid 1000) is named as the bridge, then exits, and
#      pullover is restarted (Codex round 2: a revocation kept only in pullover's memory is
#      lost then).
#   2. Another ordinary process X is put in the entry with only the pid changed, as if X
#      now held the dead bridge's pid number.
#   3. X asks for a side change: refused (EPERM). The old pullover accepted it.
#   4. The real bridge is named again (publish), and asked over HTTP with the pairing code:
#      accepted (control).
# Ends with the side on right. Pass (exit 0) when 3 and 4 hold.
. /tmp/po/tests/lib.sh

P=/proc/boot/pullctl
[ -x $P ] || P=$B/pullctl
bad=0
sudo -n $P source none --mix > /dev/null
real=$(sudo -n $B/po_bridgeslot show | sed -n 's/.*pid=\([0-9]*\).*/\1/p')
echo "the real bridge's entry: pid=$real"
echo "== 1. D named as the bridge, then gone"
sleep 2 &
d=$!
sudo -n $B/po_bridgeslot publish $d
wait $d
sleep 1
po=$(po_pid pullover)
sudo -n kill $po
i=0
while [ $i -lt 20 ]; do q=$(po_pid pullover); [ -n "$q" ] && [ "$q" != "$po" ] && [ -e /dev/pullover ] && break; sleep 1; i=$((i + 1)); done
echo "pullover restarted: $po -> $(po_pid pullover)"
sleep 2
echo "== 2 and 3. X in the entry with only the pid changed"
$B/po_side left --wait 3 > $L/bridge-id-x.log 2>&1 &
x=$!
sleep 1
sudo -n $B/po_bridgeslot setpid $x
wait $x
cat $L/bridge-id-x.log
grep -q "DCMD_PO_SIDE rc=1 " $L/bridge-id-x.log || { echo "FAIL 3: X was not refused"; bad=$((bad + 1)); }
echo "== 4. the real bridge named again"
sudo -n $B/po_bridgeslot publish $real
PO_CODE="$(sudo -n cat /tmp/po-secret/pair-code)" python3 - << 'EOF2'
import os, socket, sys
code = (os.environ["PO_CODE"].splitlines() or [""])[0].strip()
body = b'{"v":1,"side":"right"}'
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
[ $? -eq 0 ] || { echo "FAIL 4: the real bridge was not accepted"; bad=$((bad + 1)); }
sudo -n $P side right > /dev/null
echo "BRIDGE_ID verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
