# The microphone's stream epoch stays unique when mic restarts (Codex round 3, MEDIUM). A
# hint carries the epoch of the blocks it judged; if a restarted mic reuses an epoch, the
# listener can take a hint about the old stream for the new one.
#   1. A fresh stack, one replay: the newest block's epoch E1.
#   2. mic is killed and started again, the same replay: the newest block's epoch E2.
# Pass (exit 0) when E2 differs from E1. The old mic started at the same epoch every time.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
po_stop
po_start
sudo -n $P replay $C/siren.wav > /dev/null 2>&1
e1=$($B/po_ring newest | sed -n 's/.* epoch=\([0-9]*\).*/\1/p')
mp=$(po_pid mic)
echo "first mic pid=$mp: newest epoch E1=$e1"
sudo -n kill -9 $mp
sleep 1
nohup sudo -n python3 -c "$DETACH" $B/mic > $L/mic.log 2>&1 &
wait_dev /dev/mic
sleep 1
sudo -n $P replay $C/siren.wav > /dev/null 2>&1
e2=$($B/po_ring newest | sed -n 's/.* epoch=\([0-9]*\).*/\1/p')
echo "restarted mic pid=$(po_pid mic): newest epoch E2=$e2"
[ -n "$e1" ] && [ -n "$e2" ] && [ "$e1" != "$e2" ] || { echo "FAIL the epoch repeats after a restart"; bad=1; }
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "EPOCH_RESTART verdict failed=$bad rc=$bad"
[ $bad -eq 0 ]
