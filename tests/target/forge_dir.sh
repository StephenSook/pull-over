# Planted attack, part two: a /po_dir made by the wrong uid must not bind a writer.
# pullover runs alone (no listener). A uid-1000 process creates /po_dir naming the forger
# as the listener; the forger (uid 1001, so it may open /dev/pullover for writing) sends
# "all clear" updates. Then root's shared-memory init must refuse the planted directory.
# Pass: every update refused, nothing forged served, state INCONCLUSIVE (pullctl rc 2),
# and po_shm_init refuses with a nonzero rc.
. /tmp/po/tests/lib.sh
po_stop
nohup sudo -n $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover || echo "FAIL /dev/pullover did not appear"
sleep 1
sudo -n $B/po_forge --plant-dir
f=$?
$B/pullctl status
s=$?
echo "pullctl status rc=$s (2 means INCONCLUSIVE)"
echo "== root shared-memory init with the planted /po_dir present"
if [ -x $B/po_shm_init ]; then
    sudo -n $B/po_shm_init
    i=$?
else
    echo "po_shm_init is not built"
    i=0
fi
echo "po_shm_init rc=$i (nonzero means it refused)"
echo "== pullover log"
tail -5 $L/pullover.log
sudo -n $B/po_forge --unlink-dir
po_stop
rc=1
[ $f -eq 0 ] && [ $s -eq 2 ] && [ $i -ne 0 ] && rc=0
echo "FORGE_DIR verdict forge_rc=$f status_rc=$s init_rc=$i rc=$rc"
exit $rc
