# After a stall, the bridge reads pullover again before it answers a request (Codex review
# 4.3). A test bridge on port 8099 (the stack's own bridge is left alone) accepts a client;
# then the test bridge is stopped with SIGSTOP, the state changes (mic to no source: the
# warning path goes to NO SOUND), the client sends GET /state.json, and the bridge is
# continued. Pass (exit 0) when the answer is the new state (NO_SOUND): the old bridge
# answered from the state it read before the stall. Control: before the stall the same
# request answers the running state (LISTENING, MIXED).
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
sudo -n $P source none --mix > /dev/null
nohup sudo -n python3 -c "$DETACH" $B/bridge 8099 > $L/bridge-stall.log 2>&1 &
i=0
while [ $i -lt 10 ] && ! grep -q "bridge pid=" $L/bridge-stall.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
bp=$(sudo -n pidin -p bridge arguments | awk '/ 8099 *$/ {print $1}' | head -1)
echo "test bridge pid=$bp"
sleep 2
PO_BRIDGE_PID=$bp PO_PULLCTL=$P python3 - << 'EOF2'
import json, os, socket, subprocess, sys, time

pid, pullctl = os.environ["PO_BRIDGE_PID"], os.environ["PO_PULLCTL"]
REQ = b"GET /state.json HTTP/1.1\r\nHost: car\r\n\r\n"


def body(sock):
    out = b""
    while True:
        b = sock.recv(4096)
        if not b:
            break
        out += b
    return json.loads(out.split(b"\r\n\r\n", 1)[1])


c = socket.create_connection(("127.0.0.1", 8099), timeout=10)
c.sendall(REQ)
before = body(c)
c.close()
print("control: state=%s source=%s" % (before["state"], before["source"]))
s = socket.create_connection(("127.0.0.1", 8099), timeout=10)
time.sleep(0.5)  # the bridge has accepted this client
subprocess.run(["sudo", "-n", "kill", "-STOP", pid], check=True)
subprocess.run(["sudo", "-n", pullctl, "source", "none"], check=True, capture_output=True)
time.sleep(1.5)  # pullover now says NO_SOUND; the stopped bridge has not read it
s.sendall(REQ)
subprocess.run(["sudo", "-n", "kill", "-CONT", pid], check=True)
after = body(s)
truth = subprocess.run([pullctl, "status"], capture_output=True, text=True).stdout.split()[1]
print("after the stall: bridge answered state=%s; pullctl reads %s" % (after["state"], truth))
ok = before["state"] == "LISTENING" and after["state"] == "NO_SOUND" and truth == "state=NO_SOUND"
print("BRIDGE_STALL probe %s" % ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
EOF2
rc=$?
sudo -n kill $bp 2> /dev/null
sudo -n $P source none --mix > /dev/null
echo "BRIDGE_STALL verdict rc=$rc"
exit $rc
