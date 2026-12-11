# C4: the stereo and the residual gate.
# tunes plays city-lights-siren_take1.wav (our own generated song with a siren sound in it).
# mic --mix adds what tunes played to the microphone with a fixed delay (a stand-in for the
# speaker-to-microphone path; labelled MIXED) and there is no other input.
#   part 1, gate on: the listener removes the stereo's own sound before the siren detector
#           looks. Pass: no SIREN in 40 s.
#   part 2, REFGATE=0: the listener judges the raw microphone. Pass: SIREN is raised, and
#           tunes logs the duck while the warning is up.
#   part 3 (reported, not part of the C4 pass rule): gate on, a real siren clip plus the song.
#   part 4, the stereo crashes: tunes is killed with -9 while the siren clip plays mixed
#           with the song. Pass: the reference shows LOST (detection falls back to the raw
#           microphone) and SIREN is still raised.
. /tmp/po/tests/lib.sh
SONG=/tmp/po/tunes/city-lights-siren_take1.wav

run_part() {  # run_part <name> <mic source args> [listener VAR=value ...]
    name=$1
    src=$2
    shift 2
    po_stop
    po_start "$@"
    po_start_tunes $SONG
    cat $L/tunes.log
    sudo -n $B/pullctl source $src --mix > /dev/null
    sleep 3
    $B/pullctl status
    $B/pullctl watch 40 > $L/c4_$name.txt
    cat $L/c4_$name.txt
    $B/pullctl status
    echo "-- tunes log"
    grep -i "duck\|behind" $L/tunes.log | head -10
    sudo -n $B/pullctl source none > /dev/null
}

raises() { grep "watch done" $L/c4_$1.txt | tr ' ' '\n' | grep "^siren_raises=" | cut -d= -f2; }

echo "== part 1: gate on, the song alone through the speaker path"
run_part gate none
r1=$(raises gate)
ok_ref=1
grep -q "ref=OK" $L/c4_gate.txt && ok_ref=0
p1=1
[ "$r1" = "0" ] && ! grep -q "state=SIREN" $L/c4_gate.txt && [ $ok_ref -eq 0 ] && p1=0
echo "part 1 siren_raises=$r1 ref_ok_seen=$((1 - ok_ref)) -> rc=$p1"

echo "== part 2: REFGATE=0, the same song"
run_part nogate none REFGATE=0
r2=$(raises nogate)
p2=1
[ -n "$r2" ] && [ "$r2" -ge 1 ] && grep -q "duck on" $L/tunes.log && p2=0
echo "part 2 siren_raises=$r2 duck_seen=$(grep -c 'duck on' $L/tunes.log) -> rc=$p2"

echo "== part 3 (reported): gate on, a real siren clip plus the song"
run_part both "wav $C/siren.wav --loop"
r3=$(raises both)
echo "part 3 siren_raises=$r3 (reported only)"

echo "== part 4: the stereo crashes (kill -9 tunes) while the siren clip plays"
po_stop
po_start
po_start_tunes $SONG
sudo -n $B/pullctl source wav $C/siren.wav --mix --loop > /dev/null
sleep 2
tp=$(po_pid tunes)
echo "killing tunes pid=$tp"
sudo -n kill -9 $tp
sleep 1
$B/pullctl watch 20 > $L/c4_crash.txt
cat $L/c4_crash.txt
$B/pullctl status
r4=$(raises crash)
alive=1
[ -z "$(po_pid tunes)" ] && alive=0
p4=1
[ $alive -eq 0 ] && grep -q "ref=LOST" $L/c4_crash.txt && grep -q "state=SIREN" $L/c4_crash.txt && p4=0
echo "part 4 tunes_gone=$((1 - alive)) ref_lost_seen=$(grep -c 'ref=LOST' $L/c4_crash.txt) siren_seen=$(grep -c 'state=SIREN' $L/c4_crash.txt) -> rc=$p4"

po_stop
rc=1
[ $p1 -eq 0 ] && [ $p2 -eq 0 ] && [ $p4 -eq 0 ] && rc=0
echo "C4 verdict gate_on_rc=$p1 refgate0_rc=$p2 stereo_crash_rc=$p4 rc=$rc (part 3 siren_raises=$r3, reported)"
exit $rc
