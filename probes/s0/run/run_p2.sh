#!/bin/sh
# S0 probe 2 scenario: 64 ms timer pulses over 10 s, as qnxuser then as root.
B=/tmp/s0
echo "== p2 timer (qnxuser)"
$B/p2_timer; echo "rc=$?"
echo "== p2 timer (root)"
sudo -n $B/p2_timer; echo "rc=$?"
echo "== end"
