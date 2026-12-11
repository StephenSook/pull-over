# mic's source checks. The gate source reads raw PCM with no frame checks, so it must only
# ever read the local gate (127.0.0.1:7072): any other address would skip every check the
# gate makes, and --live would label it LIVE. Every address must parse (inet_pton), and the
# LIVE label must never come from anything but the gate source's own flag.
#
# po_micsrc sends the devctl straight to mic (pullctl's own checks are skipped), so this
# tests what mic accepts. pullctl is tested on top: it refuses before sending.
# Pass: each refusal below is refused and each accepted case is accepted.
. /tmp/po/tests/lib.sh

po_stop
po_start
bad=0
expect() {
    want=$1
    shift
    out=$("$@" 2>&1)
    rc=$?
    echo "$out"
    if [ "$want" = ok ] && [ $rc -ne 0 ]; then echo "FAIL expected accepted: $*"; bad=$((bad + 1)); fi
    if [ "$want" = refused ] && [ $rc -eq 0 ]; then echo "FAIL expected refused: $*"; bad=$((bad + 1)); fi
}

echo "== mic itself (raw devctl, no pullctl checks)"
expect refused sudo -n $B/po_micsrc gate 10.0.2.2:7072 1
expect refused sudo -n $B/po_micsrc gate 10.0.2.2:7072 0
expect refused sudo -n $B/po_micsrc gate 127.0.0.1:7073 0
expect refused sudo -n $B/po_micsrc gate 127.0.0.2:7072 0
expect refused sudo -n $B/po_micsrc gate localhost:7072 0
expect refused sudo -n $B/po_micsrc gate 127.0.0.1:7072x 0
expect refused sudo -n $B/po_micsrc tcp 999.1.1.1:7071 0
expect refused sudo -n $B/po_micsrc tcp nohost:7071 0
expect refused sudo -n $B/po_micsrc tcp 10.0.2.2:99999 0
expect refused sudo -n $B/po_micsrc tcp 10.0.2.2:7071 1
expect refused sudo -n $B/po_micsrc wav $C/siren.wav 1
expect ok sudo -n $B/po_micsrc gate 127.0.0.1:7072 0
expect ok sudo -n $B/po_micsrc gate 127.0.0.1:7072 1
expect ok sudo -n $B/po_micsrc tcp 10.0.2.2:7071 0
expect ok sudo -n $B/po_micsrc none - 0

echo "== pullctl"
expect refused sudo -n $B/pullctl source gate 10.0.2.2:7072 --live
expect refused sudo -n $B/pullctl source gate 127.0.0.1:7073
expect refused sudo -n $B/pullctl source tcp 10.0.2.2:7071 --live
expect ok sudo -n $B/pullctl source gate
expect ok sudo -n $B/pullctl source gate 127.0.0.1:7072 --live
expect ok sudo -n $B/pullctl source none

echo "== mic log"
grep -E "source|refused" $L/mic.log | tail -24
po_stop
echo "MICSRC verdict failed_checks=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
