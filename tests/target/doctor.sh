# C6: pullctl doctor. Uses the pullctl in the boot image when there is one (/proc/boot),
# else the pushed one. On the stock image with nothing running every stack check fails
# (red); on our own image right after a cold boot every check passes (green).
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
echo "== pullctl: $P"
echo "== our files in the boot image"
ls /proc/boot | grep -E '^(po_shm_init|pullover|listener|mic|classifier|tunes|bridge|pogate|pullctl|pullover\.xml)$'
echo "== SLM instances"
sudo -n pidin -p slm arguments
echo "== the stack (pid, priority, name, uid)"
for n in pullover listener mic bridge classifier tunes pogate; do
    sudo -n pidin -p $n -F "%a %b %N %U %p"
done
echo "== the warning path runs above 63 (docs/PRIORITIES.md)"
pbad=0
for want in "mic 70" "listener 69"; do
    set -- $want
    got=$(sudo -n pidin -p $1 -F "%b %p" 2> /dev/null | awk '$1 == 1 {print $2}')
    if [ "$got" = "${2}f" ]; then echo "PASS $1 main thread at ${2}f"; else echo "FAIL $1 main thread at ${got:-none}, want ${2}f"; pbad=1; fi
done
echo "== the gate's abilities (sample: fork, spawn, setuid, priority, network/jailroot)"
g=$(sudo -n pidin -p pogate -F "%a" 2>/dev/null | grep -v pid | head -1 | tr -d ' ')
[ -n "$g" ] && pidin -p $g abilities | grep -E '^ *(fork|spawn|setuid|priority|network/jailroot) '
echo "== doctor"
$P doctor
rc=$?
[ $pbad -eq 0 ] || rc=1
echo "DOCTOR verdict rc=$rc"
exit $rc
