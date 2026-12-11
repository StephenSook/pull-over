# The bridge's HTTP parsing and replies, from inside the guest, against a test bridge on
# port 8099 (the stack's own bridge on 8080 is left alone). The test bridge allows two
# origins: http://ok.test and a long one (about 420 characters). The pairing code is read
# from the root-only file into the client's environment and never printed.
#   1. OPTIONS from the long allowed origin: one whole, printable response that echoes
#      the origin exactly (no bytes past the reply).
#   2. A well-formed POST /settings (right side) from the long origin with the code: a
#      clean 202 that echoes the origin exactly.
#   3. Content-Length present but empty, body starting with digits: 400.
#   4. "v":1.5: 400 (only the integer 1 is protocol version 1).
#   4b. {"v":1,"side":"left" with no closing brace: 400 (the whole object must parse).
#   5. Controls: GET /health 200, and a well-formed request for the right side 202. (This test
#      bridge is not the bridge named in /po_dir, so pullover refuses its side requests:
#      202 with accepted false.)
# Pass (exit 0) when every case gives its wanted answer and the test bridge still answers.
. /tmp/po/tests/lib.sh

LONG="http://$(python3 -c 'print("a" * 400)').test"
echo "bridge binary: $(openssl dgst -sha256 $B/bridge | sed 's/.*= //')"
nohup sudo -n python3 -c "$DETACH" env PO_BRIDGE_ORIGINS="http://ok.test,$LONG" $B/bridge 8099 \
    > $L/bridge-http.log 2>&1 &
i=0
while [ $i -lt 10 ] && ! grep -q "bridge pid=" $L/bridge-http.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
sleep 1
PO_CODE="$(sudo -n cat /tmp/po-secret/pair-code)" PO_LONG="$LONG" python3 - << 'EOF'
import os, socket, sys

CODE = (os.environ["PO_CODE"].splitlines() or [""])[0].strip()  # the code is the first line
LONG = os.environ["PO_LONG"]
bad = 0


def ask(raw: bytes) -> bytes:
    s = socket.create_connection(("127.0.0.1", 8099), timeout=5)
    s.sendall(raw)
    out = b""
    try:
        while True:
            b = s.recv(4096)
            if not b:
                break
            out += b
    except socket.timeout:
        pass
    s.close()
    return out


def status(resp: bytes) -> str:
    return resp.split(b"\r\n", 1)[0].decode("latin-1")


def clean(resp: bytes) -> bool:
    """Printable ASCII and CR/LF only; the header block ends with a blank line."""
    return all(32 <= c < 127 or c in (10, 13) for c in resp) and b"\r\n\r\n" in resp


def want(name: str, ok: bool, note: str) -> None:
    global bad
    print(("ok   " if ok else "BAD  ") + name + ": " + note)
    if not ok:
        bad += 1


def post(body: bytes, length: str, origin: str = "") -> bytes:
    head = "POST /settings HTTP/1.1\r\nHost: car\r\nAuthorization: Bearer " + CODE + "\r\n"
    if origin:
        head += "Origin: " + origin + "\r\n"
    head += "Content-Type: application/json\r\nContent-Length:" + length + "\r\n\r\n"
    return ask(head.encode() + body)


acao = ("Access-Control-Allow-Origin: " + LONG + "\r\n").encode()

r = ask(("OPTIONS /settings HTTP/1.1\r\nHost: car\r\nOrigin: " + LONG + "\r\n\r\n").encode())
want("OPTIONS, long allowed origin", clean(r) and acao in r and r.endswith(b"\r\n\r\n") and status(r).endswith("204 No Content"),
     "%s, %d bytes, clean=%s, origin echoed=%s" % (status(r), len(r), clean(r), acao in r))

body = b'{"v":1,"side":"right"}'
r = post(body, " %d" % len(body), LONG)
want("POST from the long allowed origin", clean(r) and acao in r and "202" in status(r),
     "%s, %d bytes, clean=%s, origin echoed=%s" % (status(r), len(r), clean(r), acao in r))

r = post(b"%d" % len(body) + body, "")
want("POST, empty Content-Length, body starts with digits", "400" in status(r), status(r))

half = b'{"v":1.5,"side":"right"}'
r = post(half, " %d" % len(half))
want('POST, "v":1.5', "400" in status(r), status(r))

open_body = b'{"v":1,"side":"left"'
r = post(open_body, " %d" % len(open_body))
want("POST, a JSON object without its closing brace", "400" in status(r), status(r))

r = ask(b"GET /health HTTP/1.1\r\nHost: car\r\n\r\n")
want("control: GET /health", "200" in status(r), status(r))
r = post(body, " %d" % len(body))
want("control: well-formed request for the right side", "202" in status(r), status(r))

print("BRIDGE_HTTP probe bad=%d" % bad)
sys.exit(1 if bad else 0)
EOF
rc=$?
p=$(sudo -n pidin -p bridge arguments 2>/dev/null | grep " 8099" | awk '{print $1}')
echo "test bridge pid=${p:-none}"
[ -n "$p" ] && sudo -n kill $p
grep -v "^$" $L/bridge-http.log | sed "s/code=[A-Z0-9]*/code=<redacted>/" | tail -6
echo "BRIDGE_HTTP verdict rc=$rc"
exit $rc
