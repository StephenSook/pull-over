#!/bin/sh
# S0 probe 4 scenario: priorities and a priority-inheritance mutex.
B=/tmp/s0
echo "== p4 prio (qnxuser)"
$B/p4_prio; echo "rc=$?"
echo "== p4 prio (root)"
sudo -n $B/p4_prio; echo "rc=$?"
echo "== end"
