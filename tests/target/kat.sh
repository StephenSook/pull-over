# The classifier's known-answer test in the guest: the same po_kat.cpp and
# src/classifier/sirennet.hpp as the Mac run (run.py host-kat), on kat.bin and the three
# clips the KAT records were cut from.
. /tmp/po/tests/lib.sh

$B/po_kat $C/kat.bin $C
rc=$?
echo "KAT guest verdict rc=$rc"
exit $rc
