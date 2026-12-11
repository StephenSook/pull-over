# State streams can never take the last connection slot (Codex round 3, MEDIUM). A test
# bridge on port 8099. 16 state streams (GET /state) are opened and held, then the paired
# phone sends a settings request with the right code.
# Want: the settings request is accepted (202). The old bridge let streams fill all 16
# slots, so the phone got 503 before its code was read. Also printed: how many of the 16
# streams were served (the new bridge serves at most 15).
. /tmp/po/tests/lib.sh

nohup sudo -n python3 -c "$DETACH" $B/bridge 8099 > $L/bridge-reserve.log 2>&1 &
i=0
while [ $i -lt 10 ] && ! grep -q "bridge pid=" $L/bridge-reserve.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
sleep 1
PO_CODE="$(sudo -n cat /tmp/po-secret/pair-code)" python3 - << 'EOF2'
import os, socket, sys, time

code = (os.environ["PO_CODE"].splitlines() or [""])[0].strip()
body = b'{"v":1,"side":"right"}'
streams = []
served = 0
for k in range(16):
    s = socket.socket()
    s.settimeout(3)
    s.connect(("127.0.0.1", 8099))
    s.sendall(b"GET /state HTTP/1.1\r\nHost: car\r\n\r\n")
    try:
        first = s.recv(4096).split(b"\r\n", 1)[0].decode()
    except OSError:
        first = "(no answer)"
    served += "200" in first
    streams.append(s)
    time.sleep(0.05)
print("state streams served: %d of 16" % served)
time.sleep(0.5)
s = socket.socket()
s.settimeout(10)
s.connect(("127.0.0.1", 8099))
s.sendall(("POST /settings HTTP/1.1\r\nHost: car\r\nAuthorization: Bearer " + code +
           "\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body)).encode() + body)
out = b""
try:
    while True:
        b = s.recv(4096)
        if not b:
            break
        out += b
except OSError:
    pass
status = out.split(b"\r\n", 1)[0].decode() or "(no answer)"
print("settings with the right code while the streams are open: " + status)
for c in streams:
    c.close()
ok = "202" in status
print("BRIDGE_RESERVE verdict rc=%d" % (0 if ok else 1))
sys.exit(0 if ok else 1)
EOF2
rc=$?
sudo -n kill $(sudo -n pidin -p bridge arguments 2> /dev/null | grep " 8099" | awk '{print $1}') 2> /dev/null
exit $rc
