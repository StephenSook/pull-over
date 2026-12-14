# Two reads of the state that are easy to get wrong:
#   1. The bridge before pullover has given it one state: STATE_DOWN, and no claim that the AI
#      check is on or that the stereo reference is good (nothing was read): ai OFFLINE, ref
#      NONE, source NONE, and an age that grows.
#   2. Two programs that read /dev/pullover in short reads at the same time: each gets one
#      whole JSON object. So does one that is slow while another opens, reads and closes 20
#      times (more than the 16 texts pullover keeps).
# Pass (exit 0) when both hold. Ages are compared here, never printed.
. /tmp/po/tests/lib.sh

bad=0
echo "== 1. the bridge with no pullover"
po_stop
sudo -n $B/po_shm_init > $L/shm_init.log 2>&1
[ ! -e /dev/pullover ] || { echo "FAIL 1: /dev/pullover is still there"; bad=$((bad + 1)); }
po_start_bridge
python3 - << 'EOF2'
import json, socket, sys, time


def state():
    s = socket.create_connection(("127.0.0.1", 8080), timeout=10)
    s.sendall(b"GET /state.json HTTP/1.1\r\nHost: car\r\n\r\n")
    out = b""
    while True:
        b = s.recv(4096)
        if not b:
            break
        out += b
    return json.loads(out.split(b"\r\n\r\n", 1)[1])


a = state()
time.sleep(2)
b = state()
print(" ".join("%s=%s" % (k, b[k]) for k in ("state", "ai", "ref", "source", "pattern", "trend", "boot_id")))
print("the age grows:", "yes" if b["age_ms"] > a["age_ms"] else "no")
ok = [b[k] for k in ("state", "ai", "ref", "source")] == ["STATE_DOWN", "OFFLINE", "NONE", "NONE"]
sys.exit(0 if ok and b["age_ms"] > a["age_ms"] else 1)
EOF2
[ $? -eq 0 ] || { echo "FAIL 1: the bridge claims more than it read"; bad=$((bad + 1)); }
sudo -n slay -f -Q bridge > /dev/null 2>&1

echo "== 2. two readers in 64-byte reads"
po_start
python3 - << 'EOF2'
import json, os, sys

fds = [os.open("/dev/pullover", os.O_RDONLY) for _ in range(2)]
text = [b"", b""]
done = [False, False]
while not all(done):
    for i, fd in enumerate(fds):
        if not done[i]:
            part = os.read(fd, 64)
            text[i] += part
            done[i] = not part
whole = 0
for i in range(2):
    try:
        whole += json.loads(text[i])["v"] == 1
    except ValueError:
        pass
    print("reader %d: %s" % (i + 1, "ends with the object's end" if text[i].endswith(b"}\n") else "cut off"))
print("whole objects: %d of 2" % whole)
slow = os.open("/dev/pullover", os.O_RDONLY)
got = os.read(slow, 64)
for _ in range(20):
    fd = os.open("/dev/pullover", os.O_RDONLY)
    os.read(fd, 4096)
    os.close(fd)
while True:
    part = os.read(slow, 64)
    if not part:
        break
    got += part
kept = got.endswith(b"}\n")
print("a slow reader, while another read 20 times:", "whole" if kept else "cut off")
sys.exit(0 if whole == 2 and kept else 1)
EOF2
[ $? -eq 0 ] || { echo "FAIL 2: a reader got part of an object"; bad=$((bad + 1)); }
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "FIRST_STATE verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
