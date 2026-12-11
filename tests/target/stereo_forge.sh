# A death report that names the live stereo must not drop the reference (Codex round 3,
# MEDIUM). The stack and tunes, with the song mixed into the microphone (source none --mix).
#   1. Root sends the listener a death pulse naming tunes' pid while tunes runs (po_pulse).
#      Want: 3 s later tunes still runs and the reference is not LOST. The old listener set
#      LOST at once and kept ignoring that live writer.
#   2. Control: tunes is really killed. Want: the reference LOST.
# Ends with the stack restarted from the boot image's SLM config.
. /tmp/po/tests/lib.sh

P=$B/pullctl
bad=0
field() { echo "$2" | tr ' ' '\n' | grep "^$1=" | head -1 | cut -d= -f2; }
po_stop
po_start
po_start_tunes
sudo -n $P source none --mix > /dev/null
sleep 3
tp=$(po_pid tunes)
s=$($P status)
echo "before: tunes pid=$tp ref=$(field ref "$s")"
echo "== 1. a forged death report naming the live tunes"
sudo -n $B/po_pulse death $tp
sleep 3
s=$($P status)
echo "3 s later: tunes running=$(po_pid tunes) ref=$(field ref "$s")"
grep "reference LOST\|not confirmed" $L/listener.log | sed 's/pid=[0-9]*/pid=<tunes>/' | tail -2
[ "$(po_pid tunes)" = "$tp" ] || { echo "FAIL 1: tunes is gone"; bad=$((bad + 1)); }
[ "$(field ref "$s")" = "LOST" ] && { echo "FAIL 1: the reference is LOST while tunes runs"; bad=$((bad + 1)); }
echo "== 2. tunes really killed"
sudo -n kill -9 $tp
sleep 2
s=$($P status)
echo "after the kill: ref=$(field ref "$s")"
[ "$(field ref "$s")" = "LOST" ] || { echo "FAIL 2: the reference is not LOST"; bad=$((bad + 1)); }
po_stop
nohup sudo -n python3 -c "$DETACH" /proc/boot/slm -v -n /dev/slm-po /proc/boot/pullover.xml > $L/slm-boot.log 2>&1 &
wait_dev /dev/mic
echo "STEREO_FORGE verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
