# drop_privileges() checks the effective uid and the ability change (Codex review 5.2). See
# tests/target/po_drop.cpp. Pass (exit 0) when po_drop passes.
. /tmp/po/tests/lib.sh
sudo -n $B/po_drop
rc=$?
echo "DROP verdict rc=$rc"
exit $rc
