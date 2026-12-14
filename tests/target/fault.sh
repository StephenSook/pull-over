# What the warning path does when the kernel refuses it a thread, a mutex or a time limit. Each
# is made to fail in one process only (tests/target/po_fault.cpp, preloaded).
#   1. mic without its network thread, then without its mutex: a tcp source is refused and the
#      clip that plays goes on. A mic that took the source would stop the clip for an input
#      nothing reads. The mutex that could not be made is never locked.
#   2. The listener without a time limit on its call to pullover, and pullover stopped: the
#      listener must not wait in that call (its thread stays in RECEIVE), since a call with no
#      limit to a stopped process never returns.
#   3. The stereo without the mutex of its output queue: it plays on (its ring keeps moving), it
#      says the output is off, and that mutex is never locked.
# Pass (exit 0) when all hold, each fault was seen to happen (po_fault's own line) and pullover
# was seen stopped in 2.
. /tmp/po/tests/lib.sh

P=$B/pullctl
F=$B/po_fault.so
bad=0
field() { echo "$2" | tr ' ' '\n' | grep "^$1=" | head -1 | cut -d= -f2; }
fail() { echo "FAIL $1"; bad=$((bad + 1)); }
happened() {  # happened <fault> <log>: the fault was made, and no mutex that failed was locked
    grep -q "po_fault: $1 failed" $2 || fail "$1: the fault did not happen"
    grep "po_fault: lock of" $2 && fail "$1: a mutex that was never made was locked"
}

for f in thread mutex; do
    echo "== 1. mic, fault: $f"
    po_stop
    po_start
    sudo -n slay -f -Q mic > /dev/null 2>&1
    sleep 1
    nohup sudo -n python3 -c "$DETACH" env LD_PRELOAD=$F PO_FAULT=$f $B/mic > $L/mic-fault.log 2>&1 &
    i=0
    while [ $i -lt 20 ] && ! grep -q "mic pid=" $L/mic-fault.log; do sleep 1; i=$((i + 1)); done
    grep -o "net_thread=[0-9]*" $L/mic-fault.log
    grep -q "net_thread=0 " $L/mic-fault.log && fail "$f: the network thread runs"
    sudo -n $P source wav $C/song.wav --loop | head -1
    sleep 2
    sudo -n $P source tcp 127.0.0.1:7098 2>&1
    [ $? -ne 0 ] || fail "$f: a source nothing can read was accepted"
    sleep 2
    s=$($P status)
    echo "state=$(field state "$s") source=$(field source "$s")"
    [ "$(field source "$s")" = REPLAY ] || fail "$f: the clip no longer plays"
    happened $f $L/mic-fault.log
done

echo "== 2. the listener, fault: timeout"
po_stop
po_start
sudo -n slay -f -Q listener > /dev/null 2>&1
sleep 1
nohup sudo -n python3 -c "$DETACH" env LD_PRELOAD=$F PO_FAULT=timeout $B/listener > $L/listener-fault.log 2>&1 &
i=0
while [ $i -lt 20 ] && ! grep -q "listener pid=" $L/listener-fault.log; do sleep 1; i=$((i + 1)); done
grep -q "listener pid=" $L/listener-fault.log || fail "timeout: the listener did not start"
sudo -n $P source wav $C/song.wav --loop || fail "timeout: no clip to judge"
pp=$(po_pid pullover)
trap 'sudo -n kill -CONT $pp 2> /dev/null' EXIT  # never leave it stopped
sudo -n kill -STOP $pp || fail "timeout: pullover was not stopped"
sleep 1
st=$(sudo -n pidin -p pullover -F '%J' | grep -v STATE | head -1 | tr -d ' ')
echo "pullover's thread: ${st:-none}"
[ "$st" = STOPPED ] || fail "timeout: pullover is not stopped"
waits=0
for i in 1 2 3 4 5; do
    j=$(sudo -n pidin -p listener -F '%J' | grep -v STATE | head -1 | tr -d ' ')
    echo "pullover stopped, the listener's thread: ${j:-none}"
    [ "$j" = RECEIVE ] || waits=$((waits + 1))
    sleep 1
done
sudo -n kill -CONT $pp
[ $waits -eq 0 ] || fail "timeout: the listener waited on a stopped pullover"
happened timeout $L/listener-fault.log

echo "== 3. the stereo, fault: mutex"
po_stop
po_start
nohup sudo -n python3 -c "$DETACH" env PO_SINK=10.0.2.2:7096 LD_PRELOAD=$F PO_FAULT=mutex $B/tunes $C/song.wav > $L/tunes-fault.log 2>&1 &
i=0
while [ $i -lt 20 ] && ! grep -q "tunes pid=" $L/tunes-fault.log; do sleep 1; i=$((i + 1)); done
grep -o "songs=[0-9]* .*sink=.*" $L/tunes-fault.log
grep -q "sink=none sink_thread=[1-9]" $L/tunes-fault.log || fail "mutex: the stereo still queues for an output with no thread"
sudo -n $P source none --mix | head -1
sleep 2
a=$($P status | sed -n 's/.* mic_seq=\([0-9]*\) .*/\1/p')
sleep 2
b=$($P status | sed -n 's/.* mic_seq=\([0-9]*\) .*/\1/p')
need "mutex: blocks with the stereo in them" "$a" "$b" && [ $((b - a)) -ge 20 ] || fail "mutex: the stereo stopped"
happened mutex $L/tunes-fault.log

po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "FAULT verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
