# The warning path keeps working while every CPU is busy at the highest priority an ordinary
# user may take (Codex review 3.3). Four po_busy threads (one per vCPU of this guest) spin
# at SCHED_FIFO 63 as qnxuser for 5 s while mic plays the recorded clip in a loop from
# memory (REPLAY), and the listener's own counters are read before and after (pullctl
# status: blocks judged). A clip, not the stereo: the stereo (priority 12) is meant to
# starve here, and with it gone mic would have nothing to send.
# Pass (exit 0) when the listener judged at least 60 blocks in those 5 s (about 78 are made);
# with the warning path at 59 to 61, below 63, it judged none until the spinners ended.
# Also prints pidin for the warning path.
. /tmp/po/tests/lib.sh

P=$B/pullctl
judged() { $P status | sed -n 's/.* blocks=\([0-9]*\) late=.*/\1/p'; }
sudo -n $P source wav /tmp/po/clips/under-music.wav --loop > /dev/null
sleep 2
for n in mic listener pullover; do sudo -n pidin -p $n -F "%a %b %N %U %p" | grep -v pid; done
a=$(judged)
for i in 1 2 3 4; do $B/po_busy 63 5 > $L/busy$i.log 2>&1 & done
wait
b=$(judged)
head -1 $L/busy1.log
n=$((b - a))
echo "blocks judged while four threads spun at 63 for 5 s: $n"
sudo -n $P source none --mix > /dev/null
[ $n -ge 60 ] && v=0 || v=1
echo "PRIO_BUSY verdict rc=$v"
exit $v
