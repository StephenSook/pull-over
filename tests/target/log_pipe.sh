# A full stderr pipe does not stop mic (Codex review 4.4, second half). mic is started with
# its stderr into a pipe that nobody reads, and asked 100 times to play a WAV that does not
# exist (mic refuses each and logs one line; pullctl itself cannot refuse it first). The
# old mic wrote every log line to stderr as well as slog2, so once the pipe was full it
# waited on the write inside its device handler. Pass (exit 0) when all 100 requests are
# answered within 40 s and mic still makes blocks (mic_seq advances by at least 20 in 3 s).
# Leaves the stack started from /tmp/po/bin (po_start); cold boot to go back.
. /tmp/po/tests/lib.sh

po_stop
po_start
sudo -n slay -f -Q mic > /dev/null 2>&1
sleep 1
nohup sudo -n python3 -c "$DETACH" sh -c "$B/mic 2>&1 | sleep 600" > /dev/null 2>&1 &
wait_dev /dev/mic || echo "FAIL /dev/mic did not appear"
sleep 2
sudo -n $B/pullctl source none --mix > /dev/null
po_start_tunes > /dev/null 2>&1
sleep 2
rm_done() { python3 -c "import os; os.path.exists('$L/pipe-done') and os.remove('$L/pipe-done')"; }
rm_done
( i=0; while [ $i -lt 100 ]; do sudo -n $B/pullctl source wav /tmp/po/clips/no-such-clip-$i.wav > /dev/null 2>&1; i=$((i + 1)); done; echo $i > $L/pipe-done ) &
lp=$!
i=0
while [ $i -lt 40 ] && [ ! -f $L/pipe-done ]; do sleep 1; i=$((i + 1)); done
if [ -f $L/pipe-done ]; then answered=$(cat $L/pipe-done); else answered=stuck; fi
kill $lp 2> /dev/null
echo "refused requests answered: $answered of 100"
a=$($B/pullctl status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
sleep 3
b=$($B/pullctl status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
n=$((b - a))
echo "mic blocks in 3 s after the requests: $n"
sudo -n slay -f -Q sleep > /dev/null 2>&1
[ "$answered" = 100 ] && [ $n -ge 20 ] && v=0 || v=1
echo "LOG_PIPE verdict rc=$v"
exit $v
