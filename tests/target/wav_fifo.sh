# A WAV request for a FIFO does not block mic (Codex review 4.4, first half). With the stack
# running and the stereo mixed in, mic is asked to play a FIFO that has no writer. The old mic
# opened it with fopen(), which waits for a writer on mic's only timer and device thread, so
# mic stopped making blocks. Pass (exit 0) when the request is refused at once and mic keeps
# making blocks (mic_seq advances by at least 20 in 3 s).
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
F=/tmp/po/clips/fifo.wav
[ -p $F ] || mkfifo $F
sudo -n $P source none --mix > /dev/null
sleep 1
a=$($P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
sudo -n $P source wav $F > $L/fifo-src.log 2>&1 &
sp=$!
sleep 3
b=$($P status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
if kill -0 $sp 2> /dev/null; then answered=no; else answered=yes; fi
echo "request answered within 3 s: $answered"
sed 's/age_ms=[0-9]*//' $L/fifo-src.log | head -2
# Release a blocked open, if any, so the stack recovers.
python3 -c "
import os
fd = os.open('$F', os.O_WRONLY | os.O_NONBLOCK) if True else 0
os.close(fd)" 2> /dev/null
wait $sp 2> /dev/null
n=$((b - a))
echo "mic blocks while the FIFO request was pending: $n"
sudo -n $P source none --mix > /dev/null
[ "$answered" = yes ] && [ $n -ge 20 ] && grep -q " rc=[1-9]" $L/fifo-src.log && v=0 || v=1
echo "WAV_FIFO verdict rc=$v"
exit $v
