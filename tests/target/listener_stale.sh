# The listener does not judge blocks that were already old when it reached them (Codex
# review 4.1, listener side). mic plays the recorded clip (a siren 6 dB under music, REPLAY)
# while the listener is stopped with SIGSTOP for the whole clip, then continued. Every block
# of the clip is then more than 256 ms old. Pass (exit 0) when no SIREN is raised from that
# backlog: the old listener judged the whole backlog and raised SIREN from old audio.
# Controls: the same clip with the listener running raises SIREN.
. /tmp/po/tests/lib.sh

P=$B/pullctl
[ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
lp=$(po_pid listener)
echo "listener pid=$lp"
sudo -n $P source none > /dev/null
sleep 1
echo "== control: the clip with the listener running"
sudo -n $P replay /tmp/po/clips/under-music.wav > $L/ls-control.log 2>&1
grep -E "^event seq=[0-9]+ state=" $L/ls-control.log | sed "s/age_ms=[0-9]*//"
control=$(grep -c "^event seq=[0-9]* state=SIREN" $L/ls-control.log)
sleep 2
echo "== the clip while the listener is stopped, then continued"
sudo -n kill -STOP $lp
sudo -n $P replay /tmp/po/clips/under-music.wav > $L/ls-stopped.log 2>&1 &
rp=$!
sleep 4
sudo -n kill -CONT $lp
wait $rp
grep -E "^event seq=[0-9]+ state=" $L/ls-stopped.log | sed "s/age_ms=[0-9]*//"
stopped=$(grep -c "^event seq=[0-9]* state=SIREN" $L/ls-stopped.log)
sudo -n $P source none --mix > /dev/null
echo "SIREN events: control=$control stopped=$stopped"
[ "$control" -ge 1 ] && [ "$stopped" -eq 0 ] && v=0 || v=1
echo "LISTENER_STALE verdict rc=$v"
exit $v
