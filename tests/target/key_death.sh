# A dead bridge's key must not be accepted from anyone else (Codex round 3, MEDIUM).
#   1. The stack and a bridge on port 8080, without SLM (so nothing restarts the bridge).
#   2. Root copies the key that bridge published in /po_bkey (as an attacker who read it
#      would have it). The key goes to a root-only file and is never printed.
#   3. The bridge is killed. An ordinary process (uid 1000) sends a side request with the
#      copied key: want refused (EPERM). The old pullover accepted any uid-1000 caller with
#      the key.
#   4. pullover is restarted, and the same request is sent again: want refused.
# Ends with the stack restarted from the boot image's SLM config.
. /tmp/po/tests/lib.sh

bad=0
po_stop
po_start
po_start_bridge
sleep 2
K=/tmp/po-secret/test-key
sudo -n sh -c "umask 077; $B/po_bridgeslot key > $K"
echo "key copied: $(sudo -n wc -c $K | awk '{print $1}') bytes (not shown)"
bp=$(po_pid bridge)
sudo -n kill -9 $bp
sleep 1
echo "bridge pid=$bp killed; running: $(po_pid bridge)"
echo "== 3. the copied key after the bridge died"
$B/po_side left --key "$(sudo -n cat $K)" > $L/key-death-3.log 2>&1
cat $L/key-death-3.log
grep -q "DCMD_PO_SIDE rc=1 " $L/key-death-3.log || { echo "FAIL 3: the copied key was accepted"; bad=$((bad + 1)); }
echo "== 4. again after pullover restarts"
po=$(po_pid pullover)
sudo -n kill $po
sleep 1
nohup sudo -n python3 -c "$DETACH" $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover
sleep 1
echo "pullover restarted: $po -> $(po_pid pullover)"
$B/po_side left --key "$(sudo -n cat $K)" > $L/key-death-4.log 2>&1
cat $L/key-death-4.log
grep -q "DCMD_PO_SIDE rc=1 " $L/key-death-4.log || { echo "FAIL 4: the copied key was accepted"; bad=$((bad + 1)); }
sudo -n python3 -c "import os; os.remove('$K')"
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "KEY_DEATH verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
