# Network audio that waited in the socket is not published as current (Codex round 3,
# MEDIUM). A test streamer in the guest sends paced audio (tcp source, POPCM001 header,
# REPLAY) in 1,024-sample chunks; every sample of chunk k is the number k, so a block's
# first sample says which chunk it came from. A ticker in the streamer writes the chunk
# number due now. mic is stopped (SIGSTOP) for 2 s while the streamer keeps sending, so
# about 2 s of audio waits in the socket; then mic continues.
# Counted: blocks published after mic continues whose chunk was due more than 4 chunks
# (256 ms) before the moment mic continued. Want 0. The old reader stamped the backlog with
# the time it read it, so the stale chunks went out in current blocks.
# Counts only; no times are printed.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
po_stop
po_start
python3 - << 'EOF2' > $L/net-backlog.log 2>&1 &
import socket, struct, threading, time
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 7099)); s.listen(1); s.settimeout(60)
c, _ = s.accept()
c.sendall(b"POPCM001" + bytes([2]))
t0 = time.monotonic()

def ticker():
    while time.monotonic() - t0 < 30:
        with open("/tmp/po/log/feed-k.tmp", "w") as f:
            f.write("%d\n" % (int((time.monotonic() - t0) / 0.064) + 1))
        import os; os.replace("/tmp/po/log/feed-k.tmp", "/tmp/po/log/feed-k")
        time.sleep(0.01)

threading.Thread(target=ticker, daemon=True).start()
k = 1
while time.monotonic() - t0 < 25:
    c.sendall(struct.pack("<h", k) * 1024)
    k += 1
    due = t0 + (k - 1) * 0.064
    if due > time.monotonic():
        time.sleep(due - time.monotonic())
c.close()
EOF2
sleep 1
sudo -n $P source tcp 127.0.0.1:7099 | head -1
sleep 4
mp=$(po_pid mic)
sudo -n kill -STOP $mp
sleep 2
s0=$($B/po_ring newest | sed -n 's/^newest seq=\([0-9]*\).*/\1/p')
kr=$(cat $L/feed-k)
sudo -n kill -CONT $mp
sleep 2
need "block and chunk numbers at the moment mic continued" "$s0" "$kr" || bad=$((bad + 1))
$B/po_ring dump $((s0 + 1)) 40 > $L/net-backlog-ring.txt || { echo "FAIL the ring was not read: $(head -1 $L/net-backlog-ring.txt)"; bad=$((bad + 1)); }
n=$(grep -cE '^block seq=[0-9]+ epoch=[0-9]+ first=-?[0-9]+$' $L/net-backlog-ring.txt)
old=$(awk -v kr="$kr" '/^block seq=/ {split($4, a, "="); if (a[2] + 0 > 0 && a[2] + 0 < kr - 4) n++} END {print n + 0}' $L/net-backlog-ring.txt)
echo "blocks published after mic continued: $n; of them from chunks due more than 4 chunks earlier: $old"
[ $n -gt 0 ] || { echo "FAIL no blocks after mic continued"; bad=$((bad + 1)); }
[ $old -eq 0 ] || { echo "FAIL stale audio was published as current"; bad=$((bad + 1)); }
sudo -n $P source none > /dev/null
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "NET_BACKLOG verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
