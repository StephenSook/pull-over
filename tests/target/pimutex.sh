# The priority-inheritance mutex (po::qnx::PiMutex, used in mic and tunes) by effect:
# tests/target/po_pimutex.cpp. Run as root so a thread may run at 50.
. /tmp/po/tests/lib.sh
sudo -n $B/po_pimutex
rc=$?
echo "PIMUTEX verdict rc=$rc"
exit $rc
