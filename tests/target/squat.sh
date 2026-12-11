# Planted attack: an ordinary process says hello to the listener before the real
# classifier starts, then sends siren hints. Pass: the real classifier still binds
# (pullctl shows its pid, ai=ON) and every message from the squatter is refused, so none
# of its hints can reach the fusion rule. Then the real classifier is killed: the listener
# must clear its /po_dir entry (pid 0), so a process that later reuses that pid cannot bind
# (the guest cannot force pid reuse; tests/target/po_slot.cpp checks that case).
. /tmp/po/tests/lib.sh

po_stop
po_start
sudo -n $B/pullctl source wav $C/siren.wav --loop
sleep 2
rm -f $L/squat_go
echo "== squatter (uid 1000) says hello first"
nohup sudo -n $B/po_squat --uid 1000 --go $L/squat_go > $L/squat.log 2>&1 &
sp=$!
sleep 2
cat $L/squat.log
echo "== the real classifier starts"
nohup sudo -n python3 -c "$DETACH" $B/classifier > $L/classifier.log 2>&1 &
i=0
while [ $i -lt 15 ] && ! grep -q "connected to the listener\|refused hello" $L/classifier.log 2> /dev/null; do
    sleep 1
    i=$((i + 1))
done
cat $L/classifier.log
cpid=$(po_pid classifier)
s=$($B/pullctl status)
echo "$s"
bound=1
echo "$s" | grep -q "ai=ON" && echo "$s" | grep -q "classifier=$cpid " && grep -q "connected to the listener" $L/classifier.log && bound=0
echo "real classifier pid=$cpid bound -> rc=$bound"
echo "== squatter sends siren hints"
touch $L/squat_go
wait $sp
sq=$?
cat $L/squat.log
echo "== forged death pulses while the classifier runs"
sudo -n $B/po_squat --uid 1000 --fake-death $cpid
f1=$?
sudo -n $B/po_squat --uid 0 --fake-death $cpid
f0=$?
sleep 3
slot=$($B/po_squat --show-slot)
echo "$slot"
kept=1
[ $f1 -eq 3 ] && [ $f0 -eq 0 ] && echo "$slot" | grep -q "pid=$cpid " && kept=0
echo "uid 1000 pulse refused (rc=$f1, want 3); root pulse delivered (rc=$f0) but the live classifier keeps its entry -> rc=$kept"
echo "== kill -9 the real classifier pid=$cpid"
$B/po_squat --show-slot
sudo -n kill -9 $cpid
sleep 1
slot=$($B/po_squat --show-slot)
echo "$slot"
cleared=1
echo "$slot" | grep -q "pid=0 " && cleared=0
echo "slot cleared after death -> rc=$cleared"
echo "== listener log"
grep -i "classifier\|hello" $L/listener.log | tail -6
sudo -n $B/pullctl source none > /dev/null
po_stop
rc=1
[ $bound -eq 0 ] && [ $sq -eq 0 ] && [ $kept -eq 0 ] && [ $cleared -eq 0 ] && rc=0
echo "SQUAT verdict classifier_bound_rc=$bound squatter_rc=$sq forged_death_rc=$kept slot_cleared_rc=$cleared rc=$rc"
exit $rc
