# One counted pass of the MIXED-path set (PREREG amendment, detection-lane build):
#   prereg_ml_run.sh <condition>
# Conditions as in tests/target/prereg2_run.sh: normal, AI-off, REFGATE=0, AI-off+REFGATE=0.
# Clips in /tmp/po/prereg-ml/ (the detection lane's fresh held-out set, exported by
# ml/sim_eval.py export-guest and pinned by SHA-256): 13 siren segments, each after 32 blocks
# of silence, at -15 and -21 dBFS RMS, and three 40 s songs (m01, m16, n01) at -15 dBFS RMS.
# For each song m01 and n01, for each siren clip: the stereo restarts on the song, then the
# clip is replayed with the song mixed in (--mix). Then each song alone (m01, m16, n01) is
# mixed in and watched for 40 s. Raw records only; tests/target/prereg_ml.py scores them.
. /tmp/po/tests/lib.sh

cond=$1
LENV=""
case $cond in
    normal) ;;
    AI-off) LENV="PO_AI=0" ;;
    REFGATE=0) LENV="REFGATE=0" ;;
    AI-off+REFGATE=0) LENV="PO_AI=0 REFGATE=0" ;;
    *) echo "unknown condition $cond"; exit 2 ;;
esac
P=$B/pullctl
D=/tmp/po/prereg-ml

seqnow() { $P status | sed -n 's/.* mic_seq=\([0-9]*\) .*/\1/p'; }
counters() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
start_tunes() {  # start_tunes <case> <song.wav>
    sudo -n slay -f -Q tunes > /dev/null 2>&1
    sleep 1
    nohup sudo -n python3 -c "$DETACH" $B/tunes $2 > $L/tunes.log 2>&1 &
    sleep 3
    echo "TUNES case=$1 songs1=$(grep -c 'songs=1 ' $L/tunes.log) pid=$(po_pid tunes)"
}

echo "RUN cond=$cond run=1"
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
# The listener's slog2 buffer holds about 16 KB, less than a whole pass, so its new lines are
# printed after every case (as "TR <line>", times stripped): lines already printed are
# remembered with their times, which make each one unique.
: > $L/tr-seen.txt
dump_tr() {
    sudo -n slog2info -b listener 2> /dev/null | grep "listener\.$lp " > $L/tr-now.txt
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

for song in m01 n01; do
    for clip in $(ls $D/siren-*.wav | sort); do
        c=$(basename $clip .wav | sed 's/^siren-//; s/dBFS$//; s/-/_/g')
        name=${song}_$c
        start_tunes $name $D/song-$song-40s.wav
        echo "== case $name base=$(seqnow)"
        sudo -n $P replay $clip --mix > $L/pm.log 2>&1
        echo "replay_rc=$?" >> $L/pm.log
        cat $L/pm.log
        dump_tr
    done
done
for song in m01 m16 n01; do
    start_tunes watch_$song $D/song-$song-40s.wav
    sudo -n $P source none --mix > /dev/null
    echo "== case watch_$song source_rc=$? from=$(seqnow)"
    $P watch 40 > $L/pw.log 2>&1
    echo "watch_rc=$?"
    grep "^watch done" $L/pw.log
    echo "watch_lines_mixed=$(grep -c 'source=MIXED' $L/pw.log)"
    echo "== case watch_$song to=$(seqnow)"
    dump_tr
done

echo "LOAD_END $(kill -0 $fp 2> /dev/null && echo 1 || echo 0)"
kill $fp 2> /dev/null
wait $fp 2> /dev/null
echo "COUNTERS_END $(counters)"
dump_tr
echo "== end"
po_stop
