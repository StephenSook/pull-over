# The listener does not judge blocks that were already old when it reached them (Codex
# review 4.1, listener side). mic plays the recorded clip (3 s: a siren 6 dB under music,
# REPLAY) twice: once with the listener running (control), once with the listener stopped
# by SIGSTOP for the clip's first 2.5 s, then continued. Those 2.5 s of blocks are then more
# than 256 ms old, and fewer than the ring's 60 (a longer stop makes the listener skip to
# the newest blocks). The listener's own counters (pullctl status: blocks judged, late) show
# what it did with them; pullctl's sampled events cannot, because a backlog is judged in a
# burst. Uses the pushed pullctl, which prints the counters.
# Pass (exit 0) when, in the stopped run, at least 20 blocks were late and at most 20 were
# judged; the old listener judged the whole backlog (about 47 blocks).
. /tmp/po/tests/lib.sh

P=$B/pullctl
counts() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=\([0-9]*\) dropped=\([0-9]*\).*/\1 \2 \3/p'; }
lp=$(po_pid listener)
echo "listener pid=$lp"
sudo -n $P source none > /dev/null
sleep 1
echo "== control: the clip with the listener running"
set -- $(counts)
b0=$1 l0=$2
sudo -n $P replay /tmp/po/clips/under-music.wav > $L/ls-control.log 2>&1
set -- $(counts)
echo "control: judged $(($1 - b0)) late $(($2 - l0))"
sleep 2
echo "== the clip with the listener stopped for 2.5 s, then continued"
set -- $(counts)
b0=$1 l0=$2
sudo -n kill -STOP $lp
sudo -n $P replay /tmp/po/clips/under-music.wav > $L/ls-stopped.log 2>&1 &
rp=$!
sleep 2.5
sudo -n kill -CONT $lp
wait $rp
set -- $(counts)
judged=$(($1 - b0)) late=$(($2 - l0))
echo "stopped: judged $judged late $late"
grep -E "^event seq=[0-9]+ state=" $L/ls-stopped.log | sed "s/age_ms=[0-9]*//"
sudo -n $P source none --mix > /dev/null
[ $late -ge 20 ] && [ $judged -le 20 ] && v=0 || v=1
echo "LISTENER_STALE verdict rc=$v"
exit $v
