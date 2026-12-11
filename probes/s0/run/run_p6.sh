#!/bin/sh
# S0 probe 6 scenario: death notices without polling. Run once as qnxuser
# (sh run_p6.sh) and once as root (sudo -n sh run_p6.sh).
B=/tmp/s0
U=$(id -u)

wait_for() {  # wait_for FILE PATTERN: up to 30 s
    i=0
    while [ $i -lt 30 ]; do
        grep -q "$2" "$1" 2>/dev/null && return 0
        sleep 1
        i=$((i + 1))
    done
    return 1
}

echo "== p6 watcher + victim (uid=$U)"
: > $B/p6.watch; : > $B/p6.victim; : > $B/p6.watch.$U.out; : > $B/p6.victim.$U.out
$B/p6_death watch > $B/p6.watch.$U.out 2>&1 &
WP=$!
$B/p6_death victim > $B/p6.victim.$U.out 2>&1 &
VP=$!
if wait_for $B/p6.watch.$U.out HELLO; then
    echo "-- kill -9 victim pid=$VP"
    kill -9 $VP
else
    echo "-- watcher never saw hello; killing victim anyway"
    kill -9 $VP
fi
wait $WP; echo "watch rc=$?"
wait $VP 2>/dev/null; echo "victim rc=$? (137 = SIGKILL)"
echo "-- watcher output"; cat $B/p6.watch.$U.out
echo "-- victim output"; cat $B/p6.victim.$U.out

echo "== p6 client told of server death via _NTO_CHF_COID_DISCONNECT (uid=$U)"
: > $B/p6.server; : > $B/p6.cwatch.ready; : > $B/p6.cwatch.$U.out
$B/p6_death server > /dev/null 2>&1 &
SP=$!
$B/p6_death cwatch > $B/p6.cwatch.$U.out 2>&1 &
CP=$!
i=0
while [ $i -lt 30 ] && [ ! -s $B/p6.cwatch.ready ]; do sleep 1; i=$((i + 1)); done
echo "-- kill -9 server pid=$SP"
kill -9 $SP
wait $CP; echo "cwatch rc=$?"
wait $SP 2>/dev/null
cat $B/p6.cwatch.$U.out

echo "== p6 procmgr PROCESS_DEATH delivery variants (uid=$U)"
$B/p6_death deathmodes; echo "rc=$?"

if [ "$U" != 0 ]; then
    echo "== p6 cross-uid: qnxuser watcher, root victim"
    : > $B/p6.watch; : > $B/p6.victim; : > $B/p6.watch.x.out
    $B/p6_death watch > $B/p6.watch.x.out 2>&1 &
    WP=$!
    sudo -n $B/p6_death victim > /dev/null 2>&1 &
    if wait_for $B/p6.watch.x.out HELLO; then
        RV=$(awk '{print $1}' $B/p6.victim)
        echo "-- sudo kill -9 root victim pid=$RV"
        sudo -n kill -9 "$RV"
    else
        echo "-- watcher never saw hello"
    fi
    wait $WP; echo "watch rc=$?"
    wait
    cat $B/p6.watch.x.out
fi
echo "== end"
