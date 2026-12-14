# One counted run under the PREREG amendment of 2026-12-11 (docs/PREREG-AMENDMENT-2026-12-11.md):
#   prereg2_run.sh <condition> <run number> ["<case> ..."]
# Every case runs unless the third argument names some of them (c1 c2 c3 r1 r2 ca; cb runs with
# ca). The counted runs never pass it: tests/target/stereo_kill.py does, for c2 and r2.
# Conditions (paired: the same clips, in the same order, in every condition):
#   normal             AI check on, stereo gate on
#   AI-off             PO_AI=0 to the listener: the classifier runs, its hints are ignored
#   REFGATE=0          the stereo gate off
#   AI-off+REFGATE=0   both off
# This script only runs the cases and prints raw records; tests/target/prereg2.py scores them
# on the Mac (one scorer for every run). All audio is recorded and labelled REPLAY, or MIXED
# when the stereo's output is added in software (mic --mix). Clips are in /tmp/po/prereg2/
# (pinned in tests/target/prereg2_clips.sha256). The stereo is restarted before every case,
# so each case starts at the start of the song.
#   c1  siren alone: siren-lead.wav (32 blocks of silence, then the police siren).
#   c2  the song's own siren: song40.wav mixed in (source none --mix), watched for 42 s.
#   c3  song plus a real siren: siren-lead.wav with the stereo's song mixed in (--mix).
#   r1  reference lost, song still in the clip: baked.wav, no --mix; the stereo is killed
#       16 blocks into the clip, before the onset (tests/target/prereg2_cut.py).
#   r2  reference lost while SIREN is up: siren-long.wav with --mix; the stereo is killed at
#       the first SIREN with source MIXED inside the clip (prereg2_cut.py).
#   ca  car alarm A, cb car alarm B: no --mix.
# Every state change of this run's listener (its slog2 lines, block seq and states only, times
# stripped) is printed at the end; prereg2.py scores raises and hits from those.
. /tmp/po/tests/lib.sh

cond=$1
run=$2
cases=" ${3:-c1 c2 c3 r1 r2 ca} "
LENV=""
case $cond in
    normal) ;;
    AI-off) LENV="PO_AI=0" ;;
    REFGATE=0) LENV="REFGATE=0" ;;
    AI-off+REFGATE=0) LENV="PO_AI=0 REFGATE=0" ;;
    *) echo "unknown condition $cond"; exit 2 ;;
esac
P=$B/pullctl
D=/tmp/po/prereg2
T=/tmp/po/tests

want() { case $cases in *" $1 "*) return 0 ;; esac; return 1; }
seqnow() { $P status | sed -n 's/.* mic_seq=\([0-9]*\) .*/\1/p'; }
counters() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
start_tunes() {
    sudo -n slay -f -Q tunes > /dev/null 2>&1
    sleep 1
    nohup sudo -n python3 -c "$DETACH" $B/tunes $D/song40.wav > $L/tunes.log 2>&1 &
    i=0  # up to 12 s for the stereo's start line (a loaded Mac can take longer than 3 s)
    while [ $i -lt 12 ] && ! grep -q 'songs=1 ' $L/tunes.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
    sleep 1
    echo "TUNES case=$1 songs1=$(grep -c 'songs=1 ' $L/tunes.log) pid=$(po_pid tunes)"
}
replay_case() {  # replay_case <name> <clip> [--mix]
    n=$1; shift
    echo "== case $n base=$(seqnow) ai=$($P status | sed -n 's/.* ai=\([A-Z]*\) .*/\1/p')"
    sudo -n $P replay "$@" > $L/p2-$n.log 2>&1
    echo "replay_rc=$?" >> $L/p2-$n.log
    cat $L/p2-$n.log
}

echo "RUN cond=$cond run=$run"
po_stop
sudo -n $B/po_shm_init > $L/shm_init.log 2>&1
nohup sudo -n python3 -c "$DETACH" $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover
nohup sudo -n python3 -c "$DETACH" env $LENV $B/listener > $L/listener.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" $B/mic > $L/mic.log 2>&1 &
wait_dev /dev/mic
nohup sudo -n python3 -c "$DETACH" $B/classifier > $L/classifier.log 2>&1 &
sleep 2
echo "LISTENER $(grep -h 'listener pid=' $L/listener.log)"
$B/po_floodgen 4 6 4 400 > $L/floodgen.log 2>&1 &
fp=$!
sleep 1
echo "LOAD_START $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
echo "COUNTERS_START $(counters)"

if want c1; then
    start_tunes c1
    sudo -n $P source none > /dev/null
    sleep 1
    replay_case c1 $D/siren-lead.wav
fi

if want c2; then
    start_tunes c2
    sudo -n $P source none --mix > /dev/null
    echo "== case c2 source_rc=$? from=$(seqnow)"
    $P watch 42 > $L/p2-c2.log 2>&1
    echo "watch_rc=$?"
    grep "^watch done" $L/p2-c2.log
    echo "watch_lines_mixed=$(grep -c 'source=MIXED' $L/p2-c2.log)"
    echo "== case c2 to=$(seqnow)"
fi

if want c3; then
    start_tunes c3
    replay_case c3 $D/siren-lead.wav --mix
fi

if want r1; then
    start_tunes r1
    b=$(seqnow)
    echo "== case r1 base=$b"
    sudo -n $P replay $D/baked.wav > $L/p2-r1.log 2>&1 &
    rp=$!
    python3 $T/prereg2_cut.py $P blocks 16 $b 79 > $L/p2-r1-cut.log 2>&1
    wait $rp
    echo "replay_rc=$?" >> $L/p2-r1.log
    cat $L/p2-r1.log
    cat $L/p2-r1-cut.log
fi

if want r2; then
    start_tunes r2
    b=$(seqnow)
    echo "== case r2 base=$b"
    sudo -n $P replay $D/siren-long.wav --mix > $L/p2-r2.log 2>&1 &
    rp=$!
    python3 $T/prereg2_cut.py $P siren 0 $b 173 > $L/p2-r2-cut.log 2>&1
    wait $rp
    echo "replay_rc=$?" >> $L/p2-r2.log
    cat $L/p2-r2.log
    cat $L/p2-r2-cut.log
fi

if want ca; then
    start_tunes ca
    replay_case ca $D/car-alarm-a.wav
    replay_case cb $D/car-alarm-b.wav
fi

echo "LOAD_END $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
kill $fp 2> /dev/null
wait $fp 2> /dev/null
echo "COUNTERS_END $(counters)"
lp=$(sed -n 's/.*listener pid=\([0-9]*\).*/\1/p' $L/listener.log | head -1)
echo "== listener transitions pid=$lp"
sudo -n slog2info -b listener 2> /dev/null | grep "listener\.$lp " |
    sed -E 's/^.*listener\.[0-9]+ +[a-z]+ +[0-9]+ +//' | grep -E '(^seq=| -> |died)'
echo "== end"
po_stop
