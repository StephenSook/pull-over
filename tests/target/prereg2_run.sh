# One counted run under the PREREG amendment of 2026-12-11 (docs/PREREG-AMENDMENT-2026-12-11.md):
#   prereg2_run.sh <condition> <run number>
# Conditions (paired: the same clips, in the same order, in every condition):
#   normal             AI check on, stereo gate on
#   AI-off             PO_AI=0 to the listener: the classifier runs, its hints are ignored
#   REFGATE=0          the stereo gate off
#   AI-off+REFGATE=0   both off
# Starts the stack from /tmp/po/bin as tests/target/prereg_run.sh does, with po_floodgen at
# the same fixed load, then the cases in this fixed order. All audio is recorded and labelled
# REPLAY, or MIXED when the stereo's output is added in software (mic --mix). Prints one
# RESULT line of counts. Clips are in /tmp/po/prereg2/ (made by tests/target/prereg2.py; their
# SHA-256 are pinned in tests/target/prereg2_clips.sha256 and checked before every run).
#   c1  siren alone: siren-lead.wav (32 blocks of silence, then the police siren).
#   c2  the song's own siren: the stereo plays song40.wav (the first 40 s of our song
#       city-lights-siren_take1, siren effect included), mixed in, for 42 s. Every raise is a
#       false alarm.
#   c3  song plus a real siren: siren-lead.wav with the stereo's song mixed in (--mix).
#   r1  reference lost, the song keeps coming: baked.wav (siren-lead.wav plus the first
#       seconds of our song late-drive_take1, added in the clip itself), no --mix; the stereo
#       runs (its reference does not match the clip) and is killed 1 s in, before the onset.
#   r2  reference lost while SIREN is up: siren-long.wav (32 blocks of silence, then the
#       police siren 3 times, 9 s) with --mix; once a SIREN event shows, the stereo is killed.
#       Counted: was SIREN up before the kill (and at which block from the onset it was
#       killed), was ref LOST shown, how many times the warning dropped to LISTENING, NO_SOUND
#       or INCONCLUSIVE before the clip ended, and the state after the clip's last block.
#   ca  car alarm A: car-alarm-a.wav (a real car alarm, CC0), no --mix. Raises are false alarms.
#   cb  car alarm B: car-alarm-b.wav (a real car alarm in rain, CC0), no --mix. Same.
# Hit: SIREN within 8 blocks of the labelled onset (block 32 of the replay); early: a raise
# more than 8 blocks before it (a false alarm). The stereo is restarted after r1 and after r2.
. /tmp/po/tests/lib.sh

cond=$1
run=$2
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

start_tunes() {
    nohup sudo -n python3 -c "$DETACH" $B/tunes $D/song40.wav > $L/tunes.log 2>&1 &
    sleep 3
}

po_stop
sudo -n $B/po_shm_init > $L/shm_init.log 2>&1
nohup sudo -n python3 -c "$DETACH" $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover
nohup sudo -n python3 -c "$DETACH" env $LENV $B/listener > $L/listener.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" $B/mic > $L/mic.log 2>&1 &
wait_dev /dev/mic
nohup sudo -n python3 -c "$DETACH" $B/classifier > $L/classifier.log 2>&1 &
start_tunes
$B/po_floodgen 4 6 4 100 > $L/floodgen.log 2>&1 &
fp=$!
grep -h "listener pid=" $L/listener.log
counts() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
set -- $(counts)
b0=$1 l0=$2 d0=$3

ONSET=32
# A replay that did not reach its verdict line (for example "cannot read /dev/pullover") gives
# "err" for its case: not a hit, a miss or a false alarm.
lead() {
    grep -q "^replay verdict" $1 || { echo err; return; }
    f=$(sed -n 's/.*first_seq=\([0-9]*\).*/\1/p' $1 | head -1)
    s=$(sed -n 's/^event seq=\([0-9]*\) state=SIREN.*/\1/p' $1 | head -1)
    if [ -n "$f" ] && [ -n "$s" ]; then echo $((s - f - ONSET)); else echo none; fi
}
hit() { [ "$1" = err ] && { echo err; return; }; [ "$1" != none ] && [ $1 -ge 0 ] && [ $1 -le 8 ] && echo 1 || echo 0; }
early() { [ "$1" = err ] && { echo err; return; }; [ "$1" != none ] && [ $1 -lt -8 ] && echo 1 || echo 0; }
raises() { grep -q "^replay verdict" $1 || { echo err; return; }; grep -c "^event seq=[0-9]* state=SIREN" $1; }

sudo -n $P source none > /dev/null
sleep 1
sudo -n $P replay $D/siren-lead.wav > $L/p2-c1.log 2>&1
c1=$(lead $L/p2-c1.log)
echo "== c1"; cat $L/p2-c1.log

