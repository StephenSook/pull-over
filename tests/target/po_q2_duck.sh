# The stereo turns down while the warning is up, and back up after it (lane PO-Q2, item 6).
# Prototype, not for real-world use. All sound is a recorded siren and a test tone.
#
#   po_q2_duck.sh [tunes binary]      default: $B/tunes; the red run passes a mutant built
#                                     with -DPO_TUNES_DUCK_GAIN=1.0f (no duck)
#
# tunes plays a steady 440 Hz test tone (/tmp/po/q2/tone.wav, made by the test on the Mac, at a
# fixed level), so a change in what it plays is the duck gain and nothing else. po_refmon reads
# every block tunes plays (/po_ref, the same block tunes sends to the speaker path) with the
# duck flag the listener sets, and prints runs of blocks with their median level. The warning
# path listens to a recorded siren (no mix: the tone stays out of the microphone).
# Pass (exit 0) when po_refmon saw, in order: blocks at the full level with the flag off, at
# least 8 blocks with the flag on whose median level is at least 10 dB below the full level,
# then blocks with the flag off back within 1 dB of the full level; and the replay raised SIREN.
# Levels are dBFS of our own program's output samples; counts and levels only, no times.
. /tmp/po/tests/lib.sh

TUNES=${1:-$B/tunes}
P=$B/pullctl
C=/tmp/po/clips
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }

[ -f /tmp/po/q2/tone.wav ] || { echo "FAIL no /tmp/po/q2/tone.wav"; echo "PO_Q2_DUCK failed_checks=1"; exit 1; }
echo "== tunes=$TUNES"
po_stop
po_start
nohup sudo -n python3 -c "$DETACH" $(po_t po-tunes) $TUNES --stream /tmp/po/q2/tone.wav > $L/tunes.log 2>&1 &
sleep 4
# po_refmon watches 260 blocks while the siren is replayed and the warning rises and clears.
$B/po_refmon 260 > $L/refmon-duck.txt &
mp=$!
sleep 3
sudo -n $P replay $C/siren.wav --expect SIREN > $L/replay.txt 2>&1
rrc=$?
grep -E "^(replay verdict|event)" $L/replay.txt | head -12
# An event line whose own state is SIREN with a siren pattern (not block_state=, not a final
# line), and pullctl's own verdict (rc 0: the clip's last block was judged and the warning is up).
grep -E "^event seq=[0-9]+ state=SIREN " $L/replay.txt | grep -v -q "pattern=none" && [ $rrc -eq 0 ] && \
    pass "the siren raised SIREN (a siren pattern, replay rc=0)" || fail "no SIREN from the siren clip (replay rc=$rrc)"
wait $mp
cat $L/refmon-duck.txt
# The order of runs with sound: off (full), on (ducked), off (full again). Runs of fewer than
# 3 blocks at a change of the flag are left out (the flag is read when a block is read).
awk '
/^seg / {
  for (i = 2; i <= NF; i++) { split($i, kv, "="); v[kv[1]] = kv[2] }
  if (v["sound"] != 1 || v["blocks"] < 3) next
  n++; duck[n] = v["duck"]; db[n] = v["rms_db"] + 0; nb[n] = v["blocks"]
}
END {
  full = ""; low = ""; back = ""; phase = 0; onblocks = 0
  for (i = 1; i <= n; i++) {
    if (phase == 0 && duck[i] == 0) { full = db[i]; phase = 1; continue }
    if (phase >= 1 && duck[i] == 1) { if (low == "" || db[i] > low) low = db[i]; onblocks += nb[i]; phase = 2; continue }
    if (phase == 2 && duck[i] == 0) { back = db[i]; phase = 3; break }
  }
  printf "DUCK full_db=%s ducked_db=%s back_db=%s ducked_blocks=%d\n", full, low, back, onblocks
  ok = (phase == 3 && onblocks >= 8 && full - low >= 10 && (back - full < 1 && full - back < 1))
  printf "DUCK check=%s\n", ok ? "pass" : "fail"
}' $L/refmon-duck.txt > $L/duck.txt
cat $L/duck.txt
grep -q "DUCK check=pass" $L/duck.txt && pass "the stereo ducked while the warning was up and came back after" || \
    fail "no duck seen in the stereo's output"
sudo -n $P source none > /dev/null
# Stop the tunes this test started (po_stop only knows the name "tunes", not a mutant's).
sudo -n slay -f -Q $(basename $TUNES) > /dev/null 2>&1
echo "PO_Q2_DUCK failed_checks=$bad"
[ $bad -eq 0 ]
exit $?
