# A replay longer than the counted clips, under the counted runs' load: pullctl replay must
# follow the whole clip and print its verdict. Red: on a 46 s clip under po_floodgen, pullctl
# opened a new connection to /dev/pullover for every 20 ms poll and stopped with
# "cannot read /dev/pullover (Resource busy)" before the clip ended. Green: it keeps one
# connection open and reaches the clip's last block.
# Needs /tmp/po/prereg2/car-alarm-b.wav (tests/target/prereg2.py pushes it).
. /tmp/po/tests/lib.sh

P=$B/pullctl
po_stop
sudo -n $B/po_shm_init > $L/shm_init.log 2>&1
po_start
nohup sudo -n python3 -c "$DETACH" $B/classifier > $L/classifier.log 2>&1 &
nohup sudo -n python3 -c "$DETACH" $B/tunes /tmp/po/prereg2/song40.wav > $L/tunes.log 2>&1 &
sleep 3
$B/po_floodgen 4 6 4 100 > $L/floodgen.log 2>&1 &
fp=$!
sudo -n $P source none > /dev/null
sleep 1
sudo -n $P replay /tmp/po/prereg2/car-alarm-b.wav > $L/replay_long.log 2>&1
rrc=$?
cat $L/replay_long.log
kill $fp 2> /dev/null
wait $fp 2> /dev/null
rc=0
if grep -q "cannot read /dev/pullover" $L/replay_long.log; then
    echo "FAIL pullctl replay lost /dev/pullover before the clip ended"
    rc=1
elif grep -q "^replay verdict" $L/replay_long.log; then
    echo "PASS pullctl replay followed the 46 s clip to its last block (replay rc=$rrc)"
else
    echo "FAIL no verdict line (replay rc=$rrc)"
    rc=1
fi
po_stop
exit $rc