sudo -n $P source none --mix > /dev/null
$P watch 42 > $L/p2-c2.log 2>&1
c2fa=$(sed -n 's/.*siren_raises=\([0-9]*\).*/\1/p' $L/p2-c2.log)
echo "== c2"; grep -v "^watch-held" $L/p2-c2.log | grep -v "^watch state="; grep "^watch state=SIREN" $L/p2-c2.log | head -3

sudo -n $P replay $D/siren-lead.wav --mix > $L/p2-c3.log 2>&1
c3=$(lead $L/p2-c3.log)
echo "== c3"; cat $L/p2-c3.log

sudo -n $P replay $D/baked.wav > $L/p2-r1.log 2>&1 &
rp=$!
sleep 1
sudo -n slay -f -Q -s 9 tunes > /dev/null 2>&1
wait $rp
r1=$(lead $L/p2-r1.log)
grep -q "ref=LOST" $L/p2-r1.log && r1lost=1 || r1lost=0
[ "$r1" = err ] && r1lost=err
echo "== r1"; cat $L/p2-r1.log
start_tunes

# r2: the waiter polls pullctl status (not the replay's log: pullctl's output to a file is
# buffered until it exits) and kills the stereo at the first SIREN with source MIXED, which
# only this replay can give. It prints the microphone block seq it saw.
sudo -n $P replay $D/siren-long.wav --mix > $L/p2-r2.log 2>&1 &
rp=$!
python3 -c '
import re, subprocess, sys, time
end = time.monotonic() + 20
while time.monotonic() < end:
    s = subprocess.run([sys.argv[1], "status"], capture_output=True, text=True).stdout
    if re.search(r" state=SIREN ", s) and re.search(r" source=MIXED ", s):
        subprocess.run(["sudo", "-n", "slay", "-f", "-Q", "-s", "9", "tunes"])
        print("KILL after_seq=" + re.search(r" mic_seq=(\d+) ", s).group(1))
        sys.exit(0)
    time.sleep(0.05)
print("KILL none")
' $P > $L/p2-r2-kill.log 2>&1
wait $rp
echo "== r2"; cat $L/p2-r2-kill.log; cat $L/p2-r2.log
k=$(sed -n 's/^KILL after_seq=\([0-9]*\)/\1/p' $L/p2-r2-kill.log)
if ! grep -q "^replay verdict" $L/p2-r2.log; then
    r2up=err; r2drop=err; r2lost=err; r2final=err; r2kill=err
elif [ -n "$k" ]; then
    r2up=1
    f2=$(sed -n 's/.*first_seq=\([0-9]*\).*/\1/p' $L/p2-r2.log | head -1)
    r2kill=$((k - f2 - ONSET))
    r2drop=$(sed -n 's/^event seq=\([0-9]*\) state=\([A-Z_]*\).*/\1 \2/p' $L/p2-r2.log |
        awk -v k=$k '$1 > k && ($2 == "LISTENING" || $2 == "NO_SOUND" || $2 == "INCONCLUSIVE") {n++} END {print n + 0}')
    grep -q "ref=LOST" $L/p2-r2.log && r2lost=1 || r2lost=0
    r2final=$(sed -n 's/^replay final state=\([A-Z_]*\).*/\1/p' $L/p2-r2.log | head -1)
else
    r2up=0; r2drop=n/a; r2lost=n/a; r2final=n/a; r2kill=n/a
fi
start_tunes

sudo -n $P replay $D/car-alarm-a.wav > $L/p2-ca.log 2>&1
cafa=$(raises $L/p2-ca.log)
echo "== ca"; cat $L/p2-ca.log
sudo -n $P replay $D/car-alarm-b.wav > $L/p2-cb.log 2>&1
cbfa=$(raises $L/p2-cb.log)
echo "== cb"; cat $L/p2-cb.log

set -- $(counts)
echo "== floodgen"; cat $L/floodgen.log
kill $fp 2> /dev/null
wait $fp 2> /dev/null
echo "RESULT cond=$cond run=$run c1_hit=$(hit $c1) c1_early=$(early $c1) c1_lead=$c1 c2_false_alarms=${c2fa:-?} c3_hit=$(hit $c3) c3_early=$(early $c3) c3_lead=$c3 r1_hit=$(hit $r1) r1_early=$(early $r1) r1_lead=$r1 r1_ref_lost=$r1lost r2_up=$r2up r2_kill_at=$r2kill r2_ref_lost=$r2lost r2_dropped=$r2drop r2_final=$r2final ca_false_alarms=$cafa cb_false_alarms=$cbfa blocks=$(($1 - b0)) late=$(($2 - l0)) dropped=$(($3 - d0))"
po_stop
