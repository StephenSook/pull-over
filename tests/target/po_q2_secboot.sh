# Our security policy in force from boot, on a cold boot of the image built with
# tools/build_ifs_po.py --secpol-boot. Prototype, not for real-world use. All sound is a recorded
# siren, a recorded song and our own songs.
#
# That image pushes config/secpol/pullover.policy in its boot script, before the system's SLM
# starts anything, and starts every SLM component in a type: the listener, mic, the AI check
# and the stereo in their own (config/secpol/slm-types.txt), everything else, the system's own
# components included, in "default". Run it right after a cold boot, on the stack the boot
# image started; it pushes no policy itself.
# The red run is the same image built without --secpol-boot (the policy file is in it but
# nothing pushes it): every check that needs the policy fails there.
# Pass (exit 0) when:
#   - a policy is already in force (secpolpush now refuses: one policy per boot), and our SLM
#     started the listener, mic, the AI check and the stereo in their types;
#   - the system's own services are up (each named process runs) and so is our whole stack;
#   - the warning path reaches LISTENING on a recorded song and raises SIREN on a recorded siren;
#   - po_secpol, as user 1000 in the AI check's type, reaches the listener, and in the stereo's
#     type is refused, with a channel_connect DENY event for it in the kernel trace;
#   - tools run through sudo (pidin, slog2info, pullctl doctor) work.
# pullctl doctor without sudo is run and its result printed, not checked: under the policy a
# process that is not root and has no type cannot reach a typed channel. Counts and states only.
. /tmp/po/tests/lib.sh

P=/proc/boot/pullctl
C=/tmp/po/clips
Q=/tmp/po/q2
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }
mkdir -p $Q

echo "== is a policy in force from boot?"
sudo -n /proc/boot/secpolpush > $Q/secboot-push.out 2>&1
prc=$?
cat $Q/secboot-push.out
[ $prc -ne 0 ] && grep -q "File exists" $Q/secboot-push.out && pass "a policy was already in force (secpolpush: File exists)" || \
    fail "no policy was in force at boot (secpolpush rc=$prc)"
sudo -n pidin -f a_n | grep -E " po_[a-z]+_t " > $Q/secboot-types.txt
cat $Q/secboot-types.txt
for t in po_listener_t po_mic_t po_classifier_t po_tunes_t; do
    grep -q " $t " $Q/secboot-types.txt && pass "a process runs in $t" || fail "no process in $t"
done

echo "== the system's own services and our stack"
for n in procnto-smp-instr slogger2 pci-server devb-eide devc-ser8250 io-sock random pipe dumper devc-pty \
         mqueue fsevmgr slm pullover listener mic classifier tunes bridge pogate devb-ahci; do
    c=$(sudo -n pidin -p $n -F '%a' 2>/dev/null | grep -v pid | wc -l | tr -d ' ')
    [ "${c:-0}" -ge 1 ] && echo "running $n x$c" || fail "$n is not running"
done

echo "== the warning path: a recorded song, then a recorded siren"
sudo -n $P source wav $C/song.wav --loop > /dev/null
sleep 4
s=$($P status)
echo "$s"
echo "$s" | grep -q "state=LISTENING" && pass "LISTENING on the song" || fail "not LISTENING"
echo "$s" | grep -q "ai=ON" && pass "the AI check reaches the listener (ai=ON)" || fail "the AI check is not connected"
sudo -n $P replay $C/siren.wav --expect SIREN > $L/replay.txt 2>&1
rrc=$?
grep -E "^(replay verdict|event)" $L/replay.txt | head -8
grep -E "^event seq=[0-9]+ state=SIREN " $L/replay.txt | grep -v -q "pattern=none" && [ $rrc -eq 0 ] && \
    pass "the siren raised SIREN (a siren pattern, replay rc=0)" || fail "no SIREN from the siren clip (replay rc=$rrc)"

echo "== the policy: the AI check's type and the stereo's type, both user 1000"
K=$Q/secboot-$$.kev
nohup sudo -n /system/bin/tracelogger -a -F1 -F2 -F3 -F4 -F6 -F7 -s 12 -f $K > /dev/null 2>&1 &
tp=$!
sleep 2
sudo -n on -u 1000:1000 -T po_classifier_t $B/po_secpol > $Q/secboot-c.txt 2>&1
cat $Q/secboot-c.txt
grep -q "type=po_classifier_t connect=ok" $Q/secboot-c.txt && pass "the AI check's type may connect" || fail "the AI check's type was not let through"
sudo -n on -u 1000:1000 -T po_tunes_t $B/po_secpol > $Q/secboot-t.txt 2>&1
cat $Q/secboot-t.txt
grep -q "type=po_tunes_t connect=refused" $Q/secboot-t.txt && ! grep -q "errno=2 " $Q/secboot-t.txt && \
    pass "the stereo's type is refused" || fail "the stereo's type was not refused"
wait $tp
tlrc=$?
sudo -n /tmp/po/bin/traceprinter -f $K > $Q/secboot.txt 2>&1
spid=$(sed -n 's/^secpol pid=\([0-9]*\) .*/\1/p' $Q/secboot-t.txt | head -1)
sed -E -n 's/^t:0x[0-9a-f]+ CPU:[0-9]+ +//p' $Q/secboot.txt | sed -E 's/ +/ /g' | grep "^SEC " > $Q/secboot-sec.txt
grep "DENY" $Q/secboot-sec.txt | grep "pid:${spid:-none} " | sed -E 's/addr:0x[0-9a-f]+//'
[ $tlrc -eq 0 ] && grep "DENY" $Q/secboot-sec.txt | grep "pid:${spid:-none} " | grep "CHANNEL_CONNECT" | grep -q "start:0x0*1 " && \
    pass "the kernel logged the refused connection (po_secpol pid $spid, the listener's type)" || \
    fail "no channel_connect DENY event for po_secpol (pid ${spid:-none}; tracelogger rc=$tlrc)"

echo "== tools through sudo"
sudo -n pidin -p slm arguments > /dev/null 2>&1 && pass "sudo pidin works" || fail "sudo pidin failed"
sudo -n slog2info -b listener > /dev/null 2>&1 && pass "sudo slog2info works" || fail "sudo slog2info failed"
sudo -n $P doctor > $Q/secboot-doctor-root.txt 2>&1
drc=$?
tail -3 $Q/secboot-doctor-root.txt
[ $drc -eq 0 ] && pass "sudo pullctl doctor passes" || fail "sudo pullctl doctor rc=$drc"
echo "== pullctl doctor without sudo (printed, not checked)"
$P doctor > $Q/secboot-doctor-user.txt 2>&1
echo "pullctl doctor as $(id -un) rc=$?"
grep -E "^(PASS|FAIL|DOCTOR)" $Q/secboot-doctor-user.txt
sudo -n $P source none --mix > /dev/null
echo "PO_Q2_SECBOOT failed_checks=$bad"
[ $bad -eq 0 ]
exit $?
