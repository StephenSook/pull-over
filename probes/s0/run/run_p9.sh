#!/bin/sh
# S0 probe 9 scenario: C++20 toolchain sanity and the guest's identity.
B=/tmp/s0
echo "== p9 toolchain"
$B/p9_toolchain; echo "rc=$?"
echo "== uname -a"
uname -a
echo "== end"
