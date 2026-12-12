# One pass of the trend's runs (docs/PREREG-AMENDMENT-2026-12-12-trend.md and -trend-2.md):
#   trend_run.sh <mode> <primer clip> <clip> [<clip> ...]
# Modes (the listener's trend switch; every mode: AI hints ignored (PO_AI=0), no stereo, no
# classifier, so the listener's input is the clip alone and two passes can be compared block
# by block):
#   on     PO_TREND=1 (every trend word published), and the bridge on port 8080 for frames
#   off    PO_TREND=0 (no trend)
#   leak   PO_TREND=1 with listener_trendleak, the planted mutant (Makefile.qnx): the safety
#          comparison must find a difference
# Clips are in /tmp/po/trend/. The primer is played first and never scored, so every counted
# clip starts with a listener that has already judged a block. After each clip: the replay's
# own output, the pull-over side, and this listener's log lines from the clip's first block on
# (times stripped); tests/target/trend.py checks and scores them.
. /tmp/po/tests/lib.sh

mode=$1
primer=$2
shift 2
P=$B/pullctl
D=/tmp/po/trend
LBIN=$B/listener
case $mode in
    on|leak) LENV="PO_AI=0 PO_TREND=1" ;;
    off) LENV="PO_AI=0 PO_TREND=0" ;;
    *) echo "FAIL unknown mode $mode"; exit 2 ;;
esac
if [ "$mode" = leak ]; then
    # Same process name as the real listener, so po_stop and slog2 find it.
    mkdir -p /tmp/po/leak || { echo "FAIL mkdir /tmp/po/leak"; exit 2; }
    cp $B/listener_trendleak /tmp/po/leak/listener || { echo "FAIL copy of the mutant"; exit 2; }
    chmod 755 /tmp/po/leak/listener || { echo "FAIL chmod of the mutant"; exit 2; }
    LBIN=/tmp/po/leak/listener
fi

echo "RUN mode=$mode clips=$#"
po_stop
# As po_start in lib.sh (each process in its boot-image type when the image has our policy),
# with this mode's listener binary and variables.
sudo -n $(po_t po-shm-init) $B/po_shm_init > $L/shm_init.log 2>&1 || { echo "FAIL po_shm_init"; exit 2; }
nohup sudo -n python3 -c "$DETACH" $(po_t po-pullover) $B/pullover > $L/pullover.log 2>&1 &
wait_dev /dev/pullover || { echo "FAIL /dev/pullover did not appear"; exit 2; }
nohup sudo -n python3 -c "$DETACH" $(po_t po-listener) env $LENV $LBIN > $L/listener.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" $(po_t po-mic) $B/mic > $L/mic.log 2>&1 &
wait_dev /dev/mic || { echo "FAIL /dev/mic did not appear"; exit 2; }
if [ "$mode" = on ]; then po_start_bridge; echo "BRIDGE $(grep -c 'bridge pid=' $L/bridge.log)"; fi
sleep 2
echo "LISTENER $(grep -h 'listener pid=' $L/listener.log)"
echo "LISTENER_SHA256 $(openssl dgst -sha256 $LBIN | sed 's/.*= //')"
lp=$(sed -n 's/.*listener pid=\([0-9]*\).*/\1/p' $L/listener.log | head -1)
[ -n "$lp" ] || { echo "FAIL the listener did not start"; exit 2; }

# play <clip>: the replay's own output, the published state as JSON (pullctl status; its exit
# code is the state, so only the JSON is kept), and this listener's log lines from the clip's
# first block on (times stripped).
play() {
    sudo -n $P source none > /dev/null
    sleep 1
    sudo -n $P replay $D/$1 > $L/trend-replay.log 2>&1
    echo "replay_rc=$?" >> $L/trend-replay.log
    cat $L/trend-replay.log
    echo "STATUS $($P status --json | head -1)"
    fs=$(sed -n 's/.* first_seq=\([0-9]*\) .*/\1/p' $L/trend-replay.log)
    echo "== listener lines pid=$lp from=${fs:-none}"
    sudo -n slog2info -b listener 2> /dev/null | grep "listener\.$lp " |
        sed -E 's/^.*listener\.[0-9]+ +[a-z]+ +[0-9]+ +//' | grep -E '^seq=' |
        awk -v f="${fs:-0}" '{ s = $1; sub(/^seq=/, "", s); if (s + 0 >= f + 0) print }'
}

echo "== prime $primer"
play $primer
echo "== end prime $primer"
for c in "$@"; do
    echo "== clip $c"
    play $c
    echo "== end clip $c"
done
echo "LISTENER_END $(sudo -n kill -0 $lp 2> /dev/null && echo 1 || echo 0)"
if [ "$mode" = on ]; then
    bp=$(sed -n 's/.*bridge pid=\([0-9]*\).*/\1/p' $L/bridge.log | head -1)
    echo "BRIDGE_END $([ -n "$bp" ] && sudo -n kill -0 $bp 2> /dev/null && echo 1 || echo 0)"
fi
echo "== end"
# The on pass leaves the stack running, so the frame reader on the Mac can stop while the
# bridge is still up; the next pass starts with po_stop.
[ "$mode" = on ] || po_stop
