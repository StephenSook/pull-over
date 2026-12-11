#!/bin/sh
# S0 probe 5 scenario: root drops every ability, then a privileged action gets EPERM,
# logged to slog2 and read back with slog2info.
B=/tmp/s0
reset_files() {  # truncate files and make them writable by qnxuser and root
    for f in "$@"; do sudo -n sh -c ": > $f; chmod 666 $f"; done
}
echo "== p5 ability drop (root)"
reset_files $B/p5.ready $B/p5.run.out
sudo -n $B/p5_ability > $B/p5.run.out 2>&1 &
SP=$!
i=0
while [ $i -lt 30 ] && [ ! -s $B/p5.ready ]; do sleep 1; i=$((i + 1)); done
P=$(cat $B/p5.ready 2>/dev/null)
if [ -n "$P" ]; then
    echo "-- pidin abilities of the dropped process pid=$P"
    sudo -n pidin -p "$P" abilities
else
    echo "-- ready file never written"
fi
wait $SP; echo "p5 rc=$?"
cat $B/p5.run.out
echo "== slog2info -b pullover_s0 (root)"
sudo -n slog2info -b pullover_s0; echo "rc=$?"
echo "== slog2info -b pullover_s0 (qnxuser)"
slog2info -b pullover_s0; echo "rc=$?"
echo "== p5 as qnxuser (baseline: not root, before any drop)"
$B/p5_ability; echo "rc=$?"
echo "== end"
