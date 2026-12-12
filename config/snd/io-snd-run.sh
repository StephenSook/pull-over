#!/bin/sh
# SLM's po-io-snd component, in a boot image built with tools/build_ifs_po.py --sound.
#
# io-snd (QNX's sound server) puts itself in the background once its card is up, and SLM
# watches the process it started, so this script stays in the foreground for it: it starts
# io-snd with the virtio sound card (config/snd/io-snd-virtio.conf), waits for the capture
# device, then stays while the device is there. When io-snd dies its devices go, this exits,
# and SLM restarts the component. A TERM from SLM stops io-snd as well.
# (No function may be called "stop": in QNX's ksh that name is a built-in alias.)
PATH=/proc/boot:/bin:/usr/bin:/sbin:/usr/sbin
snd_pids() {
    pidin -f an 2>/dev/null | while read pid name; do
        [ "$name" = "proc/boot/io-snd" ] && echo "$pid"
    done
}
end_snd() {
    for p in $(snd_pids); do kill "$p"; done
    exit "$1"
}
trap 'end_snd 0' TERM INT
/proc/boot/io-snd -c /proc/boot/io-snd-virtio.conf || exit 1
waitfor /dev/snd/pcmC0D1c 20 || end_snd 1
echo "io-snd-run: io-snd is up: playback /dev/snd/pcmC0D0p, capture /dev/snd/pcmC0D1c"
while [ -e /dev/snd/pcmC0D1c ]; do sleep 1; done
echo "io-snd-run: the capture device is gone; exiting so SLM restarts io-snd"
exit 1
