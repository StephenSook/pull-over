# The classifier on the running stack:
#   part 1: it connects; pullctl shows ai=ON and its pid.
#   part 2: a siren replay still raises SIREN, and the listener accepted hints.
#   part 3: a second classifier is refused while the first is connected.
#   part 4: kill -9 the classifier: ai=OFFLINE, and the warnings continue (SIREN on the
#           siren clip, NONE on the song clip) with no classifier at all.
. /tmp/po/tests/lib.sh

start_classifier() {  # start_classifier <log name>
    nohup sudo -n python3 -c "$DETACH" $B/classifier > $L/$1.log 2>&1 &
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
rc=1
[ $p1 -eq 0 ] && [ $p2 -eq 0 ] && [ $p3 -eq 0 ] && [ $p4 -eq 0 ] && rc=0
echo "CLASSIFIER verdict connected_rc=$p1 hints_rc=$p2 second_rc=$p3 offline_rc=$p4 rc=$rc"
exit $rc
