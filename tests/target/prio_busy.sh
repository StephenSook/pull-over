# The warning path keeps working while every CPU is busy at the highest priority an ordinary
# user may take (Codex review 3.3). Four po_busy threads (one per vCPU of this guest) spin
# at SCHED_FIFO 63 as qnxuser for 5 s while mic plays the recorded clip in a loop from
# memory (REPLAY), and the listener's own counters are read before and after (pullctl
# status: blocks judged). A clip, not the stereo: the stereo (priority 12) is meant to
# starve here, and with it gone mic would have nothing to send.
# Also during the load: a priority-35 reader (as the bridge would be) keeps asking pullover
# for the state from before the spinners start, and a root reader at 64 reads the state 10
# times; it counts answers that are a live judgment (not HELD, not STATE DOWN).
# Pass (exit 0) when all four spinners ran at 63 to their end, the listener judged at least 60
# blocks in those 5 s (about 78 are made) and at least 8 of the 10 reads during the load were live; with the warning path at 59 to
# 61, below 63, it judged none until the spinners ended.
# Also prints pidin for the warning path.
. /tmp/po/tests/lib.sh

P=$B/pullctl
judged() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=.*/\1/p'; }
sudo -n $P source wav /tmp/po/clips/under-music.wav --loop > /dev/null
sleep 2
for n in mic listener pullover; do sudo -n pidin -p $n -F "%a %b %N %U %p" | grep -v pid; done
( i=0; while [ $i -lt 400 ]; do on -p 35 $P status > /dev/null 2>&1; i=$((i + 1)); done ) &
hp=$!
sleep 1
a=$(judged)
# The reader runs whole at 64 (as root), or this shell (10) could not even start it under
# the load.
python3 -c "import os; os.path.exists('$L/live.txt') and os.remove('$L/live.txt')"
sudo -n on -p 64 sh -c "k=0; live=0; sleep 0.5; while [ \$k -lt 10 ]; do sleep 0.4; $P status 2> /dev/null | grep -q -E '^status state=(LISTENING|SIREN|CLEARING|INCONCLUSIVE|NO_SOUND) ' && live=\$((live + 1)); k=\$((k + 1)); done; echo \$live > $L/live.txt" &
rdp=$!
sp=""
for i in 1 2 3 4; do $B/po_busy 63 5 > $L/busy$i.log 2>&1 & sp="$sp $!"; done
idle=0
for p in $sp; do wait $p || idle=$((idle + 1)); done
wait $rdp
live=$(cat $L/live.txt 2> /dev/null || echo 0)
b=$(judged)
head -1 $L/busy1.log
echo "spinners that failed: $idle of 4"
need "blocks judged" "$a" "$b" || a=$b
n=$((b - a))
echo "blocks judged while four threads spun at 63 for 5 s: $n"
echo "state reads by a root reader at 64 during the load that were live: $live of 10"
kill $hp 2> /dev/null
sudo -n $P source none --mix > /dev/null
[ $idle -eq 0 ] && [ $n -ge 60 ] && [ $live -ge 8 ] && v=0 || v=1
echo "PRIO_BUSY verdict rc=$v"
exit $v
