# A global limit on how many pairing codes the bridge compares per second (Codex review 1.3).
# A test bridge on port 8099 gets 12 settings requests at once, each from its own
# connection, each with a wrong code. The old bridge compared every one (401 after its 1 s
# hold), so the 16 slots and the hold bounded guesses only per connection. Pass (exit 0)
# when at most 5 of the 12 are compared (401) and the rest are turned away without a
# comparison (429), and a request with the right code 2 s later is accepted (202).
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


def request(bearer):
    req = ("POST /settings HTTP/1.1\r\nHost: car\r\nAuthorization: Bearer " + bearer +
           "\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(body)).encode() + body
    s = socket.create_connection(("127.0.0.1", 8099), timeout=10)
    s.sendall(req)
    out = b""
    while True:
        b = s.recv(4096)
        if not b:
            break
        out += b
    s.close()
    return out.split(b"\r\n", 1)[0].decode()


got = []
threads = [threading.Thread(target=lambda: got.append(request(wrong))) for _ in range(12)]
for t in threads:
    t.start()
for t in threads:
    t.join()
n401 = sum("401" in g for g in got)
n429 = sum("429" in g for g in got)
print("12 wrong codes at once: %d compared (401), %d turned away (429), other: %s"
      % (n401, n429, [g for g in got if "401" not in g and "429" not in g]))
time.sleep(2)
right = request(code)
print("right code 2 s later:", right)
ok = n401 <= 5 and n429 >= 6 and "202" in right
print("BRIDGE_GUESS probe %s" % ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
EOF2
rc=$?
p=$(sed -n 's/^bridge pid=\([0-9]*\).*/\1/p' $L/bridge-guess.log | head -1)
[ -n "$p" ] && sudo -n kill $p
echo "BRIDGE_GUESS verdict rc=$rc"
exit $rc
