#!/bin/sh
# S0 probe 8 scenario: SLM. Read-only queries of the running instance, then a
# private second SLM instance (its own interface, its own config) that we start,
# exercise and stop. The running system instance is never sent a control command.
B=/tmp/s0
reset_files() {  # truncate files and make them writable by qnxuser and root
    for f in "$@"; do sudo -n sh -c ": > $f; chmod 666 $f"; done
}

echo "== running slm processes"
sudo -n pidin -p slm arguments
echo "== system slm config location"
ls -l /proc/boot/slm.cfg /dev/slm-init
echo "== system slm: listall (query only)"
slmctl -n /dev/slm-init "listall"; echo "rc=$?"
echo "== system slm: active -v (query only)"
slmctl -n /dev/slm-init "active -v"; echo "rc=$?"
echo "== SLM element names present in the slm binary"
sudo -n python3 -c "import re;d=open('/proc/boot/slm','rb').read();print(' '.join(sorted(set(x.decode() for x in re.findall(rb'SLM:[A-Za-z_]+',d)))))"

echo "== private slm instance at /dev/slm-po"
cat > $B/p8_slm.xml <<'EOF'
<SLM:system>
  <SLM:component name="po-dummy">
    <SLM:command>/tmp/s0/p8_dummy</SLM:command>
    <SLM:args>s0</SLM:args>
  </SLM:component>
</SLM:system>
EOF
reset_files $B/p8_starts $B/p8_slm.out
sudo -n /proc/boot/slm -n /dev/slm-po $B/p8_slm.xml > $B/p8_slm.out 2>&1 &
SLMBG=$!
i=0
while [ $i -lt 30 ] && [ ! -e /dev/slm-po ]; do sleep 1; i=$((i + 1)); done
ls -l /dev/slm-po
sleep 2
echo "-- private: active -v"
sudo -n slmctl -n /dev/slm-po "active -v"; echo "rc=$?"
echo "-- starts so far"; cat $B/p8_starts
D1=$(tail -1 $B/p8_starts | sed 's/.*pid=\([0-9]*\).*/\1/')
echo "-- kill -9 component pid=$D1"
sudo -n kill -9 "$D1"
sleep 4
echo "-- starts after kill"; cat $B/p8_starts
echo "-- private: restart po-dummy"
sudo -n slmctl -n /dev/slm-po "restart po-dummy"; echo "rc=$?"
sleep 3
echo "-- starts after restart"; cat $B/p8_starts
echo "-- private: stop po-dummy"
sudo -n slmctl -n /dev/slm-po "stop po-dummy"; echo "rc=$?"
sleep 2
sudo -n slmctl -n /dev/slm-po "active -v"; echo "rc=$?"
sudo -n slmctl -n /dev/slm-po "inactive -v"; echo "rc=$?"
echo "-- stop the private slm"
SLMPID=$(sudo -n pidin -p slm arguments | grep "slm-po" | awk '{print $1}')
echo "private slm pid=$SLMPID (background job pid=$SLMBG)"
if [ -n "$SLMPID" ]; then sudo -n kill "$SLMPID"; fi
wait $SLMBG 2>/dev/null; echo "private slm rc=$?"
sleep 1
echo "-- after stop"
ls /dev/slm-po 2>&1
sudo -n pidin -p p8_dummy 2>&1 | head -5
sudo -n pidin -p slm arguments
echo "-- private slm output"; cat $B/p8_slm.out
echo "== end"
