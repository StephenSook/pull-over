# One PREREG counted run (docs/PREREG.md): prereg_run.sh <condition> <run number>
# Conditions: normal, FLAT, flag-only, REFGATE=0, stereo-kill. Starts the stack from
# /tmp/po/bin with the condition's settings, runs po_floodgen (4 threads, 6 ms busy and 4 ms
# idle each, at floodgen's priority) for the whole run, then the acoustic cases in a fixed
# order. Prints one RESULT line of counts. All audio is recorded (REPLAY or MIXED).
# The siren clip used is /tmp/po/prereg/siren-lead.wav: 32 blocks (2.048 s) of silence, then
# the recorded siren clip, whose siren starts at its first sample. The labelled onset is
# block 32 of the replay, so the 8 blocks the listener needs after a source change before
# input counts as available fall in the silence, not in the lead time.
#   case 1, siren alone: the siren clip, no music in the microphone.
#   case 2, song with a siren inside: the stereo plays the first 40 s of our song
#           city-lights-siren_take1 (its siren effect is in that part) for 42 s; every
#           warning raised is a false alarm.
#   case 3, song plus a real siren: the siren clip mixed with the stereo's song (--mix).
#   case 4, reference cut: the same, with tunes killed 1 s into the clip; ref must show
#           LOST and the siren must still raise the warning.
# The stereo-kill condition kills tunes after case 2 and does not restart it, so cases 3
# and 4 run without the stereo (case 4 then has nothing to cut and is reported n/a). There
# is no separate media disk, so only tunes is killed (evidence/prereg/README.md).
# In case 1 the stereo keeps playing, but nothing mixes it into the microphone.
# Hit: SIREN within 8 blocks of the labelled onset (PREREG K = 8). Lead: blocks from the onset
# to the first SIREN block shown. A warning more than 8 blocks before the onset is a false alarm (c*_early).
. /tmp/po/tests/lib.sh

cond=$1
run=$2
ENV=""
LENV=""
case $cond in
    normal) ;;
    FLAT) ENV="PULLOVER_FLAT=1" ;;
    flag-only) ENV="PULLOVER_NOFIXED=1" ;;  # listener and pullover drop the fixed-priority flag
    REFGATE=0) LENV="REFGATE=0" ;;
    stereo-kill) ;;
    *) echo "unknown condition $cond"; exit 2 ;;
esac
P=$B/pullctl
C=/tmp/po/clips

po_stop
sudo -n $B/po_shm_init > $L/shm_init.log 2>&1
nohup sudo -n python3 -c "$DETACH" env $ENV $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover
nohup sudo -n python3 -c "$DETACH" env $ENV $LENV $B/listener > $L/listener.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" env $ENV $B/mic > $L/mic.log 2>&1 &
wait_dev /dev/mic
nohup sudo -n python3 -c "$DETACH" env $ENV $B/classifier > $L/classifier.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" env $ENV $B/tunes /tmp/po/prereg/song40.wav > $L/tunes.log 2>&1 &
sleep 3
env $ENV $B/po_floodgen 4 6 4 100 > $L/floodgen.log 2>&1 &
fp=$!
counts() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
set -- $(counts)
b0=$1 l0=$2 d0=$3

# The first SIREN event's block, minus the clip's first block; -1 when none.
lead() {
    f=$(sed -n 's/.*first_seq=\([0-9]*\).*/\1/p' $1 | head -1)
    s=$(sed -n 's/^event seq=\([0-9]*\) state=SIREN.*/\1/p' $1 | head -1)
    if [ -n "$f" ] && [ -n "$s" ]; then echo $((s - f - ONSET)); else echo none; fi
}
ONSET=32
hit() { [ "$1" != none ] && [ $1 -ge 0 ] && [ $1 -le 8 ] && echo 1 || echo 0; }
early() { [ "$1" != none ] && [ $1 -lt -8 ] && echo 1 || echo 0; }  # PREREG: a false alarm, more than K blocks before the onset
S=/tmp/po/prereg/siren-lead.wav

sudo -n $P source none > /dev/null
sleep 1
sudo -n $P replay $S > $L/pr-c1.log 2>&1
c1=$(lead $L/pr-c1.log)
echo "== case 1"; cat $L/pr-c1.log

sudo -n $P source none --mix > /dev/null
$P watch 42 > $L/pr-c2.log 2>&1
c2fa=$(sed -n 's/.*siren_raises=\([0-9]*\).*/\1/p' $L/pr-c2.log)
echo "== case 2"; grep -v "^watch-held" $L/pr-c2.log | grep -v "^watch state=" ; grep "^watch state=SIREN" $L/pr-c2.log | head -3

if [ "$cond" = stereo-kill ]; then sudo -n slay -f -Q -s 9 tunes > /dev/null 2>&1; sleep 1; fi

sudo -n $P replay $S --mix > $L/pr-c3.log 2>&1
c3=$(lead $L/pr-c3.log)
echo "== case 3"; cat $L/pr-c3.log

if [ "$cond" = stereo-kill ]; then
    c4=n/a
    c4lost=n/a
else
    sudo -n $P replay $S --mix > $L/pr-c4.log 2>&1 &
    rp=$!
    sleep 1
    sudo -n slay -f -Q -s 9 tunes > /dev/null 2>&1
    wait $rp
    c4=$(lead $L/pr-c4.log)
    grep -q "ref=LOST" $L/pr-c4.log && c4lost=1 || c4lost=0
    echo "== case 4"; cat $L/pr-c4.log
fi

set -- $(counts)
echo "== floodgen"; cat $L/floodgen.log
kill $fp 2> /dev/null
wait $fp 2> /dev/null
c4h=n/a; c4e=n/a
[ "$c4" = n/a ] || { c4h=$(hit $c4); c4e=$(early $c4); }
echo "RESULT cond=$cond run=$run c1_hit=$(hit $c1) c1_early=$(early $c1) c1_lead=$c1 c2_false_alarms=${c2fa:-?} c3_hit=$(hit $c3) c3_early=$(early $c3) c3_lead=$c3 c4_hit=$c4h c4_early=$c4e c4_lead=$c4 c4_ref_lost=$c4lost blocks=$(($1 - b0)) late=$(($2 - l0)) dropped=$(($3 - d0))"
po_stop
