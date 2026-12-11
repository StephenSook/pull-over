# C6: pullctl doctor. Uses the pullctl in the boot image when there is one (/proc/boot),
# else the pushed one. On the stock image with nothing running every stack check fails
# (red); on our own image right after a cold boot every check passes (green).
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
echo "== pullctl: $P"
echo "== our files in the boot image"
ls /proc/boot | grep -E '^(po_shm_init|pullover|listener|mic|classifier|tunes|bridge|pullctl|pullover\.xml)$'
echo "== SLM instances"
sudo -n pidin -p slm arguments
echo "== the stack (pid, priority, name, uid)"
for n in pullover listener mic bridge classifier tunes; do
    sudo -n pidin -p $n -F "%a %b %N %U %p"
done
echo "== doctor"
$P doctor
rc=$?
echo "DOCTOR verdict rc=$rc"
exit $rc
