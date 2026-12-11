# C3: the warning path under faults. Three parts, each on a freshly started stack playing
# a song-only clip on loop (input labelled REPLAY).
#  1. SIGSTOP pullover for 4 s: pullctl must show HELD with a growing age (at least two
#     HELD lines, ages strictly increasing), then recover after SIGCONT.
#  2. kill -9 the listener: the state must show RESTARTING, then LISTENING with a new
#     listener pid.
#  3. NO AUDIO (microphone source none): the state must be NO_SOUND and pullctl status
#     must exit 3.
. /tmp/po/tests/lib.sh

start_part() {
    po_stop
    po_start_supervised
    sudo -n $B/pullctl source wav $C/song.wav --loop
    sleep 3
    $B/pullctl status
}

echo "== part 1: SIGSTOP pullover"
start_part
pp=$(po_pid pullover)
echo "pullover pid=$pp: SIGSTOP"
sudo -n kill -STOP $pp
$B/pullctl watch 4 > $L/c3_watch1.txt 2>&1 &
w=$!
for i in 1 2 3 4 5; do
    sleep 1
    echo "while stopped, listener thread state: $(sudo -n pidin -p listener -F '%J' | grep -v STATE | head -1)"
done
sudo -n kill -CONT $pp
echo "pullover pid=$pp: SIGCONT"
wait $w
cat $L/c3_watch1.txt
grep "state=HELD" $L/c3_watch1.txt | sed 's/.*age_ms=\([0-9]*\).*/\1/' > $L/c3_ages.txt
n1=$(grep -c . $L/c3_ages.txt)
inc=$(awk 'NR > 1 && $1 <= p { bad = 1 } { p = $1 } END { print (NR > 1 && !bad) ? 1 : 0 }' $L/c3_ages.txt)
sleep 1
$B/pullctl status
after1=$?
p1=1
[ "$n1" -ge 2 ] && [ "$inc" -eq 1 ] && [ $after1 -eq 0 ] && p1=0
echo "part 1 HELD lines=$n1 ages_increasing=$inc status_after_cont_rc=$after1 -> rc=$p1"

echo "== part 2: kill -9 the listener"
start_part
old=$(po_pid listener)
echo "listener pid=$old: kill -9"
sudo -n kill -9 $old
$B/pullctl watch 6 > $L/c3_watch2.txt 2>&1
cat $L/c3_watch2.txt
rl=$(grep -n "state=RESTARTING" $L/c3_watch2.txt | head -1 | cut -d: -f1)
ll=$(grep -n "watch state=LISTENING" $L/c3_watch2.txt | grep -v "listener=$old " | grep -v "listener=0 " | tail -1 | cut -d: -f1)
new=$(po_pid listener)
p2=1
[ -n "$rl" ] && [ -n "$ll" ] && [ "$ll" -gt "$rl" ] && [ -n "$new" ] && [ "$new" != "$old" ] && p2=0
echo "part 2 restarting_line=${rl:-none} listening_new_pid_line=${ll:-none} old=$old new=${new:-none} -> rc=$p2"

echo "== part 3: NO AUDIO (microphone source none)"
start_part
sudo -n $B/pullctl source none
sleep 2
$B/pullctl status
s3=$?
p3=1
[ $s3 -eq 3 ] && p3=0
echo "part 3 pullctl status rc=$s3 (3 means NO SOUND) -> rc=$p3"

echo "== logs"
if [ -f $L/slm.log ] && [ -n "$(po_slm_pid)" ]; then tail -25 $L/slm.log; else tail -6 $L/pullover.log; tail -6 $L/listener.log; fi
sudo -n $B/pullctl source none > /dev/null 2>&1
po_stop
rc=1
[ $p1 -eq 0 ] && [ $p2 -eq 0 ] && [ $p3 -eq 0 ] && rc=0
echo "C3 verdict held_rc=$p1 restart_rc=$p2 nosound_rc=$p3 rc=$rc"
exit $rc
