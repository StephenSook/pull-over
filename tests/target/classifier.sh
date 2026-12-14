# The classifier on the running stack:
#   part 1: it connects; pullctl shows ai=ON and its pid.
#   part 2: a siren replay still raises SIREN, and the listener accepted hints.
#   part 3: a second classifier is refused while the first is connected.
#   part 4: kill -9 the classifier: ai=OFFLINE, and the warnings continue (SIREN on the
#           siren clip, NONE on the song clip) with no classifier at all.
#   part 5: an input outage (run between parts 3 and 4): 24 blocks of a song, nothing for 3 s,
#           then 24 blocks of a siren from the same tcp source. The classifier runs with
#           PO_CLASSIFIER_TRACE=1, so it logs every window it judges. It must judge the song,
#           then no window in the first 16 blocks after the outage (a window holds 32 frames,
#           which end in the 17th, so an earlier one would hold sound from both sides), then
#           judge again within the next 4.
#   part 6: the listener is killed and started again with no input, so the classifier has no
#           siren to report: it must connect to the new listener by itself. (Run before part 3:
#           a second classifier takes the first one's entry in /po_dir, so the first could not
#           connect again after it.) Then it is sent a "connection died" pulse for every
#           connection number it could hold, while the listener runs: one that comes late names
#           a number that is in use again, and must not cut the live connection.
. /tmp/po/tests/lib.sh

start_classifier() {  # start_classifier <log name>
    nohup sudo -n python3 -c "$DETACH" env PO_CLASSIFIER_TRACE=1 $B/classifier > $L/$1.log 2>&1 &
    i=0
    while [ $i -lt 15 ] && ! grep -q "connected to the listener\|refused hello" $L/$1.log 2> /dev/null; do
        sleep 1
        i=$((i + 1))
    done
}

field() {  # field <name> <status line>
    echo "$2" | tr ' ' '\n' | grep "^$1=" | head -1 | cut -d= -f2
}

po_stop
po_start
start_classifier classifier
cat $L/classifier.log
sudo -n pidin -p classifier -F "%a %b %N %U %p"

echo "== part 1: connected"
s=$($B/pullctl status)
echo "$s"
cpid=$(po_pid classifier)
p1=1
[ "$(field ai "$s")" = "ON" ] && [ -n "$cpid" ] && [ "$(field classifier "$s")" = "$cpid" ] && p1=0
echo "part 1 ai=$(field ai "$s") classifier=$(field classifier "$s") pidin=$cpid -> rc=$p1"

echo "== part 2: siren replay with the classifier"
sudo -n $B/pullctl replay $C/siren.wav --expect SIREN
r2=$?
s=$($B/pullctl status)
echo "$s"
h=$(field hints "$s")
grep "window seq" $L/classifier.log | tail -4
p2=1
[ $r2 -eq 0 ] && [ -n "$h" ] && [ "$h" -ge 1 ] && p2=0
echo "part 2 replay_rc=$r2 hints_accepted=$h -> rc=$p2"

echo "== part 6: a new listener, no input"
sudo -n $B/pullctl source none > /dev/null
lp=$(po_pid listener)
sudo -n kill -9 $lp
sleep 1
nohup sudo -n python3 -c "$DETACH" $B/listener > $L/listener.log 2>&1 &
i=0
while [ $i -lt 10 ]; do
    sleep 1
    s=$($B/pullctl status)
    [ "$(field ai "$s")" = "ON" ] && [ "$(field listener "$s")" = "$(po_pid listener)" ] && break
    i=$((i + 1))
done
p6=1
[ "$(field ai "$s")" = "ON" ] && [ "$(field classifier "$s")" = "$cpid" ] && [ -n "$lp" ] &&
    [ "$(field listener "$s")" != "$lp" ] && [ "$(field listener "$s")" != 0 ] && p6=0
echo "part 6 listener $lp -> $(field listener "$s") ai=$(field ai "$s") classifier=$(field classifier "$s") -> rc=$p6"
g0=$(grep -c "listener gone" $L/classifier.log)
$B/po_pulse coid $cpid || p6=1
sleep 2
g1=$(grep -c "listener gone" $L/classifier.log)
s=$($B/pullctl status)
[ "$g1" = "$g0" ] && [ "$(field ai "$s")" = "ON" ] || p6=1
echo "part 6 late pulses: connections cut=$((g1 - g0)) ai=$(field ai "$s") -> rc=$p6"

