# Planted attack: a process that is not the listener tries to publish a fake "all clear".
# A siren clip loops so the real state is SIREN; po_forge sends LISTENING updates.
# Pass: every forged update is refused and no read ever serves the forged state.
. /tmp/po/tests/lib.sh
po_stop
po_start
sudo -n $B/pullctl source wav $C/siren.wav --loop
sleep 3
$B/pullctl status
echo "== forge as uid 1000 (an ordinary process on the box)"
sudo -n $B/po_forge --uid 1000
f1=$?
echo "== forge as uid 1001 (a process sharing the warning path's uid)"
sudo -n $B/po_forge --uid 1001
f2=$?
$B/pullctl status
echo "== pullover log"
tail -6 $L/pullover.log
sudo -n $B/pullctl source none > /dev/null
rc=1
[ $f1 -eq 0 ] && [ $f2 -eq 0 ] && rc=0
echo "FORGE verdict uid1000_rc=$f1 uid1001_rc=$f2 rc=$rc"
exit $rc
