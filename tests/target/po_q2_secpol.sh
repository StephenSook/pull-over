# A security policy tells the stereo from the AI check, though both run as the same user
# (lane PO-Q2, item 3). Prototype, not for real-world use. All sound is a recorded siren and
# a recorded song.
#
#   po_q2_secpol.sh [push|nopush]
#
# Our policy (config/secpol/pullover.policy, in the boot image as /proc/boot/secpol.bin) gives
# the listener, mic, the AI check (classifier) and the stereo (tunes) types. The listener's
# channel takes the listener's type; mic's and the AI check's types may connect to it, the
# stereo's type may not.
#   push: pushes the policy (secpolpush; once per boot, so this needs a fresh boot), starts
#     the stack with the listener, mic, the AI check and the stereo in their types (on -T), and
#     runs po_secpol, which connects to the listener the way the AI check does, as user 1000
#     in the AI check's type and then in the stereo's type.
#   nopush (the red run): no policy; po_secpol runs as user 1000 with no type, the way any
#     process of the stereo's user can today, and reaches the listener, so the check that the
#     stereo's user is refused must fail.
# The kernel logs each security decision as an event in its trace (tracelogger -a, security
# class); the test prints the refused connection's event without its time stamp.
# Pass (exit 0) when: the policy was pushed; the warning path and the AI check run in their
# types and the listener judges blocks (LISTENING, ai=ON, po_secpol connect=ok as
# po_classifier_t); po_secpol as po_tunes_t, user 1000, is refused (connect=refused, an errno
# other than ENOENT); the kernel trace holds a channel_connect DENY event for that po_secpol
# process and the listener's type (type id 1, the second type the policy declares) and none
# for mic (mic's pulses reach the listener); and a recorded siren raises SIREN with the policy
# in force.
# After a push the policy stays until reboot, and SLM then refuses to start any component that
# has no type (config/ifs/slm-po.xml), so reboot the guest after this test.
. /tmp/po/tests/lib.sh

mode=${1:-push}
P=$B/pullctl
C=/tmp/po/clips
Q=/tmp/po/q2
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }
mkdir -p $Q
echo "== mode=$mode"
ls -la /proc/boot/secpol.bin
po_stop

if [ "$mode" = push ]; then
    sudo -n /proc/boot/secpolpush > $Q/secpolpush.out 2>&1
    rc=$?
    cat $Q/secpolpush.out
    [ $rc -eq 0 ] && pass "secpolpush put our policy in force" || fail "secpolpush rc=$rc (a policy can be pushed once per boot)"
fi

# The kernel's security events from here on (-a), with its other classes off.
K=$Q/secpol-$$.kev
nohup sudo -n /system/bin/tracelogger -a -F1 -F2 -F3 -F4 -F6 -F7 -s 40 -f $K > $Q/tl.out 2>&1 &
tp=$!
sleep 2

# The stack: po_shm_init and pullover untyped; the listener, mic, the AI check and the stereo
# in their types when the policy is in force.
T_L=""; T_M=""; T_C=""; T_T=""
if [ "$mode" = push ]; then
    T_L="on -T po_listener_t"; T_M="on -T po_mic_t"; T_C="on -T po_classifier_t"; T_T="on -T po_tunes_t"
fi
sudo -n $B/po_shm_init > $L/shm_init.log 2>&1
nohup sudo -n python3 -c "$DETACH" $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover || echo "FAIL /dev/pullover did not appear"
nohup sudo -n python3 -c "$DETACH" $T_L $B/listener > $L/listener.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" $T_M $B/mic > $L/mic.log 2>&1 &
# As root: under the policy a process that is not root and has no type cannot reach mic's
# channel, not even to look up /dev/mic (the first run waited 20 s on that, with 20 DENY events).
i=0
while [ $i -lt 20 ] && ! sudo -n ls /dev/mic > /dev/null 2>&1; do sleep 1; i=$((i + 1)); done
sudo -n ls /dev/mic > /dev/null 2>&1 && pass "/dev/mic is up" || fail "/dev/mic did not appear"
nohup sudo -n python3 -c "$DETACH" $T_C $B/classifier > $L/classifier.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" $T_T $B/tunes $Q/tone.wav > $L/tunes.log 2>&1 &
sleep 5
echo "== types (pidin -f a_n)"
sudo -n pidin -f a_n | grep -E "type|listener|classifier|tunes|pullover|/mic"
sudo -n $P source wav $C/song.wav --loop > /dev/null
sleep 4
s=$($P status)
echo "$s"
echo "$s" | grep -q "state=LISTENING" && pass "the listener judges blocks (LISTENING)" || fail "the listener is not LISTENING"
echo "$s" | grep -q "ai=ON" && pass "the AI check reaches the listener (ai=ON)" || fail "the AI check is not connected"
mpid=$(po_pid mic)

