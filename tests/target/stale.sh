# Old network audio is not judged as current (Codex review 4.1). A test streamer in the guest
# (127.0.0.1:7091, the tcp source's POPCM001 header, labelled REPLAY) sends one second of a
# recorded siren at once, then keeps the connection open and sends nothing for four seconds.
# All of that audio arrived at one moment, so mic may turn at most a short tail of it into
# blocks after the feed went quiet. Counts the blocks mic made from the tcp source.
# Pass (exit 0) when the burst was sent and mic took it, and that count is 1 to 6 (at most 384
# ms of audio); the old mic made a block of the whole second (about 15).
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
python3 - << 'EOF2' &
import socket, time, wave
w = wave.open("/tmp/po/clips/under-music.wav", "rb")
w.setpos(8 * 1024)  # where the siren starts in this clip
pcm = w.readframes(16000)
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 7091))
s.listen(1)
s.settimeout(20)
c, _ = s.accept()
c.sendall(b"POPCM001" + bytes([2]) + pcm)
print("streamer: sent %d bytes at once, now quiet" % (9 + len(pcm)), flush=True)
time.sleep(4)
c.close()
EOF2
sp=$!
sleep 1
sudo -n $P source none > /dev/null
sleep 1
before=$($P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
sudo -n $P source tcp 127.0.0.1:7091
src=$?
sleep 5
after=$($P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
wait $sp
sent=$?
sudo -n $P source none --mix > /dev/null
need "mic_seq" "$before" "$after" || before=$after
n=$((after - before))
echo "streamer rc=$sent, source tcp rc=$src"
echo "blocks from the tcp source after one burst: $n (mic_seq $before -> $after)"
[ $sent -eq 0 ] && [ $src -eq 0 ] && [ $n -ge 1 ] && [ $n -le 6 ] && v=0 || v=1
echo "STALE verdict rc=$v"
exit $v
