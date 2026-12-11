# SLM brings a crashed stereo back, and the warning path never notices (lane PO-Q2, item 5).
# Prototype, not for real-world use. All sound is recorded clips and our own songs.
#
# Runs on the stack the boot image started under our SLM instance (/dev/slm-po). Our SLM config
# repairs the stereo after a 60 s pause (config/slm/pullover.xml po-tunes). The test kills
# tunes with kill -9, replays a recorded siren while the stereo is down, and waits up to 120 s
# for SLM to start a new tunes. On an image whose config does not repair the stereo (the red
# run), no new tunes comes and the test fails.
# Pass (exit 0) when: tunes was killed; a recorded siren raised SIREN while no tunes ran; SLM
# started a tunes with a new pid that plays again (po_refmon sound blocks); and the listener,
# mic and pullover kept their pids and /dev/pullover's block count went up the whole time.
# Counts and states only; no times.
. /tmp/po/tests/lib.sh

P=/proc/boot/pullctl
[ -x $P ] || P=$B/pullctl
C=/tmp/po/clips
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }
field() { sed -n "s/.* $1=\([^ ]*\).*/\1/p" | head -1; }
ntunes() { sudo -n pidin -p tunes -F '%a' 2>/dev/null | grep -v pid | wc -l | tr -d ' '; }

[ -n "$(po_slm_pid)" ] && pass "our SLM instance runs (/dev/slm-po)" || fail "no SLM instance /dev/slm-po"
t0=$(po_pid tunes)
echo "tunes pid=$t0"
[ -n "$t0" ] || fail "no tunes running at the start"
sudo -n $P source wav $C/song.wav --loop > /dev/null
sleep 3
s0=$($P status)
echo "$s0"
b0=$(echo "$s0" | field blocks)
lp=$(echo "$s0" | field listener); mp=$(echo "$s0" | field mic); pp=$(echo "$s0" | field pullover)

echo "== kill -9 tunes"
[ -n "$t0" ] && sudo -n kill -9 $t0
sleep 2
[ "$(ntunes)" = 0 ] && pass "tunes is gone" || fail "a tunes process still runs"

echo "== a recorded siren while the stereo is down"
sudo -n $P replay $C/siren.wav --expect SIREN > $L/replay.txt 2>&1
rrc=$?
grep -E "^(replay verdict|event)" $L/replay.txt | head -12
# An event line whose own state is SIREN with a siren pattern (not block_state=, not a final
# line), and pullctl's own verdict (rc 0: the clip's last block was judged and the warning is up).
grep -E "^event seq=[0-9]+ state=SIREN " $L/replay.txt | grep -v -q "pattern=none" && [ $rrc -eq 0 ] && \
    pass "the siren raised SIREN (a siren pattern, replay rc=0)" || fail "no SIREN from the siren clip (replay rc=$rrc)"
[ "$(ntunes)" = 0 ] && pass "the stereo was still down after the siren" || \
    fail "a tunes was already back after the siren, so the siren did not prove the outage"
sudo -n $P source wav $C/song.wav --loop > /dev/null

echo "== wait for SLM to start the stereo again (up to 120 s)"
t1=""
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do
    t1=$(po_pid tunes)
    [ -n "$t1" ] && break
    sleep 5
done
echo "tunes pid now=${t1:-none}"
[ -n "$t1" ] && [ "$t1" != "$t0" ] && pass "SLM started a new tunes (pid $t0 -> $t1)" || \
    fail "no new tunes after 120 s"
if [ -n "$t1" ]; then
    sleep 3
    $B/po_refmon 32 > $L/refmon-repair.txt
    cat $L/refmon-repair.txt
    snd=$(grep '^refmon' $L/refmon-repair.txt | field sound)
    grep -q "^seg .*writer=$t1 " $L/refmon-repair.txt && [ "${snd:-0}" -ge 16 ] && \
        pass "the new tunes plays (sound blocks=$snd of 32, writer=$t1)" || fail "the new tunes does not play"
fi

s1=$($P status)
echo "$s1"
b1=$(echo "$s1" | field blocks)
[ "$(echo "$s1" | field listener)" = "$lp" ] && [ "$(echo "$s1" | field mic)" = "$mp" ] && \
    [ "$(echo "$s1" | field pullover)" = "$pp" ] && pass "the warning path kept its pids (listener=$lp mic=$mp pullover=$pp)" || \
    fail "a warning-path process changed"
[ $((b1 - b0)) -ge 100 ] && pass "/dev/pullover kept advancing: blocks $b0 -> $b1" || fail "blocks $b0 -> $b1"
sudo -n $P source none --mix > /dev/null
echo "PO_Q2_TUNES_REPAIR failed_checks=$bad"
[ $bad -eq 0 ]
exit $?
