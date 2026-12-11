# drop_privileges() checks the effective uid and the ability change (Codex review 5.2). See
# tests/target/po_drop.cpp. Pass (exit 0) when po_drop passes.
. /tmp/po/tests/lib.sh
echo "== entered as root with real uid 1000"
sudo -n $B/po_drop
rc=$?
echo "== a setuid-root copy run by uid 1000 (saved uid 0)"
sudo -n sh -c "cp $B/po_drop $B/po_drop_suid && chown 0:0 $B/po_drop_suid && chmod 4755 $B/po_drop_suid"
$B/po_drop_suid --saved
rs=$?
sudo -n python3 -c "import os; os.remove('$B/po_drop_suid')"
echo "== an ordinary user (uid 1000 in every id) with supplementary groups"
id
$B/po_drop --unpriv
ru=$?
[ $rc -eq 0 ] && [ $rs -eq 0 ] && [ $ru -eq 0 ] || rc=1
echo "DROP verdict rc=$rc"
exit $rc
