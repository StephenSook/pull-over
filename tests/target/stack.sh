# Start the alert stack under our SLM instance (/dev/slm-po), from a pushed build or from the
# boot image, then run pullctl doctor (its exit code is this script's):
#   stack.sh build   binaries in /tmp/po/bin, config/slm/pullover.xml pushed to /tmp/po/cfg/
#   stack.sh boot    /proc/boot, the way the boot image starts it (config/ifs/slm-po.xml)
# Used to run the live condition on a build the boot image does not hold, without a reboot.
. /tmp/po/tests/lib.sh

po_stop
case $1 in
    build)
        [ -f /tmp/po/cfg/pullover.xml ] || { echo "no /tmp/po/cfg/pullover.xml"; exit 2; }
        po_start_supervised
        sleep 8
        ;;
    boot)
        nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
        sleep 12
        ;;
    *) echo "usage: stack.sh build|boot"; exit 2 ;;
esac
sudo -n pidin -p slm arguments
sudo -n pidin -p listener arguments
/proc/boot/pullctl doctor
