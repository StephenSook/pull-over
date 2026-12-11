# A full stderr pipe does not stop mic (Codex review 4.4, second half). mic is started with
# its stderr into a FIFO whose reader never reads; the FIFO is then filled to capacity
# (64 KiB on this guest) by a second writer. mic is then asked 20 times to play a WAV that
# does not exist (mic refuses each and logs it; pullctl cannot refuse it first). The old mic
# wrote every log line to stderr as well as slog2, so it waited on that write inside its
# device handler. Pass (exit 0) when all 20 requests are answered within 30 s and mic still
# makes blocks (mic_seq advances by at least 20 in 3 s). Leaves the stack started from
# /tmp/po/bin (po_start); cold boot to go back.
. /tmp/po/tests/lib.sh

po_stop
po_start
po_start_tunes > /dev/null 2>&1
sudo -n slay -f -Q mic > /dev/null 2>&1
F=$L/mic-stderr.fifo
[ -p $F ] || mkfifo $F
chmod 666 $F
nohup python3 -c "$DETACH" sh -c "sleep 600 < $F" > /dev/null 2>&1 &
sleep 1
nohup sudo -n python3 -c "$DETACH" sh -c "$B/mic > /dev/null 2> $F" > /dev/null 2>&1 &
wait_dev /dev/mic || echo "FAIL /dev/mic did not appear"
sleep 2
sudo -n $B/pullctl source none --mix > /dev/null
python3 -c "
import os
fd = os.open('$F', os.O_WRONLY | os.O_NONBLOCK)
n = 0
try:
    while True:
        n += os.write(fd, b'#' * 256)
except BlockingIOError:
    pass
os.close(fd)
print('filled the stderr FIFO with', n, 'bytes')"
sleep 1
python3 -c "import os; os.path.exists('$L/pipe-done') and os.remove('$L/pipe-done')"
( i=0; while [ $i -lt 20 ]; do sudo -n $B/pullctl source wav /tmp/po/clips/no-such-clip-$i.wav > /dev/null 2>&1; i=$((i + 1)); done; echo $i > $L/pipe-done ) &
lp=$!
i=0
while [ $i -lt 30 ] && [ ! -f $L/pipe-done ]; do sleep 1; i=$((i + 1)); done
if [ -f $L/pipe-done ]; then answered=$(cat $L/pipe-done); else answered=stuck; fi
kill $lp 2> /dev/null
echo "refused requests answered: $answered of 20"
a=$($B/pullctl status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
sleep 3
b=$($B/pullctl status | sed -n 's/.* mic_seq=\([0-9]*\).*/\1/p')
n=$((b - a))
echo "mic blocks in 3 s after the requests: $n"
sudo -n slay -f -Q sleep > /dev/null 2>&1
[ "$answered" = 20 ] && [ $n -ge 20 ] && v=0 || v=1
echo "LOG_PIPE verdict rc=$v"
exit $v
