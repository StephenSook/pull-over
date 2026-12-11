# Malformed devctl messages to /dev/pullover and /dev/mic (tests/target/po_devctl.cpp).
# Runs against whatever stack is up (the boot image's, or one started by po_start), as root
# so both devices open for writing. Pass (exit 0) when the probe passes and pullover and mic
# are the same processes afterwards, still answering.
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
before="$(po_pid pullover) $(po_pid mic)"
sudo -n $B/po_devctl
rc=$?
after="$(po_pid pullover) $(po_pid mic)"
echo "pids pullover, mic before: $before after: $after"
$P status | head -1 | sed "s/age_ms=[0-9]*/age_ms=<redacted>/"
$P status | grep -q "not answering" && ans=1 || ans=0
[ $rc -eq 0 ] && [ "$before" = "$after" ] && [ $ans -eq 0 ] && v=0 || v=1
echo "DEVCTL verdict rc=$v"
exit $v
