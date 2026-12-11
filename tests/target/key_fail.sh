# A failed bridge-key step must never stop the warning stack (Codex round 3, HIGH).
# Plants a /po_bkey that the stack must refuse (made by uid 1000, mode 0644), then starts
# the stack under our SLM instance from config/slm/pullover.xml, as the boot image does.
# Pass (exit 0) when:
#   - po_shm_init reports the key refused but exits 0, so SLM starts the rest;
#   - pullover, listener and mic run, and a recorded siren raises SIREN;
#   - a side request from an ordinary process (uid 1000) is refused (no key: fail closed).
# The old po_shm_init exited 1 on the key, and SLM started nothing that depends on it.
# Afterwards the planted object is removed and a good one made, and the stack restarted.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
po_stop
sudo -n python3 -c "import os; p='/dev/shmem/po_bkey'; os.path.exists(p) and os.remove(p)"
python3 -c "import os; os.close(os.open('/dev/shmem/po_bkey', os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o644))"
echo "planted: $(ls -ln /dev/shmem/po_bkey | awk '{print $1, $3, $4}')"
sudo -n $B/po_shm_init > $L/key-fail-init.log 2>&1
irc=$?
cat $L/key-fail-init.log
echo "po_shm_init rc=$irc"
[ $irc -eq 0 ] || { echo "FAIL po_shm_init exited $irc"; bad=$((bad + 1)); }
po_start_supervised
for n in pullover listener mic; do
    p=$(po_pid $n)
    echo "$n pid=${p:-none}"
    [ -n "$p" ] || { echo "FAIL $n did not start"; bad=$((bad + 1)); }
done
if [ -e /dev/mic ]; then
    sudo -n $P replay $C/siren.wav --expect SIREN > $L/key-fail-replay.log 2>&1
    r=$?
    grep "verdict" $L/key-fail-replay.log
    [ $r -eq 0 ] || { echo "FAIL the siren did not raise SIREN"; bad=$((bad + 1)); }
    $B/po_side left > $L/key-fail-side.log 2>&1
    cat $L/key-fail-side.log
    grep -q "DCMD_PO_SIDE rc=1 " $L/key-fail-side.log || { echo "FAIL the side request was not refused"; bad=$((bad + 1)); }
fi
echo "== restore"
po_stop
sudo -n python3 -c "import os; os.remove('/dev/shmem/po_bkey')"
sudo -n $B/po_shm_init > /dev/null 2>&1
echo "po_shm_init after restore rc=$?"
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "KEY_FAIL verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
