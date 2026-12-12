# One counted pass of lane PO-ML3 (docs/PREREG.md, amendment of 2026-12-12, lane PO-ML3):
#   prereg_ml3_run.sh <condition> <run number> <clip folder> <mode>
# Conditions as in prereg2_run.sh (normal, AI-off, REFGATE=0, AI-off+REFGATE=0). Modes:
#   alarms  the clip folder holds alarm-<id>.wav (32 blocks of silence, then one new non-siren
#           alarm) and song60.wav (the stereo's song), named in its clips.sha256. For each
#           alarm, in the order of that file, as tests/target/prereg_ml2_run.sh does:
#             a<id>  the stereo plays (its reference is in the ring) but the clip has no song
#             b<id>  the same clip with the stereo's song mixed in (--mix, source MIXED)
#   alone   the clip folder holds siren-<sid>-<level>dBFS.wav (32 blocks of silence, then a new
#           siren) and song-m01-40s.wav. For each siren, in the order of clips.sha256:
#             a_<sid>_<level>  the stereo plays song-m01-40s.wav, the clip has no song (REPLAY)
# The stereo is restarted before every case. This script only runs the cases and prints raw
# records; tests/target/prereg_ml3.py scores them. The listener's new log lines are printed
# after every case, with times stripped.
. /tmp/po/tests/lib.sh

cond=$1
run=$2
D=$3
mode=$4
LENV=""
case $cond in
    normal) ;;
    AI-off) LENV="PO_AI=0" ;;
    REFGATE=0) LENV="REFGATE=0" ;;
    AI-off+REFGATE=0) LENV="PO_AI=0 REFGATE=0" ;;
    *) echo "unknown condition $cond"; exit 2 ;;
esac
case $mode in
    alarms) [ -f "$D/song60.wav" ] || { echo "no clips in $D"; exit 2; } ;;
    alone) [ -f "$D/song-m01-40s.wav" ] || { echo "no clips in $D"; exit 2; } ;;
    *) echo "unknown mode $mode"; exit 2 ;;
esac
P=$B/pullctl

seqnow() { $P status | sed -n 's/.* mic_seq=\([0-9]*\) .*/\1/p'; }
counters() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
start_tunes() {  # start_tunes <case> <song.wav>
    sudo -n slay -f -Q tunes > /dev/null 2>&1
    sleep 1
    nohup sudo -n python3 -c "$DETACH" $B/tunes $2 > $L/tunes.log 2>&1 &
    i=0
    while [ $i -lt 12 ] && ! grep -q 'songs=1 ' $L/tunes.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
    sleep 1
    echo "TUNES case=$1 songs1=$(grep -c 'songs=1 ' $L/tunes.log) pid=$(po_pid tunes)"
}
replay_case() {  # replay_case <name> <clip> [--mix]
    n=$1; shift
    echo "== case $n base=$(seqnow) ai=$($P status | sed -n 's/.* ai=\([A-Z]*\) .*/\1/p')"
    sudo -n $P replay "$@" > $L/pm3-$n.log 2>&1
    echo "replay_rc=$?" >> $L/pm3-$n.log
    cat $L/pm3-$n.log
    # The stereo running at the case's end (with REFGATE=0 the listener does not name it).
    echo "TUNES_END case=$n pid=$(po_pid tunes)"
}

echo "RUN cond=$cond run=$run mode=$mode"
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
$B/po_floodgen 4 6 4 3600 > $L/floodgen.log 2>&1 &
fp=$!
sleep 1
echo "LOAD_START $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
echo "COUNTERS_START $(counters)"

if [ "$mode" = alarms ]; then
    for clip in $(sed -n 's/^[0-9a-f]*  \(alarm-[0-9]*\.wav\)$/\1/p' $D/clips.sha256); do
        id=${clip#alarm-}
        id=${id%.wav}
        start_tunes a$id $D/song60.wav
        sudo -n $P source none > /dev/null
        sleep 1
        replay_case a$id $D/$clip
        dump_tr
        start_tunes b$id $D/song60.wav
        replay_case b$id $D/$clip --mix
        dump_tr
    done
else
    for clip in $(sed -n 's/^[0-9a-f]*  \(siren-s[0-9]*-[0-9]*dBFS\.wav\)$/\1/p' $D/clips.sha256); do
        c=$(echo $clip | sed 's/^siren-//; s/dBFS\.wav$//; s/-/_/g')
        start_tunes a_$c $D/song-m01-40s.wav
        sudo -n $P source none > /dev/null
        sleep 1
        replay_case a_$c $D/$clip
        dump_tr
    done
fi

echo "LOAD_END $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
kill $fp 2> /dev/null
wait $fp 2> /dev/null
echo "COUNTERS_END $(counters)"
dump_tr
echo "== end"
po_stop
