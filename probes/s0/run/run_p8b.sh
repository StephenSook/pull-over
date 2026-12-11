#!/bin/sh
# S0 probe 8b: does a private SLM instance honour SLM:user and SLM:priority?
# The element names come from strings in the slm binary; the value syntax used
# here is a guess, verified only by the effect (uid and priority of the child).
B=/tmp/s0
reset_files() {  # truncate files and make them writable by qnxuser and root
    for f in "$@"; do sudo -n sh -c ": > $f; chmod 666 $f"; done
}

echo "== system slm: listall as root (query only)"
sudo -n slmctl -n /dev/slm-init "listall"; echo "rc=$?"

echo "== private slm with SLM:user 1000:1000 and SLM:priority 40"
cat > $B/p8b_slm.xml <<'EOF'
<SLM:system>
  <SLM:component name="po-user">
    <SLM:command>/tmp/s0/p8_dummy</SLM:command>
    <SLM:args>user</SLM:args>
    <SLM:user>1000:1000</SLM:user>
    <SLM:priority>40</SLM:priority>
  </SLM:component>
</SLM:system>
EOF
reset_files $B/p8_starts $B/p8b_slm.out
sudo -n /proc/boot/slm -n /dev/slm-po $B/p8b_slm.xml > $B/p8b_slm.out 2>&1 &
SLMBG=$!
i=0
while [ $i -lt 30 ] && [ ! -e /dev/slm-po ]; do sleep 1; i=$((i + 1)); done
sleep 2
sudo -n slmctl -n /dev/slm-po "active -v"; echo "rc=$?"
echo "-- starts"; cat $B/p8_starts
D=$(tail -1 $B/p8_starts | sed 's/.*pid=\([0-9]*\).*/\1/')
if [ -n "$D" ]; then
    echo "-- component identity and priority"
    sudo -n pidin -p "$D" -F "%a %N %U %W %p"
fi
echo "-- stop the private slm"
SLMPID=$(sudo -n pidin -p slm arguments | grep "slm-po" | awk '{print $1}')
echo "private slm pid=$SLMPID"
if [ -n "$SLMPID" ]; then sudo -n kill "$SLMPID"; fi
wait $SLMBG 2>/dev/null
sleep 1
ls /dev/slm-po 2>&1
sudo -n pidin -p p8_dummy 2>&1 | head -3
sudo -n pidin -p slm arguments
echo "-- private slm output"; cat $B/p8b_slm.out
echo "== end"
