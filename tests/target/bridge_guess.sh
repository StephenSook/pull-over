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
#   E. A stream does not use up the free slot: with one state stream open, 15 requests with
#      no code at once, then the right code: accepted (202).
#   F. At most 4 wrong codes in ANY second, not per fixed window: one wrong code, then 3
#      more 0.85 s later, then 4 more 0.25 s after that, each from its own peer: at most 4
#      of the last 7 compared (a window that restarts lets all 7 through in 0.25 s).
#   G. 30 connections at once while a state stream is open: the stream keeps its heartbeats
#      (no gap over 1 s) and every connection gets an answer.
# Pass (exit 0) when A to G hold.
. /tmp/po/tests/lib.sh

for n in 2 3 4 5 6 7 8 9 10 11; do sudo -n ifconfig lo0 127.0.0.$n netmask 255.255.255.255 alias; done
nohup sudo -n python3 -c "$DETACH" $B/bridge 8099 > $L/bridge-guess.log 2>&1 &
i=0
while [ $i -lt 10 ] && ! grep -q "bridge pid=" $L/bridge-guess.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
sleep 1
PO_CODE="$(sudo -n cat /tmp/po-secret/pair-code)" python3 - << 'EOF2'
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
time.sleep(2)


def open_stream():
    st = socket.create_connection(("127.0.0.1", 8099), timeout=10)
    st.sendall(b"GET /state HTTP/1.1\r\nHost: car\r\n\r\n")
    st.settimeout(0.2)
    return st


st = open_stream()
time.sleep(0.5)
flood = threading.Thread(target=lambda: at_once([(None, "127.0.0.5")] * 15))
flood.start()
time.sleep(0.3)
right = request(code)
flood.join()
st.close()
print("E. right code with a stream open and 15 requests without a code held:", right)
bad += "202" not in right
time.sleep(2)

# Sent on a timetable without waiting for answers (a wrong code's answer comes after 1 s).
plan = [(0.0, "127.0.0.6")] + [(0.85, p) for p in ("127.0.0.7", "127.0.0.8", "127.0.0.9")] + \
       [(1.1, p) for p in ("127.0.0.10", "127.0.0.11", "127.0.0.2", "127.0.0.3")]
got_f = [None] * len(plan)
t0 = time.monotonic()


def at(i, when, peer):
    time.sleep(max(0.0, t0 + when - time.monotonic()))
    got_f[i] = request(wrong, peer)


ts = [threading.Thread(target=at, args=(i, w, p)) for i, (w, p) in enumerate(plan)]
for t in ts:
    t.start()
for t in ts:
    t.join()
last7 = got_f[1:]
compared = sum("401" in g for g in last7)
print("F. wrong codes compared among the last 7 (sent within 0.25 s):", compared)
bad += compared > 4
time.sleep(2)

st = open_stream()
beats, gaps, last = 0, [], time.monotonic()
stop = [False]


def watch():
    global beats, last
    while not stop[0]:
        try:
            b = st.recv(4096)
        except socket.timeout:
            continue
        except OSError:
            break
        if not b:
            break
        if b"heartbeat" in b or b"event: state" in b:
            now = time.monotonic()
            gaps.append(now - last)
            last = now
            beats += 1


w = threading.Thread(target=watch)
w.start()
time.sleep(1)
answers = at_once([(None, "127.0.0.4")] * 30)
time.sleep(1)
stop[0] = True
w.join()
st.close()
answered = sum(a != "(no answer)" for a in answers)
worst = max(gaps[1:]) if len(gaps) > 1 else 99
print("G. 30 connections at once with a stream open: %d answered; the stream's longest wait %s 1 s"
      % (answered, "under" if worst < 1.0 else "over"))
bad += answered < 30 or worst >= 1.0
print("BRIDGE_GUESS probe bad=%d %s" % (bad, "PASS" if bad == 0 else "FAIL"))
sys.exit(1 if bad else 0)
EOF2
rc=$?
p=$(sudo -n pidin -p bridge arguments | awk '/ 8099 *$/ {print $1}' | head -1)
[ -n "$p" ] && sudo -n kill $p
for n in 2 3 4 5 6 7 8 9 10 11; do sudo -n ifconfig lo0 127.0.0.$n -alias; done
echo "BRIDGE_GUESS verdict rc=$rc"
exit $rc
