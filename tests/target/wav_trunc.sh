# A WAV whose header claims far more data than the file holds (Codex round 3, HIGH). The
# file is 108 bytes; its data chunk says 0x7ffffff0 bytes. The old loader sized its buffer
# from that claim before reading, on mic's only dispatch thread (the one that also takes the
# 64 ms timer pulses).
#   A. With a looped song as the source, ask mic to switch to the truncated file. Want: the
#      request refused, mic still the same process, mic never behind on its timer, and the
#      song still the source.
#   B. A valid 4 MB clip (the size cap), loaded 5 times while the song plays: each load and
#      each return to the song accepted, and mic never behind on its timer.
# Pass (exit 0) when A and B hold. Counts only; no times are printed.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
field() { echo "$2" | tr ' ' '\n' | grep "^$1=" | head -1 | cut -d= -f2; }
po_stop
po_start
python3 - << 'EOF2'
import struct
fmt = struct.pack("<HHIIHH", 1, 1, 16000, 32000, 2, 16)
data = bytes(64)
with open("/tmp/po/clips/trunc.wav", "wb") as f:
    f.write(b"RIFF" + struct.pack("<I", 4 + 24 + 8 + len(data)) + b"WAVE")
    f.write(b"fmt " + struct.pack("<I", 16) + fmt)
    f.write(b"data" + struct.pack("<I", 0x7FFFFFF0) + data)
src = open("/tmp/po/clips/song.wav", "rb").read()
pcm = src[44:]
n = (4 << 20) - 44
with open("/tmp/po/clips/big4.wav", "wb") as f:
    f.write(b"RIFF" + struct.pack("<I", 36 + n) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt)
    f.write(b"data" + struct.pack("<I", n) + (pcm * (n // len(pcm) + 1))[:n])
EOF2
ls -ln /tmp/po/clips/trunc.wav /tmp/po/clips/big4.wav | awk '{print $5, $9}'
sudo -n $P source wav $C/song.wav --loop > /dev/null
sleep 2
mp=$(po_pid mic)
behind0=$(grep -c "behind by" $L/mic.log)
echo "== A. the truncated file"
sudo -n $P source wav $C/trunc.wav > $L/trunc-src.log 2>&1
cat $L/trunc-src.log
sleep 2
mq=$(po_pid mic)
s=$($P status)
behind1=$(grep -c "behind by" $L/mic.log)
echo "mic pid before=$mp after=${mq:-none}; timer skips during A: $((behind1 - behind0)); source=$(field source "$s")"
grep -q "rc=0 " $L/trunc-src.log && { echo "FAIL A: the file was accepted"; bad=$((bad + 1)); }
[ "$mp" = "$mq" ] || { echo "FAIL A: mic is not the same process"; bad=$((bad + 1)); }
[ $((behind1 - behind0)) -eq 0 ] || { echo "FAIL A: mic fell behind its timer"; bad=$((bad + 1)); }
[ "$(field source "$s")" = "REPLAY" ] || { echo "FAIL A: the song is no longer the source"; bad=$((bad + 1)); }
echo "== B. a 4 MB clip, 5 times"
if [ -n "$mq" ]; then
    sudo -n $P source wav $C/song.wav --loop > /dev/null
    sleep 1
    b0=$(grep -c "behind by" $L/mic.log)
    k=0
    refused=0
    while [ $k -lt 5 ]; do
        sudo -n $P source wav $C/big4.wav || refused=$((refused + 1))
        sudo -n $P source wav $C/song.wav --loop > /dev/null || refused=$((refused + 1))
        k=$((k + 1))
    done
    [ $refused -eq 0 ] || { echo "FAIL B: $refused of 10 valid source requests were refused"; bad=$((bad + 1)); }
    sleep 1
    b1=$(grep -c "behind by" $L/mic.log)
    echo "timer skips during B: $((b1 - b0))"
    [ $((b1 - b0)) -eq 0 ] || { echo "FAIL B: mic fell behind its timer"; bad=$((bad + 1)); }
else
    echo "FAIL B: no mic"; bad=$((bad + 1))
fi
sudo -n python3 -c "import os; [os.remove(p) for p in ('/tmp/po/clips/trunc.wav', '/tmp/po/clips/big4.wav')]"
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "WAV_TRUNC verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
