# A WAV request its client has given up is never installed, and mic stays free for the next
# request (Codex round 4). mic answers a WAV request on its next tick, after its loader
# thread has read the file; po_micwait gives the request up within 2 ms, first with a
# kernel timeout, then by closing its descriptor from another thread.
# First the same clip is asked for and not given up: it must play. Then, for each way to give
# up, the source is none before; want the request sent and given up (po_micwait exit 0, and one
# new line in mic's log that it gave up this clip), and 2 s later the source still none (no
# block from the clip), and a normal source request (none) then answered, not EBUSY.
# The old mic kept no record of the waiting client: it installed the abandoned clip.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
field() { echo "$2" | tr ' ' '\n' | grep "^$1=" | head -1 | cut -d= -f2; }
po_stop
po_start
gave_up() { grep -c "source path=$C/siren.wav given up ($1)" $L/mic.log; }
echo "== the clip itself plays"
sudo -n $P source none > /dev/null
sleep 1
a=$($B/po_ring newest | sed -n 's/^newest seq=\([0-9]*\).*/\1/p')
sudo -n $P source wav $C/siren.wav || { echo "FAIL the clip was refused"; bad=$((bad + 1)); }
sleep 2
b=$($B/po_ring newest | sed -n 's/^newest seq=\([0-9]*\).*/\1/p')
need "the clip's blocks" "$a" "$b" && [ $((b - a)) -ge 20 ] || { echo "FAIL the clip does not play"; bad=$((bad + 1)); }
for mode in timeout close; do
    echo "== $mode"
    sudo -n $P source none > /dev/null
    sleep 1
    a=$($B/po_ring newest | sed -n 's/^newest seq=\([0-9]*\).*/\1/p')
    why="the client unblocked"
    [ $mode = close ] && why="its descriptor was closed"
    g0=$(gave_up "$why")
    sudo -n $B/po_micwait $mode $C/siren.wav
    r=$?
    [ $r -eq 0 ] || { echo "FAIL $mode: the request was not given up (po_micwait rc=$r)"; bad=$((bad + 1)); }
    sleep 2
    b=$($B/po_ring newest | sed -n 's/^newest seq=\([0-9]*\).*/\1/p')
    g1=$(gave_up "$why")
    echo "requests mic gave up because $why: $((g1 - g0))"
    [ $((g1 - g0)) -eq 1 ] || { echo "FAIL $mode: mic did not take the request and give it up"; bad=$((bad + 1)); }
    s=$($P status)
    need "$mode: the ring's newest block" "$a" "$b" || { bad=$((bad + 1)); a=$b; }
    [ "$(field source "$s")" = "NONE" ] || { echo "FAIL $mode: the source is not none"; bad=$((bad + 1)); }
    echo "blocks written after the abandoned request: $((b - a)); source=$(field source "$s")"
    [ $((b - a)) -eq 0 ] || { echo "FAIL $mode: the abandoned clip was installed"; bad=$((bad + 1)); }
    sudo -n $P source none > $L/wav-cancel-next.log 2>&1
    r=$?
    head -1 $L/wav-cancel-next.log
    [ $r -eq 0 ] || { echo "FAIL $mode: the next request was refused"; bad=$((bad + 1)); }
done
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "WAV_CANCEL verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
