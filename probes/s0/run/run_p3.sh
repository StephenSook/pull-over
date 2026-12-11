#!/bin/sh
# S0 probe 3 scenario: resource manager at /dev/potest.
B=/tmp/s0
reset_files() {  # truncate files and make them writable by qnxuser and root
    for f in "$@"; do sudo -n sh -c ": > $f; chmod 666 $f"; done
}

wait_ready() {  # wait_ready FILE: 0 when READY, 1 when the attach failed or 30 s passed
    i=0
    while [ $i -lt 30 ]; do
        grep -q READY "$1" 2>/dev/null && return 0
        grep -q "result=fail" "$1" 2>/dev/null && return 1
        sleep 1
        i=$((i + 1))
    done
    return 1
}

stop_server() {
    P=$(cat $B/p3.pid 2>/dev/null)
    if [ -n "$P" ]; then sudo -n kill "$P"; fi
}

echo "== p3 server as qnxuser at /dev/potest (attach under /dev without root)"
reset_files $B/p3.pid $B/p3.srv.out
$B/p3_resmgr server /dev/potest > $B/p3.srv.out 2>&1 &
SP=$!
if wait_ready $B/p3.srv.out; then
    echo "qnxuser attach succeeded; testing it"
    cat /dev/potest; $B/p3_resmgr client /dev/potest; echo "client rc=$?"
    stop_server
fi
wait $SP; echo "server rc=$?"
cat $B/p3.srv.out

echo "== p3 server as qnxuser at /tmp/s0/potest (attach outside /dev without root)"
reset_files $B/p3.pid $B/p3.srv.out
$B/p3_resmgr server /tmp/s0/potest > $B/p3.srv.out 2>&1 &
SP=$!
if wait_ready $B/p3.srv.out; then
    echo "qnxuser attach succeeded; stopping it"
    stop_server
fi
wait $SP; echo "server rc=$?"
cat $B/p3.srv.out

for drop in "" "--drop"; do
    echo "== p3 server as root at /dev/potest $drop"
    reset_files $B/p3.pid $B/p3.srv.out
    sudo -n $B/p3_resmgr server /dev/potest $drop > $B/p3.srv.out 2>&1 &
    SP=$!
    if wait_ready $B/p3.srv.out; then
        echo "-- ls -l /dev/potest"; ls -l /dev/potest
        echo "-- server identity"; sudo -n pidin -p "$(cat $B/p3.pid)" -F "%a %N %U %W"
        echo "-- cat /dev/potest as qnxuser"; cat /dev/potest; echo "cat rc=$?"
        echo "-- devctl client as qnxuser"; $B/p3_resmgr client /dev/potest; echo "client rc=$?"
        echo "-- devctl client as root"; sudo -n $B/p3_resmgr client /dev/potest; echo "client rc=$?"
        echo "-- cat /dev/potest again"; cat /dev/potest; echo "cat rc=$?"
        stop_server
    else
        echo "root server never became ready"
    fi
    wait $SP; echo "server rc=$? (143 = ended by SIGTERM from this script)"
    cat $B/p3.srv.out
    echo "-- path after stop"; ls /dev/potest 2>&1
done
echo "== end"
