# Who may change the pull-over side (Codex review 3.2). The test runs with no warning up
# (source none --mix, LISTENING), because a side request is refused during a warning.
#   1. An ordinary process (qnxuser, uid 1000) opens /dev/pullover (for writing if the mode
#      lets it) and asks for left: refused with EPERM. It is not the bridge.
#   2. The running bridge, asked over HTTP with the pairing code: accepted (controls 2, 3).
#   3. root (pullctl side): accepted.
#   4. root asks for a side that is neither right nor left: not accepted, the side stays.
#   5. With no input (a state that changes nothing by itself), a new side raises the state's
#      seq, so a reader that goes by seq sees it; the same side again does not.
# Ends with the side back on right (the default). Pass (exit 0) when all five hold.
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
PO_CODE="$(sudo -n cat /tmp/po-secret/pair-code)" python3 - << 'EOF2'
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
echo "== 4. neither side"
out=$(sudo -n $B/po_side other)
echo "$out"
echo "$out" | grep -q "DCMD_PO_SIDE rc=0 .* accepted=0 " || { echo "FAIL 4: side 2 was not answered with a refusal"; bad=$((bad + 1)); }
echo "== 5. seq"
sudo -n $P source none > /dev/null
sleep 2
look() { $P status --json | sed -n 's/.*"seq":\([0-9]*\).*"side":"\([a-z]*\)".*/\1 \2/p'; }
a=$(look)
sudo -n $P side left > /dev/null || { echo "FAIL 5: left was refused"; bad=$((bad + 1)); }
b=$(look)
sudo -n $P side left > /dev/null || { echo "FAIL 5: the same side again was refused"; bad=$((bad + 1)); }
c=$(look)
sudo -n $P side right > /dev/null
sudo -n $P source none --mix > /dev/null
echo "side before: ${a#* }, after: ${b#* }, after the same again: ${c#* }"
need "seq" "${a% *}" "${b% *}" "${c% *}" && [ "${b% *}" -gt "${a% *}" ] && [ "${c% *}" = "${b% *}" ] &&
    [ "${a#* }" = right ] && [ "${b#* }" = left ] || { echo "FAIL 5: seq does not follow the side"; bad=$((bad + 1)); }
echo "SIDE verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
