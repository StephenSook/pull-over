# One pass of the trend's runs (docs/PREREG-AMENDMENT-2026-12-12-trend.md):
#   trend_run.sh <mode> <clip> [<clip> ...]
# Modes (the listener's trend switch; every mode: AI hints ignored (PO_AI=0), no stereo, no
# classifier, so the listener's input is the clip alone and two passes can be compared block
# by block):
#   on     PO_TREND=1 (every trend word published), and the bridge on port 8080 for frames
#   off    PO_TREND=0 (no trend)
#   leak   PO_TREND=1 with listener_trendleak, the planted mutant (Makefile.qnx): the safety
#          comparison must find a difference
# Clips are in /tmp/po/trend/ (pinned in tests/target/trend_clips.sha256 or
# tests/target/prereg2_clips.sha256). After each clip, this listener's slog2 lines (block seq,
# state changes and trend changes only, times stripped) are printed; tests/target/trend.py
# keeps the lines of each clip's own blocks.
. /tmp/po/tests/lib.sh

mode=$1
shift
P=$B/pullctl
D=/tmp/po/trend
LBIN=$B/listener
case $mode in
    on|leak) LENV="PO_AI=0 PO_TREND=1" ;;
    off) LENV="PO_AI=0 PO_TREND=0" ;;
    *) echo "unknown mode $mode"; exit 2 ;;
esac
if [ "$mode" = leak ]; then
    # Same process name as the real listener, so po_stop and slog2 find it.
    mkdir -p /tmp/po/leak
    cp $B/listener_trendleak /tmp/po/leak/listener
    chmod 755 /tmp/po/leak/listener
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

for c in "$@"; do
    sudo -n $P source none > /dev/null
    sleep 1
    echo "== clip $c"
    sudo -n $P replay $D/$c > $L/trend-replay.log 2>&1
    echo "replay_rc=$?" >> $L/trend-replay.log
    cat $L/trend-replay.log
    echo "SIDE $($P status --json | sed -n 's/.*"side":"\([a-z]*\)".*/\1/p')"
    fs=$(sed -n 's/.* first_seq=\([0-9]*\) .*/\1/p' $L/trend-replay.log)
    echo "== listener lines pid=$lp from=${fs:-none}"
    sudo -n slog2info -b listener 2> /dev/null | grep "listener\.$lp " |
        sed -E 's/^.*listener\.[0-9]+ +[a-z]+ +[0-9]+ +//' | grep -E '^seq=' |
        awk -v f="${fs:-0}" '{ s = $1; sub(/^seq=/, "", s); if (s + 0 >= f + 0) print }'
    echo "== end clip $c"
done
echo "== end"
po_stop
