# How the bridge bounds pairing-code guesses without locking out the paired phone (Codex
# review 1.3 and the security reviews of 88b555a and 5a6ea99). A test bridge on port 8099
# (no stream clients). Extra loopback addresses 127.0.0.2 to 127.0.0.7 give six more peers
# in the guest (added as root for the test, removed after).
#   A. Ceiling: six peers send three wrong codes each, all at once. At most 4 are compared
#      (401) in that second, at most 1 per peer; the rest get 429 before any comparison.
#   B. Another peer's flood: 127.0.0.2 sends 10 wrong codes at once while 127.0.0.1 sends
#      the right code: accepted (202).
#   C. Requests without a code use up nothing: 10 with no Authorization header at once
#      from 127.0.0.3, then the right code from 127.0.0.1 inside that second: 202.
#   D. A slot stays free for the phone: 16 requests with no code at once (each is held for
#      1 s), then the right code: it connects and is accepted (202), not 503.
# Pass (exit 0) when A to D hold.
. /tmp/po/tests/lib.sh

for n in 2 3 4 5 6 7; do sudo -n ifconfig lo0 127.0.0.$n netmask 255.255.255.255 alias; done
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


def request(bearer, peer="127.0.0.1"):
    s = socket.socket()
    s.settimeout(10)
    s.bind((peer, 0))
    s.connect(("127.0.0.1", 8099))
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


def at_once(jobs):
    got = [None] * len(jobs)
    ts = [threading.Thread(target=lambda i=i, j=j: got.__setitem__(i, request(*j))) for i, j in enumerate(jobs)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return got


bad = 0
peers = ["127.0.0.%d" % n for n in range(2, 8)]
got = at_once([(wrong, p) for p in peers for _ in range(3)])
compared = [g for g in got if "401" in g]
per_peer = [sum("401" in got[i * 3 + k] for k in range(3)) for i in range(len(peers))]
print("A. 18 wrong codes from 6 peers at once: %d compared (401), %d turned away (429), per peer %s"
      % (len(compared), sum("429" in g for g in got), per_peer))
bad += len(compared) > 4 or max(per_peer) > 1
time.sleep(2)

got = at_once([(wrong, "127.0.0.2")] * 10 + [(code, "127.0.0.1")])
print("B. right code from 127.0.0.1 while 127.0.0.2 sends 10 wrong:", got[-1])
bad += "202" not in got[-1]
time.sleep(2)

flood = threading.Thread(target=lambda: at_once([(None, "127.0.0.3")] * 10))
flood.start()
time.sleep(0.3)
right = request(code)
flood.join()
print("C. right code just after 10 requests without a code:", right)
bad += "202" not in right
time.sleep(2)

flood = threading.Thread(target=lambda: at_once([(None, "127.0.0.4")] * 16))
flood.start()
time.sleep(0.3)
right = request(code)
flood.join()
print("D. right code while 16 requests without a code are held:", right)
bad += "202" not in right
print("BRIDGE_GUESS probe bad=%d %s" % (bad, "PASS" if bad == 0 else "FAIL"))
sys.exit(1 if bad else 0)
EOF2
rc=$?
p=$(sudo -n pidin -p bridge arguments | awk '/ 8099 *$/ {print $1}' | head -1)
[ -n "$p" ] && sudo -n kill $p
for n in 2 3 4 5 6 7; do sudo -n ifconfig lo0 127.0.0.$n -alias; done
echo "BRIDGE_GUESS verdict rc=$rc"
exit $rc
