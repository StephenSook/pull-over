# One counted pass of the fresh held-out negatives (lane PO-ML2, docs/PREREG-AMENDMENT-2026-12-11-ml2.md):
#   prereg_ml2_run.sh <condition> <run number> <clip folder>
# Conditions as in prereg2_run.sh (normal, AI-off, REFGATE=0, AI-off+REFGATE=0). The clip
# folder holds alarm-<id>.wav (32 blocks of silence, then one held-out non-siren alarm) and
# song60.wav (the stereo's song), pinned in tests/target/prereg_ml2_clips.sha256. For each
# alarm, in the order of the pins:
#   a<id>  the stereo plays (its reference is in the ring) but the clip has no song: no --mix
#   b<id>  the same clip with the stereo's song mixed in (--mix, source MIXED)
# The stereo is restarted before every case. This script only runs the cases and prints raw
# records; tests/target/prereg_ml2.py scores them (a raise inside the replay is a false alarm).
# The listener's new log lines are printed after every case (as in prereg_ml_run.sh: its slog2
# buffer holds less than a whole pass), with times stripped.
. /tmp/po/tests/lib.sh

cond=$1
run=$2
D=$3
LENV=""
case $cond in
    normal) ;;
    AI-off) LENV="PO_AI=0" ;;
    REFGATE=0) LENV="REFGATE=0" ;;
    AI-off+REFGATE=0) LENV="PO_AI=0 REFGATE=0" ;;
    *) echo "unknown condition $cond"; exit 2 ;;
esac
[ -f "$D/song60.wav" ] || { echo "no clips in $D"; exit 2; }
P=$B/pullctl

seqnow() { $P status | sed -n 's/.* mic_seq=\([0-9]*\) .*/\1/p'; }
counters() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
start_tunes() {
    sudo -n slay -f -Q tunes > /dev/null 2>&1
    sleep 1
    nohup sudo -n python3 -c "$DETACH" $B/tunes $D/song60.wav > $L/tunes.log 2>&1 &
    i=0
    while [ $i -lt 12 ] && ! grep -q 'songs=1 ' $L/tunes.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
    sleep 1
    echo "TUNES case=$1 songs1=$(grep -c 'songs=1 ' $L/tunes.log) pid=$(po_pid tunes)"
}
replay_case() {  # replay_case <name> <clip> [--mix]
    n=$1; shift
    echo "== case $n base=$(seqnow) ai=$($P status | sed -n 's/.* ai=\([A-Z]*\) .*/\1/p')"
    sudo -n $P replay "$@" > $L/pm2-$n.log 2>&1
    echo "replay_rc=$?" >> $L/pm2-$n.log
    cat $L/pm2-$n.log
    # The stereo running at the case's end (with REFGATE=0 the listener does not name it).
    echo "TUNES_END case=$n pid=$(po_pid tunes)"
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
lp=$(sed -n 's/.*listener pid=\([0-9]*\).*/\1/p' $L/listener.log | head -1)
: > $L/tr-seen.txt
dump_tr() {
    if ! sudo -n slog2info -b listener > $L/tr-all.txt 2> /dev/null; then echo "TR_FAIL"; return; fi
    sed -E 's/(listener\.[0-9]+ +[a-z]+)\*/\1 /' $L/tr-all.txt | grep "listener\.$lp " > $L/tr-now.txt
    # The oldest line still in the buffer must be one already printed, or lines were lost.
    if [ -s $L/tr-seen.txt ] && [ -s $L/tr-now.txt ] && ! grep -qxF "$(head -1 $L/tr-now.txt)" $L/tr-seen.txt; then
        echo "TR_GAP"
    fi
    grep -vxFf $L/tr-seen.txt $L/tr-now.txt > $L/tr-new.txt
    cat $L/tr-new.txt >> $L/tr-seen.txt
    sed -E 's/^.*listener\.[0-9]+ +[a-z]+ +[0-9]+ +//' $L/tr-new.txt | grep -E '(^seq=| -> |died|reference offset)' | sed 's/^/TR /'
}
dump_tr
$B/po_floodgen 4 6 4 1800 > $L/floodgen.log 2>&1 &
fp=$!
sleep 1
echo "LOAD_START $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
echo "COUNTERS_START $(counters)"

for clip in $(sed -n 's/^[0-9a-f]*  \(alarm-[0-9]*\.wav\)$/\1/p' $D/clips.sha256); do
    id=${clip#alarm-}
    id=${id%.wav}
    start_tunes a$id
    sudo -n $P source none > /dev/null
    sleep 1
    replay_case a$id $D/$clip
    dump_tr
    start_tunes b$id
    replay_case b$id $D/$clip --mix
    dump_tr
done

echo "LOAD_END $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
kill $fp 2> /dev/null
wait $fp 2> /dev/null
echo "COUNTERS_END $(counters)"
dump_tr
echo "== end"
po_stop
