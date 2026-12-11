# A very large WAV is refused before it is read (Codex round 2: loading a large file holds
# mic's only timer and device thread). A 6 MB clip (about 3 minutes, silence) is made in
# the guest and requested as mic's source. Pass (exit 0) when the request is refused
# (rc not 0) and mic keeps the stereo source running (at least 20 blocks in 2 s after).
. /tmp/po/tests/lib.sh

P=$B/pullctl
F=/tmp/po/clips/big.wav
python3 -c "
import wave
w = wave.open('$F', 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
w.writeframes(bytes(6 * 1024 * 1024)); w.close()"
ls -ln $F | awk '{print "clip bytes:", $5}'
sudo -n $P source none --mix > /dev/null
sleep 1
out=$(sudo -n $P source wav $F | head -1)
echo "$out"
a=$($P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
sleep 2
b=$($P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
n=$((b - a))
echo "blocks in 2 s after the request: $n"
python3 -c "import os; os.remove('$F')"
sudo -n $P source none --mix > /dev/null
echo "$out" | grep -q " rc=0 " && v=1 || v=0
[ $n -ge 20 ] || v=1
echo "WAV_BIG verdict rc=$v"
exit $v
