# Planted test for the bounded calls (src/qnx/deadline.cpp). pullover is stopped with
# SIGSTOP, then each case runs under a watchdog: a call that never returns is killed
# after 6 s and the case fails (HUNG).
. /tmp/po/tests/lib.sh

run_case() {  # run_case <name> <seconds> <command...>
    n=$1; t=$2; shift 2
    "$@" > $L/dl_$n.txt 2>&1 &
    p=$!
    i=0
    while [ $i -lt $t ] && kill -0 $p 2> /dev/null; do sleep 1; i=$((i + 1)); done
    if kill -0 $p 2> /dev/null; then
        kill -9 $p
        wait $p 2> /dev/null
        echo "case $n: HUNG, killed after ${t}s"
        r=1
    else
        wait $p
        r=$?
    fi
    cat $L/dl_$n.txt
    echo "case $n rc=$r"
    return $r
}

po_stop
po_start
rm -f $L/dl_opened $L/dl_go
$B/po_deadline drop > $L/dl_drop.txt 2>&1 &
dp=$!
i=0
while [ $i -lt 10 ] && [ ! -f $L/dl_opened ]; do sleep 1; i=$((i + 1)); done
pp=$(po_pid pullover)
echo "pullover pid=$pp: SIGSTOP"
sudo -n kill -STOP $pp

run_case late 6 $B/po_deadline late
c1=$?
run_case short 6 $B/po_deadline short
c2=$?
touch $L/dl_go
i=0
while [ $i -lt 6 ] && kill -0 $dp 2> /dev/null; do sleep 1; i=$((i + 1)); done
if kill -0 $dp 2> /dev/null; then
    kill -9 $dp
    echo "case drop: HUNG, killed after 6s"
    c3=1
else
    wait $dp
    c3=$?
fi
cat $L/dl_drop.txt
echo "case drop rc=$c3"

sudo -n kill -CONT $pp
echo "pullover pid=$pp: SIGCONT"
sleep 1
$B/pullctl status
po_stop
rc=1
[ $c1 -eq 0 ] && [ $c2 -eq 0 ] && [ $c3 -eq 0 ] && rc=0
echo "DEADLINE verdict late_rc=$c1 short_rc=$c2 drop_rc=$c3 rc=$rc"
exit $rc
