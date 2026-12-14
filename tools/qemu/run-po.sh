#!/bin/bash
# Boot Pull Over's QNX 8.0 x86_64 guest under TCG (QEMU on a Mac).
#
# Install: copy this file to the guest's folder as run.sh (for example
# qnx-env/qemu-run/po/run.sh), next to overlay.qcow2 and ifs-po.bin. It runs from that folder.
#   - ifs-po.bin: our boot image, from tools/build_ifs_po.py (the quickstart IFS plus the
#     alert stack and its SLM config).
#   - overlay.qcow2: a copy-on-write overlay over the shared quickstart disk
#     (../disk-qemu.qcow2, kept read-only). It is the system disk, on the IDE bus (devb-eide).
#   - media.img (optional): the stereo's own disk, from tools/build_media_po.py. When it is
#     there, it is attached to an AHCI (SATA) controller, a different bus with a different
#     driver (devb-ahci) from the system disk, so the media driver can be stopped on its own.
# Nothing QNX ships goes in the repo (licence 4.6(g)); only this script and the recipe do.
# The shared stock image ../ifs.bin is never used or changed here: another guest boots it.
#
# Settings (environment; the defaults are the po guest's):
#   PO_SSH_PORT (2222) and PO_HTTP_PORT (8090): the Mac ports forwarded to the guest's 22 and 8080.
#   PO_SMP (4), PO_MEM (4G), PO_MAC (52:54:00:cf:bf:01), PO_MEDIA (media.img; "none" leaves it out).
# Extra QEMU flags (audio, for example) come from QEMU_EXTRA.
set -u
cd "$(dirname "$0")"
if [ ! -f ifs-po.bin ]; then echo "no ifs-po.bin here: run tools/build_ifs_po.py --out $(pwd)/ifs-po.bin"; exit 1; fi
if [ -f qemu.pid ] && kill -0 "$(cat qemu.pid)" 2>/dev/null; then echo "already running pid $(cat qemu.pid)"; exit 0; fi
python3 -I -c 'import os
for f in ("serial.sock","monitor.sock","qemu.pid"):
    if os.path.exists(f): os.remove(f)'
# The po guest's forwards (the dash reads its state stream on Mac port 8090); another guest
# sets its own ports.
NETDEV="user,id=net0,hostfwd=tcp:127.0.0.1:2222-:22,hostfwd=tcp:127.0.0.1:8090-:8080"
if [ -n "${PO_SSH_PORT:-}${PO_HTTP_PORT:-}" ]; then
  NETDEV="user,id=net0,hostfwd=tcp:127.0.0.1:${PO_SSH_PORT:-2222}-:22,hostfwd=tcp:127.0.0.1:${PO_HTTP_PORT:-8090}-:8080"
fi
MEDIA=${PO_MEDIA:-media.img}
MEDIA_ARGS=()
if [ "$MEDIA" != none ] && [ -f "$MEDIA" ]; then
  MEDIA_ARGS=(-device ahci,id=ahci0
              -drive "file=$MEDIA,if=none,id=media0,format=raw"
              -device ide-hd,drive=media0,bus=ahci0.0)
fi
qemu-system-x86_64 \
  -smp "${PO_SMP:-4}" -cpu max -m "${PO_MEM:-4G}" \
  -drive file=overlay.qcow2,if=ide,id=drv0 \
  -netdev "$NETDEV" \
  -device "virtio-net-pci,netdev=net0,mac=${PO_MAC:-52:54:00:cf:bf:01}" \
  -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 \
  ${MEDIA_ARGS[@]+"${MEDIA_ARGS[@]}"} \
  -kernel ifs-po.bin \
  -chardev socket,id=ser0,path=serial.sock,server=on,wait=off,logfile=serial-boot.log,logappend=off \
  -serial chardev:ser0 -monitor unix:monitor.sock,server=on,wait=off \
  -display none -daemonize -pidfile qemu.pid ${QEMU_EXTRA:-}
rc=$?
if [ $rc -ne 0 ]; then echo "QEMU did not start (exit $rc)"; exit $rc; fi
pid=$(cat qemu.pid 2>/dev/null)
if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then echo "QEMU is not running (pid ${pid:-none})"; exit 1; fi
echo "started pid $pid"
