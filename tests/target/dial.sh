# Why the Rust gate cannot dial after its ability drop. The gate denies and locks every
# ability (gate/src/qnx_flags.c), and every later dial fails with EPERM (gate-red log).
# po_dial applies one ability set at a time, as qnxuser, then opens a TCP socket.
# Pass (exit 0) when the evidence is consistent: the control and every single static
# ability deny can dial; the gate's flag word, and a deny of io-sock's network/jailroot
# alone, cannot; and "deny all but network/jailroot" can.
. /tmp/po/tests/lib.sh

bad=0
want() {
    exp=$1
    shift
    $B/po_dial "$@"
    rc=$?
    if [ "$exp" = dials ] && [ $rc -ne 0 ]; then echo "UNEXPECTED: $* could not dial"; bad=$((bad + 1)); fi
    if [ "$exp" = eperm ] && [ $rc -ne 1 ]; then echo "UNEXPECTED: $* was not refused"; bad=$((bad + 1)); fi
}

want dials none
want eperm gate
for a in spawn fork prot_exec pgrp map_fixed rconstraint public_channel runstate_burst prot_write_and_exec \
    untrusted_exec sigev_thread channel_connect connection; do
    want dials deny:$a
done
want eperm deny:network/jailroot
want dials allow:network/jailroot
echo "== abilities nonroot holds by default (a plain qnxuser process)"
sleep 20 &
p=$!
pidin -p $p abilities | grep -E " .N..$"
kill $p
echo "DIAL verdict unexpected=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
