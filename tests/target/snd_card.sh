# Lane PO-SND: start QNX's io-snd with one card config and report what it found (QNX sh).
#
#   sh snd_card.sh <dir> <conf>
#
# <dir> holds the sound stack staged from the SDP (bin/io-snd, lib/, dll/) and <conf> is an io-snd
# config in it (io_snd_hda.conf: QNX's own Intel HDA driver; virtio.conf: the virtio sound driver).
# Nothing from QNX is in this repo: the folder is made in the build container
# (tools/snd/stage_snd.sh) and pushed to the guest.
#
# Prints the sound PCI device QEMU gave the guest, io-snd's own log lines for this start
# (slog2, without time stamps: licence 4.6(i)), and /dev/snd. Exit 0 only when io-snd is running
# with a playback (pcmC0D0p) and a capture (pcmC0D1c) device.
D=$1
CONF=$2
if [ -z "$D" ] || [ ! -f "$D/$CONF" ]; then echo "usage: snd_card.sh <dir> <conf in dir>"; exit 2; fi

echo "== sound PCI devices (class 04, multimedia)"
sudo -n pci-tool -v 2>/dev/null | awk '/^B[0-9]/ {dev=$0} /vid\/did/ {vd=$2} /class\/subclass/ {if ($2 ~ /^04/) print dev, "vid/did", vd, "class", $2}'

# io-snd runs as root and is named by its path (for example tmp/snd/bin/io-snd), so count it
# from root's full process list, not with "pidin -p io-snd".
snd_count() { sudo -n pidin -f an 2>/dev/null | awk '$2 ~ /(^|\/)io-snd$/' | wc -l | tr -d ' '; }
if [ "$(snd_count)" -ne 0 ]; then
    echo "FAIL io-snd is already running; stop it first"
    exit 2
fi

# The io_snd log buffers that exist before this start, so only this start's lines are shown.
before=$(sudo -n slog2info 2>/dev/null | awk '{print $4}' | grep '^io_snd\.' | sort -u | tr '\n' ' ')

echo "== io-snd -c $CONF"
sudo -n env LD_LIBRARY_PATH="$D/lib:$D/dll:$LD_LIBRARY_PATH" "$D/bin/io-snd" -c "$D/$CONF"
echo "io-snd rc=$?"
i=0
while [ $i -lt 20 ] && [ ! -e /dev/snd/pcmC0D1c ]; do sleep 1; i=$((i + 1)); done
sleep 2

echo "== io-snd log (this start only, time stamps removed)"
sudo -n slog2info 2>/dev/null | awk -v before=" $before" '
    $4 ~ /^io_snd\./ && index(before, " " $4 " ") == 0 {
        line = ""; for (f = 7; f <= NF; f++) line = line " " $f
        print $4 line
    }' | grep -E '\[[0-9]+\]' | awk '/ado_pci_device\(218\)|Unable to attach to PCI device/ && !/293e/ {skipped++; next} {print} END {if (skipped) print "(" skipped " lines for PCI ids QEMU does not give this guest left out)"}'

echo "== result"
running=$(snd_count)
echo "io-snd processes: $running"
ls /dev/snd 2>&1 | tr '\n' ' '; echo
if [ "$running" -ge 1 ] && [ -e /dev/snd/pcmC0D0p ] && [ -e /dev/snd/pcmC0D1c ]; then
    echo "PASS io-snd is up with playback pcmC0D0p and capture pcmC0D1c"
    exit 0
fi
echo "FAIL io-snd has no playback and capture device"
exit 1
