# Our security policy in force from boot, on a cold boot of the image built with
# tools/build_ifs_po.py --secpol-boot. Prototype, not for real-world use. All sound is a recorded
# siren, a recorded song and our own songs.
#
# That image pushes config/secpol/pullover.policy in its boot script, before the system's SLM
# starts anything, and starts every SLM component in a type: the listener, mic, the AI check
# and the stereo in their own (config/secpol/slm-types.txt), the login sessions (console, ssh,
# qconn) in login_t, everything else, the system's own components included, in "default". Run
# it right after a cold boot, on the stack the boot image started; it pushes no policy itself.
# The red run is the same image built without --secpol-boot (the policy file is in it but
# nothing pushes it): every check that needs the policy fails there.
# Pass (exit 0) when:
#   - a policy is in force (secpol -Q reports its id; the test pushes nothing), and the
#     listener, mic, the AI check and the stereo that our SLM started from the boot image
#     (/proc/boot/...) run in their types, which SLM can only do when a policy is in force;
#   - the system's own services are up (each named process runs) and so is our whole stack;
#   - this test's own login shell, sshd and qconn run in login_t and the disk driver in "default";
#   - the warning path reaches LISTENING on a recorded song and raises SIREN on a recorded siren;
#   - po_secpol, as user 1000 in the AI check's type, reaches the listener, and in the stereo's
#     type is refused, with a channel_connect DENY event for it in the kernel trace;
#   - a login user that is not root cannot attach a path (po_attach: EPERM, a non-root effective
#     user), as with no policy, while the same probe attaches as root in "default" (the control);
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

echo "== is a policy in force? (secpol -Q; nothing is pushed here)"
ls -la /proc/boot/secpol-boot 2>&1
sudo -n /system/bin/secpol -Q > $Q/secboot-q.out 2>&1
qrc=$?
cat $Q/secboot-q.out
# With no policy secpol -Q prints "policy id:0" and exits 0, so the id itself must be non-zero.
[ $qrc -eq 0 ] && grep -q -E "^policy id:(0x)?0*[1-9a-fA-F][0-9a-fA-F]*( |\$)" $Q/secboot-q.out && \
    pass "a policy is in force (secpol -Q: a non-zero id)" || fail "no policy in force (secpol -Q rc=$qrc)"
sudo -n pidin -f a_n > $Q/secboot-types.txt
grep -E " po_[a-z]+_t " $Q/secboot-types.txt
for pair in po_listener_t:listener po_mic_t:mic po_classifier_t:classifier po_tunes_t:tunes; do
    typ=${pair%%:*}; name=${pair#*:}
    grep -q -E "^ *[0-9]+ +$typ +proc/boot/$name *\$" $Q/secboot-types.txt && \
        pass "the boot image's $name runs in $typ" || fail "the boot image's $name does not run in $typ"
done

echo "== the system's own services and our stack"
for n in procnto-smp-instr slogger2 pci-server devb-eide devc-ser8250 io-sock random pipe dumper devc-pty \
         mqueue fsevmgr slm pullover listener mic classifier tunes bridge pogate devb-ahci; do
    c=$(sudo -n pidin -p $n -F '%a' 2>/dev/null | grep -v pid | wc -l | tr -d ' ')
    [ "${c:-0}" -ge 1 ] && echo "running $n x$c" || fail "$n is not running"
done

echo "== which type: the login session and a system service"
grep -E "sshd|qconn|devb-eide|io-sock|pci-server" $Q/secboot-types.txt | head -8
grep -q -E "^ *$$ +login_t " $Q/secboot-types.txt && pass "this test's login shell runs in login_t" || \
    fail "this test's login shell is not in login_t"
for n in usr/bin/sshd system/bin/qconn; do
    grep -q -E "^ *[0-9]+ +login_t +$n *\$" $Q/secboot-types.txt && pass "$n runs in login_t" || fail "$n is not in login_t"
done
# pidin prints the type "default" as "-".
grep -q -E "^ *[0-9]+ +- +proc/boot/devb-eide" $Q/secboot-types.txt && pass "devb-eide runs in default" || \
    fail "devb-eide is not in default"

echo "== the warning path: a recorded song, then a recorded siren"
sudo -n $P source wav $C/song.wav --loop > /dev/null
src=$?
sleep 3
# As the login user (type login_t, not root): it reaches pullover ("default"). The song loop has
# raised a false SIREN now and then in other runs, so LISTENING is looked for over up to 15 s.
s=""
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    s=$($P status)
    echo "$s" | grep -q "^status state=LISTENING " && break
    sleep 1
done
echo "$s"
[ $src -eq 0 ] && echo "$s" | grep -q "^status state=LISTENING " && pass "LISTENING on the song (source rc=0)" || \
    fail "not LISTENING on the song (source rc=$src)"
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

echo "== a login user (not root, type login_t) cannot register a path"
# The same probe three ways: as the login user (refused for lack of permission, EPERM), as root
# in the services' type "default" (the control: the probe can attach), and, printed only, as
# root in login_t (no attach rule for that type).
$B/po_attach /dev/po_secboot_probe > $Q/secboot-attach.txt 2>&1
arc=$?
cat $Q/secboot-attach.txt
grep -q -E "^attach path=/dev/po_secboot_probe uid=[1-9][0-9]* euid=[1-9][0-9]* result=refused errno=1 " \
    $Q/secboot-attach.txt && [ $arc -eq 1 ] && \
    pass "an ordinary user cannot attach a path (EPERM, not root), as with no policy" || \
    fail "an ordinary user's attach was not refused with EPERM (rc=$arc)"
sudo -n on -T default $B/po_attach /dev/po_secboot_ctl > $Q/secboot-attach-ctl.txt 2>&1
crc=$?
cat $Q/secboot-attach-ctl.txt
grep -q "result=ok" $Q/secboot-attach-ctl.txt && [ $crc -eq 0 ] && \
    pass "control: the same probe attaches as root in the type default" || \
    fail "control: the probe could not attach as root in default (rc=$crc)"
sudo -n $B/po_attach /dev/po_secboot_root > $Q/secboot-attach-root.txt 2>&1
echo "root in login_t: $(cat $Q/secboot-attach-root.txt) (printed, not checked)"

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