echo "== po_secpol as user 1000, the way the AI check connects to the listener"
if [ "$mode" = push ]; then
    sudo -n on -u 1000:1000 -T po_classifier_t $B/po_secpol > $Q/as-classifier.txt 2>&1
    cat $Q/as-classifier.txt
    grep -q "type=po_classifier_t connect=ok" $Q/as-classifier.txt && pass "the AI check's type may connect" || \
        fail "the AI check's type was not let through"
    sudo -n on -u 1000:1000 -T po_tunes_t $B/po_secpol > $Q/as-tunes.txt 2>&1
else
    sudo -n on -u 1000:1000 $B/po_secpol > $Q/as-tunes.txt 2>&1
fi
cat $Q/as-tunes.txt
if grep -q "type=po_tunes_t connect=refused" $Q/as-tunes.txt && ! grep -q "errno=2 " $Q/as-tunes.txt; then
    pass "the stereo's type is refused, though it is the AI check's user"
elif grep -q "uid=1000 .*connect=ok" $Q/as-tunes.txt; then
    fail "a process of the stereo's user reached the listener (connect=ok)"
else
    fail "po_secpol did not run as the stereo's user, or the listener was missing"
fi

echo "== a recorded siren"
sudo -n $P replay $C/siren.wav --expect SIREN > $L/replay.txt 2>&1
rrc=$?
grep -E "^(replay verdict|event)" $L/replay.txt | head -12
# An event line whose own state is SIREN with a siren pattern (not block_state=, not a final
# line), and pullctl's own verdict (rc 0: the clip's last block was judged and the warning is up).
grep -E "^event seq=[0-9]+ state=SIREN " $L/replay.txt | grep -v -q "pattern=none" && [ $rrc -eq 0 ] && \
    pass "the siren raised SIREN (a siren pattern, replay rc=0)" || fail "no SIREN from the siren clip (replay rc=$rrc)"

echo "== the kernel's security events (no time stamps)"
wait $tp
tlrc=$?
[ $tlrc -eq 0 ] && [ -s $K ] && pass "tracelogger captured this run's trace (its own file, rc=0)" || \
    fail "tracelogger rc=$tlrc, file $( [ -s $K ] && echo present || echo missing)"
sudo -n /tmp/po/bin/traceprinter -f $K > $Q/secpol.txt 2>&1
sudo -n chmod 644 $Q/secpol.txt
sed -E -n 's/^t:0x[0-9a-f]+ CPU:[0-9]+ +//p' $Q/secpol.txt | sed -E 's/ +/ /g' | grep "^SEC " > $Q/sec.txt
echo "security events: $(wc -l < $Q/sec.txt | tr -d ' '), DENY: $(grep -c DENY $Q/sec.txt)"
grep "DENY" $Q/sec.txt | sed -E 's/addr:0x[0-9a-f]+//' | sort | uniq -c | head -12
spid=$(sed -n 's/^secpol pid=\([0-9]*\) .*/\1/p' $Q/as-tunes.txt | head -1)
if [ "$mode" = push ]; then
    grep "DENY" $Q/sec.txt | grep "pid:${spid:-none} " | grep "CHANNEL_CONNECT" | grep -q "start:0x0*1 " && \
        pass "the kernel logged the refused connection (po_secpol pid $spid, the listener's type)" || \
        fail "no channel_connect DENY event for po_secpol (pid ${spid:-none}) in the kernel trace"
    grep "DENY" $Q/sec.txt | grep "CHANNEL_CONNECT" | grep -q "pid:$mpid " && fail "mic was refused a connection to the listener" || \
        pass "mic's pulses reach the listener (no channel_connect DENY for mic)"
fi
sudo -n $P source none > /dev/null
echo "PO_Q2_SECPOL mode=$mode failed_checks=$bad"
[ $bad -eq 0 ]
exit $?
