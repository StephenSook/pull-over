# The warning path keeps working, and SLM still repairs it, after the system disk's driver is
# killed (lane PO-Q2, item 2). Prototype, not for real-world use. All sound is a recorded siren
# and a recorded song.
#
# Our boot image holds everything the alert stack loads: its programs, and the one library they
# need that the quickstart image keeps on the system disk (libc++, in /proc/boot/po-lib), and
# our SLM instance's library path names only the boot image (config/ifs/slm-po.xml). This test
# runs on the stack the boot image started. It copies a song and a siren clip into RAM
# (/dev/shmem), sets the microphone to the song, then, from a root shell that uses only the
# boot image (/proc/boot), kills the system disk's driver (devb-eide, the IDE disk that holds
# /system and /data) and kills the listener. Our SLM instance must start a new listener, which
# can load its libraries only from the boot image now, and the warning path must reach
# LISTENING and raise SIREN on the siren clip.
# The system's own SLM (/dev/slm-init) restarts devb-eide and mounts the disk again at once
# (first run: /system answered again within 3 s), so the test pauses it (SIGSTOP) before the
# kill, to keep the disk down, and lets it go on (SIGCONT) at the end. Our SLM instance
# (/dev/slm-po) is a different process and is not paused.
# On the image from before this lane (libc++ only on the system disk) the new listener cannot
# load, and the test fails (the red run).
# Pass (exit 0) when: /system no longer answers after the kill; SLM started a listener with a new
# pid; the state is LISTENING with the new listener; the siren raised SIREN.
# The guest has no system disk after this test: reboot it. Counts and states only; no times.
. /tmp/po/tests/lib.sh

# /dev/shmem has no folders, but takes names with a "/" in them; mic reads these clips (the run
# stops before any kill if it cannot).
S=/dev/shmem/po-q2
sudo -n sh -c "cat /tmp/po/clips/song.wav > $S/song.wav; cat /tmp/po/clips/siren.wav > $S/siren.wav; chmod 644 $S/song.wav $S/siren.wav"
ls -la $S
echo "== the stack's library path (pidin env of the listener)"
lp=$(po_pid listener)
sudo -n pidin -p $lp env | tr ' ' '\n' | grep "^LD_LIBRARY_PATH="
ls -la /proc/boot/po-lib/ 2> /dev/null || echo "no /proc/boot/po-lib on this image"
cat > $S/run.sh << 'EOF2'
# Runs as root in /proc/boot/ksh, using only builtins and programs in /proc/boot. The test's own
# tool (pullctl) searches the boot image first and the system disk last, so on an image without
# /proc/boot/po-lib (the red run) it still works until the disk is gone. The listener SLM starts
# has its own library path from our SLM instance (config/ifs/slm-po.xml), not this one.
export LD_LIBRARY_PATH=/proc/boot/po-lib:/proc/boot:/system/lib:/system/lib/dll
S=/dev/shmem/po-q2
P=/proc/boot/pullctl
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }
pidof() { set -- $(/proc/boot/pidin -p $1 -F "%a" 2> /dev/null); echo $2; }
if ! $P source wav $S/song.wav --loop; then
    echo "FAIL the song clip in RAM could not be set as the source; nothing was killed"
    echo "PO_Q2_NOROOT failed_checks=1"
    exit 1
fi
/proc/boot/sleep 4
echo "== before"
$P status
l0=$(pidof listener)
d=$(pidof devb-eide)
sys=""
/proc/boot/pidin -p slm arguments > $S/slm.txt
while read pid rest; do
    case "$rest" in *slm-init*) sys=$pid ;; esac
done < $S/slm.txt
echo "listener pid=$l0 devb-eide pid=$d system SLM pid=$sys"
echo "== pause the system's SLM (SIGSTOP), so it cannot start the disk driver again"
[ -n "$sys" ] && kill -STOP $sys
echo "== kill -9 devb-eide (the system disk driver)"
kill -9 $d
/proc/boot/sleep 3
if /proc/boot/ls /system/bin > /dev/null 2>&1; then fail "/system still answers"; else pass "/system no longer answers"; fi
echo "devb-eide pid now=$(pidof devb-eide)"
echo "== kill -9 the listener; SLM must start a new one from the boot image"
kill -9 $l0
l1=""
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    /proc/boot/sleep 2
    l1=$(pidof listener)
    [ -n "$l1" ] && [ "$l1" != "$l0" ] && break
done
echo "listener pid now=${l1:-none}"
if [ -n "$l1" ] && [ "$l1" != "$l0" ]; then pass "SLM started a new listener (pid $l0 -> $l1)"; else fail "no new listener"; fi
/proc/boot/sleep 6
st=$($P status 2>&1)
echo "$st"
case "$st" in
    *"state=LISTENING"*"listener=$l1 "*) pass "LISTENING with the new listener" ;;
    *) fail "not LISTENING with a new listener" ;;
esac
echo "== a recorded siren from RAM"
$P replay $S/siren.wav --expect SIREN > $S/replay.txt 2>&1
rrc=$?
/proc/boot/grep -E "^(replay verdict|event)" $S/replay.txt
if /proc/boot/grep -E "^event seq=[0-9]+ state=SIREN " $S/replay.txt | /proc/boot/grep -v -q "pattern=none" && [ $rrc -eq 0 ]; then
    pass "the siren raised SIREN (a siren pattern, replay rc=0)"
else
    fail "no SIREN from the siren clip (replay rc=$rrc)"
fi
if /proc/boot/ls /system/bin > /dev/null 2>&1; then fail "/system answered again during the test"; else pass "/system still does not answer"; fi
echo "== let the system's SLM go on (SIGCONT)"
[ -n "$sys" ] && kill -CONT $sys
/proc/boot/sleep 3
echo "PO_Q2_NOROOT failed_checks=$bad"
exit $bad
EOF2
sudo -n sh -c "cat $S/run.sh > $S/run-root.sh"
echo "== root shell from the boot image"
# exec: this script is read from the system disk, so nothing after this line may need it.
exec sudo -n /proc/boot/ksh $S/run-root.sh
