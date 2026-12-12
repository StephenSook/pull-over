# Lane PO-SND: does the virtio sound driver count returned playback periods as errors? (QNX sh)
#
#   sh snd_vsnd_counts.sh <dir> <driver.so>
#
# <dir> is the staged sound stack (see snd_card.sh). The given driver build is copied in as
# dll/sndrv-ctrl-virtio_snd.so, io-snd is started with virtio.conf, a 3 s 1 kHz tone (made here)
# is played with aplay through plughw:0,0, and the driver's own counters are read with its
# vsnd-info tool (counts only). Exit 0 when the driver returned periods with no error.
D=$1
DRV=$2
if [ -z "$D" ] || [ ! -f "$DRV" ]; then echo "usage: snd_vsnd_counts.sh <dir> <driver.so>"; exit 2; fi
export LD_LIBRARY_PATH="$D/lib:$D/dll:$LD_LIBRARY_PATH"
snd_count() { sudo -n pidin -f an 2>/dev/null | awk '$2 ~ /(^|\/)io-snd$/' | wc -l | tr -d ' '; }

sudo -n slay -f -Q io-snd > /dev/null 2>&1
i=0
while [ $i -lt 60 ] && [ "$(snd_count)" -ne 0 ]; do sleep 1; i=$((i + 1)); done
if [ "$(snd_count)" -ne 0 ]; then echo "FAIL io-snd did not stop"; exit 2; fi
cp "$DRV" "$D/dll/sndrv-ctrl-virtio_snd.so" || exit 2
echo "driver: $DRV sha256 $(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$DRV")"

python3 -c '
import math, struct, wave
w = wave.open("/tmp/snd-tone1k.wav", "wb")
w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
w.writeframes(b"".join(struct.pack("<hh", v, v) for v in
              (int(8000 * math.sin(2 * math.pi * 1000 * i / 48000)) for i in range(48000 * 3))))
w.close()'

sudo -n env LD_LIBRARY_PATH="$LD_LIBRARY_PATH" "$D/bin/io-snd" -c "$D/virtio.conf"
i=0
while [ $i -lt 20 ] && [ ! -e /dev/snd/pcmC0D0p ]; do sleep 1; i=$((i + 1)); done
echo "== aplay -D plughw:0,0 (3 s, 1 kHz)"
"$D/bin/aplay" -q -D plughw:0,0 /tmp/snd-tone1k.wav
echo "aplay rc=$?"
echo "== driver counters (vsnd-info)"
info=$("$D/bin/vsnd-info" 2>&1)
echo "$info" | grep counters | tr ' ' '\n' | grep -E '^(submitted|returned_ok|returned_error)='
sudo -n slay -f -Q io-snd > /dev/null 2>&1

ok=$(echo "$info" | tr ' ' '\n' | sed -n 's/^returned_ok=//p')
err=$(echo "$info" | tr ' ' '\n' | sed -n 's/^returned_error=//p')
if [ -z "$ok" ] || [ -z "$err" ]; then echo "FAIL no driver counters read"; exit 1; fi
if [ "$err" -eq 0 ] && [ "$ok" -gt 0 ]; then
    echo "PASS $ok playback periods returned, 0 counted as errors"
    exit 0
fi
echo "FAIL $err of $((ok + err)) returned playback periods counted as errors"
exit 1
