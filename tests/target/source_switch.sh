# Changing mic's source (Codex review 2.2, 2.3, 2.4). Test streamers run in the guest on
# loopback with the tcp source's POPCM001 header, labelled REPLAY; the audio is the recorded
# clip (a siren 6 dB under music). No --mix, so mic makes blocks only from the source.
#   1. A new tcp source is used even when the old peer stays connected and silent: blocks
#      from the new source within 3 s (want at least 20; the old worker waited in recv()).
#   2. A missing WAV leaves the current source running: blocks keep coming (want at least
#      15 in 2 s; the old mic dropped its network source before loading the file).
#   3. A WAV with no samples is refused (want rc not 0; the old mic accepted it).
#   4. A stream read in odd-sized pieces keeps its samples whole: the siren is heard (want
#      SIREN; the old mic dropped the odd byte, so every other piece was misaligned).
# The classifier hint cleared on a source change (also in this fix) has no test here.
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
bad=0
seq_now() { $P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p'; }
python3 - << 'EOF2' > $L/streamers.log 2>&1 &
import socket, threading, time, wave
w = wave.open("/tmp/po/clips/under-music.wav", "rb")
pcm = w.readframes(w.getnframes())

def serve(port, mode, hold):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(1)
    s.settimeout(60)
    c, _ = s.accept()
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    c.sendall(b"POPCM001" + bytes([2]))
    t0 = time.monotonic()
    if mode == "silent":
        time.sleep(hold)
    else:
        piece = 1001 if mode == "odd" else 1024
        sent = 0
        while time.monotonic() - t0 < hold:
            chunk = pcm[sent % len(pcm):][:piece]
            if len(chunk) < piece:
                chunk += pcm[:piece - len(chunk)]
            c.sendall(chunk)
            sent += len(chunk)
            target = t0 + sent / 32000.0
            if target > time.monotonic():
                time.sleep(target - time.monotonic())
    c.close()
    print("streamer %d (%s) done" % (port, mode), flush=True)

for port, mode, hold in ((7091, "silent", 10), (7092, "audio", 6), (7093, "audio", 6), (7094, "odd", 6)):
    threading.Thread(target=serve, args=(port, mode, hold)).start()
EOF2
sleep 1
sudo -n $P source none > /dev/null

echo "== 1. switch away from a silent peer"
sudo -n $P source tcp 127.0.0.1:7091 | head -1
sleep 1
a=$(seq_now)
sudo -n $P source tcp 127.0.0.1:7092 | head -1
sleep 3
b=$(seq_now)
n=$((b - a))
echo "blocks in 3 s after switching to the new source: $n"
[ $n -ge 20 ] || { echo "FAIL 1"; bad=$((bad + 1)); }

echo "== 2. a missing WAV leaves the running source"
sudo -n $P source tcp 127.0.0.1:7093 | head -1
sleep 1
sudo -n $P source wav /tmp/po/clips/no-such-clip.wav | head -1
a=$(seq_now)
sleep 2
b=$(seq_now)
n=$((b - a))
echo "blocks in 2 s after the refused WAV: $n"
[ $n -ge 15 ] || { echo "FAIL 2"; bad=$((bad + 1)); }

echo "== 3. a WAV with no samples"
python3 -c "
import wave
w = wave.open('/tmp/po/clips/empty.wav', 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.close()"
out=$(sudo -n $P source wav /tmp/po/clips/empty.wav | head -1)
echo "$out"
echo "$out" | grep -q " rc=0 " && { echo "FAIL 3"; bad=$((bad + 1)); }

echo "== 4. odd-sized pieces"
sudo -n $P source tcp 127.0.0.1:7094 | head -1
$P watch 5 > $L/odd-watch.log 2>&1
s=$(grep -c "^watch[-a-z]* state=SIREN" $L/odd-watch.log)
grep -E "^watch " $L/odd-watch.log | sed 's/age_ms=[0-9]*//' | sort -u | head -5
echo "watch lines with SIREN: $s"
[ $s -ge 1 ] || { echo "FAIL 4"; bad=$((bad + 1)); }

wait
cat $L/streamers.log
sudo -n $P source none --mix > /dev/null
echo "SOURCE_SWITCH verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
