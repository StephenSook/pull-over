# How the bridge bounds pairing-code guesses without locking out the paired phone (Codex
# review 1.3 and the security review of 88b555a). A test bridge on port 8099 (no stream
# clients, so all 16 connection slots are free).
#   A. 10 wrong codes and the right code, all at once from separate connections: the right
#      one is accepted (202). The 4-a-second limit of 88b555a answered it 429.
#   B. 10 requests with no Authorization header at once, then the right code inside the same
#      second: accepted (202). A request without a code must not use up any limit.
#   C. 20 connections that each send a wrong code and close at once, then a request with
#      the right code inside that second: 503, the table is full. A connection that sent a
#      wrong code keeps its slot for its whole 1 s hold even if the peer closes, so at most 16
#      codes are compared per second. 2 s later the right code is accepted (202).
# Pass (exit 0) when A, B and C hold.
. /tmp/po/tests/lib.sh

nohup sudo -n python3 -c "$DETACH" $B/bridge 8099 > $L/bridge-guess.log 2>&1 &
i=0
while [ $i -lt 10 ] && ! grep -q "bridge pid=" $L/bridge-guess.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
sleep 1
PO_CODE="$(sudo -n cat /tmp/po/secret/pair-code)" python3 - << 'EOF2'
import os, socket, sys, threading, time

code = (os.environ["PO_CODE"].splitlines() or [""])[0].strip()
wrong = "ZZZZZZZZ" if code != "ZZZZZZZZ" else "YYYYYYYY"
body = b'{"v":1,"side":"right"}'


def raw(bearer):
    auth = "Authorization: Bearer " + bearer + "\r\n" if bearer is not None else ""
    return ("POST /settings HTTP/1.1\r\nHost: car\r\n" + auth +
            "Content-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body)).encode() + body


def request(bearer):
    s = socket.create_connection(("127.0.0.1", 8099), timeout=10)
    s.sendall(raw(bearer))
    out = b""
    try:
        while True:
            b = s.recv(4096)
            if not b:
                break
            out += b
    except OSError:
        pass
    s.close()
    return out.split(b"\r\n", 1)[0].decode() or "(no answer)"


bad = 0
got = {}
threads = [threading.Thread(target=lambda i=i: got.__setitem__(i, request(wrong))) for i in range(10)]
threads.append(threading.Thread(target=lambda: got.__setitem__("right", request(code))))
for t in threads:
    t.start()
for t in threads:
    t.join()
print("A. right code among 10 wrong ones:", got["right"], "| wrong:", sorted({v for k, v in got.items() if k != "right"}))
bad += "202" not in got["right"]
time.sleep(2)

got = {}
threads = [threading.Thread(target=lambda i=i: got.__setitem__(i, request(None))) for i in range(10)]
for t in threads:
    t.start()
time.sleep(0.3)  # the 10 without a code are in; the right one follows inside the same second
right = request(code)
for t in threads:
    t.join()
print("B. right code just after 10 requests without a code:", right, "| those:", sorted(set(got.values())))
bad += "202" not in right
time.sleep(2)

for _ in range(20):
    s = socket.create_connection(("127.0.0.1", 8099), timeout=10)
    s.sendall(raw(wrong))
    s.close()
probe = request(code)
print("C. right code just after 20 wrong codes from connections closed at once:", probe)
time.sleep(2)
later = request(code)
print("   2 s later:", later)
bad += "503" not in probe or "202" not in later
print("BRIDGE_GUESS probe bad=%d %s" % (bad, "PASS" if bad == 0 else "FAIL"))
sys.exit(1 if bad else 0)
EOF2
rc=$?
p=$(sed -n 's/^bridge pid=\([0-9]*\).*/\1/p' $L/bridge-guess.log | head -1)
[ -n "$p" ] && sudo -n kill $p
echo "BRIDGE_GUESS verdict rc=$rc"
exit $rc