echo "== part 3: a second classifier"
start_classifier classifier2
cat $L/classifier2.log
p3=1
grep -q "refused hello errno=16" $L/classifier2.log && p3=0
# The second one keeps retrying: stop it before part 4.
for p in $(sudo -n pidin -p classifier -F "%a" | grep -v pid); do
    [ "$p" = "$cpid" ] || sudo -n kill -9 $p
done
echo "part 3 second classifier refused -> rc=$p3"

echo "== part 5: an input outage"
python3 - << 'EOF2' > $L/outage.log 2>&1 &
import os, socket, time, wave
song, siren = (wave.open("/tmp/po/clips/%s.wav" % n, "rb").readframes(k * 1024) for n, k in (("song", 24), ("siren", 24)))
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 7097))
s.listen(1)
s.settimeout(30)
c, _ = s.accept()
c.sendall(b"POPCM001" + bytes([2]))


def play(pcm):
    t0 = time.monotonic()
    for i in range(0, len(pcm), 2048):
        c.sendall(pcm[i:i + 2048])
        time.sleep(max(0, t0 + (i // 2048 + 1) * 0.064 - time.monotonic()))


play(song)
time.sleep(1)
open("/tmp/po/log/outage-mark", "w").close()
time.sleep(2)
play(siren)
time.sleep(1)
print("streamer: 24 blocks of a song, an outage, 24 blocks of a siren")
c.close()
EOF2
op=$!
python3 -c "import os; os.path.exists('$L/outage-mark') and os.remove('$L/outage-mark')"
first=$(field mic_seq "$($B/pullctl status)")
sudo -n $B/pullctl source tcp 127.0.0.1:7097 | head -1
i=0
while [ $i -lt 30 ] && [ ! -e $L/outage-mark ]; do sleep 1; i=$((i + 1)); done
before=$(field mic_seq "$($B/pullctl status)")
wait $op
sent=$?
cat $L/outage.log
after=$(field mic_seq "$($B/pullctl status)")
p5=1
windows() {  # windows <after seq> <to seq>: the seqs of the windows it judged in that range
    sed -n "s/.*window seq=\([0-9]*\) .*/\1/p" $L/classifier.log | awk -v a=$1 -v b=$2 '$1 > a && $1 <= b'
}
if need "part 5 mic_seq" "$first" "$before" "$after"; then
    song=$(windows $first $before | grep -c .)
    early=$(windows $before $((before + 16)) | grep -c .)
    again=$(windows $((before + 16)) $((before + 20)) | grep -c .)
    [ $sent -eq 0 ] && [ "$song" -ge 1 ] && [ $((after - before)) -ge 20 ] && [ "$early" = 0 ] && [ "$again" -ge 1 ] && p5=0
    echo "part 5 windows of the song=$song, in the 16 blocks after the outage=$early, in the next 4=$again (blocks after the outage=$((after - before))) -> rc=$p5"
fi

echo "== part 4: kill -9 the classifier pid=$cpid"
sudo -n kill -9 $cpid
sleep 1
s=$($B/pullctl status)
echo "$s"
grep "AI OFFLINE" $L/listener.log
sudo -n $B/pullctl replay $C/siren.wav --expect SIREN
r4a=$?
sudo -n $B/pullctl replay $C/song.wav --expect NONE
r4b=$?
s2=$($B/pullctl status)
echo "$s2"
p4=1
[ "$(field ai "$s")" = "OFFLINE" ] && [ "$(field classifier "$s")" = "0" ] && [ $r4a -eq 0 ] && [ $r4b -eq 0 ] &&
    [ "$(field ai "$s2")" = "OFFLINE" ] && p4=0
echo "part 4 ai=$(field ai "$s") siren_rc=$r4a song_rc=$r4b -> rc=$p4"

po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
rc=1
[ $p1 -eq 0 ] && [ $p2 -eq 0 ] && [ $p3 -eq 0 ] && [ $p4 -eq 0 ] && [ $p5 -eq 0 ] && [ $p6 -eq 0 ] && rc=0
echo "CLASSIFIER verdict connected_rc=$p1 hints_rc=$p2 second_rc=$p3 offline_rc=$p4 outage_rc=$p5 new_listener_rc=$p6 rc=$rc"
exit $rc
