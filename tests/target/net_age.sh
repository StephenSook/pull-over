# Network audio: no old samples in a current block, and a source change interrupts a
# connect that hangs (Codex round 2). Test streamers in the guest (the tcp source's POPCM001
# header, REPLAY; the recorded clip); no --mix.
#   A. Four 512-sample pieces 200 ms apart (inside the 250 ms quiet limit), then silence:
#      they fill the 2048-sample prefill only with samples up to 0.6 s old. Want no block
#      from them (the old mic made blocks of 0.4 to 0.6 s old audio stamped as current).
#   B. A source whose connect hangs (a listener whose backlog is full drops the SYN), then
#      after 1 s a good source: want at least 20 blocks from the good one within 3 s (the
#      old worker sat in connect()).
# Pass (exit 0) when A and B hold.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
seq_now() { $P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p'; }
python3 - << 'EOF2' > $L/net-age.log 2>&1 &
import socket, threading, time, wave
w = wave.open("/tmp/po/clips/under-music.wav", "rb")
pcm = w.readframes(w.getnframes())

def staggered():
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 7096)); s.listen(1); s.settimeout(60)
    c, _ = s.accept()
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    c.sendall(b"POPCM001" + bytes([2]))
    for k in range(4):
        c.sendall(pcm[k * 1024:(k + 1) * 1024])
        time.sleep(0.2)
    time.sleep(4)
    c.close()

def stuck():
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 7095)); s.listen(1)
    fill = []
    for _ in range(4):  # fill the backlog; nothing is ever accepted
        f = socket.socket(); f.setblocking(False)
        try:
            f.connect(("127.0.0.1", 7095))
        except BlockingIOError:
            pass
        fill.append(f)
    time.sleep(30)

def good():
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", 7097)); s.listen(1); s.settimeout(60)
    c, _ = s.accept()
    c.sendall(b"POPCM001" + bytes([2]))
    t0 = time.monotonic(); sent = 0
    while time.monotonic() - t0 < 6:
        chunk = pcm[sent % len(pcm):][:1024]
        c.sendall(chunk); sent += len(chunk)
        target = t0 + sent / 32000.0
        if target > time.monotonic():
            time.sleep(target - time.monotonic())
    c.close()

for f in (staggered, stuck, good):
    threading.Thread(target=f, daemon=True).start()
time.sleep(40)
EOF2
sp=$!
sleep 2
sudo -n $P source none > /dev/null
sleep 1
echo "== A. pieces 200 ms apart"
a=$(seq_now)
sudo -n $P source tcp 127.0.0.1:7096 | head -1
sleep 3
b=$(seq_now)
n=$((b - a))
echo "blocks from the staggered pieces: $n"
[ $n -eq 0 ] || { echo "FAIL A"; bad=$((bad + 1)); }
echo "== B. a connect that hangs, then a good source"
sudo -n $P source tcp 127.0.0.1:7095 | head -1
sleep 1
a=$(seq_now)
sudo -n $P source tcp 127.0.0.1:7097 | head -1
sleep 3
b=$(seq_now)
n=$((b - a))
echo "blocks from the good source within 3 s: $n"
[ $n -ge 20 ] || { echo "FAIL B"; bad=$((bad + 1)); }
kill $sp 2> /dev/null
sudo -n $P source none --mix > /dev/null
echo "NET_AGE verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
