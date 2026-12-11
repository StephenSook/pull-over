#!/bin/sh
# S0 probe 7 scenario: shared-memory ring across processes, as qnxuser.
B=/tmp/s0
R=$B/p7_shm
$R unlink > /dev/null 2>&1

echo "== p7 create"
$R create; echo "rc=$?"
ls -l /dev/shmem/po_s0_ring

echo "== p7 reader follows two writer processes in turn"
$R reader 3 > $B/p7.reader1.out 2>&1 &
RP=$!
sleep 1
$R writer 600; echo "writer A rc=$?"
$R writer 600; echo "writer B rc=$?"
wait $RP; echo "reader rc=$?"
cat $B/p7.reader1.out
$R head

echo "== p7 writer killed with SIGKILL mid-run, a new writer continues"
$R reader 3 > $B/p7.reader2.out 2>&1 &
RP=$!
sleep 1
$R writer 100000 > $B/p7.writerK.out 2>&1 &
WP=$!
sleep 2
kill -9 $WP
wait $WP 2>/dev/null; echo "killed writer rc=$? (137 = SIGKILL)"
H1=$($R head)
$R writer 200; echo "writer C rc=$?"
H2=$($R head)
echo "after kill: $H1; after writer C (200 records): $H2"
wait $RP; echo "reader rc=$?"
cat $B/p7.reader2.out

$R unlink
ls /dev/shmem/po_s0_ring 2>&1
echo "== end"
