# Our own events in the QNX kernel trace (tracelogger), in order (lane PO-Q2, item 4).
# Prototype, not for real-world use. All sound is a recorded siren, a recorded song and a tone.
#
#   po_q2_trace.sh [bin dir]      default: $B; the red run passes a build from before our
#                                 trace events (git main), which sends none
#
# The listener, pullover and tunes each send a string event to the kernel trace when their
# state changes (src/qnx/trace.cpp, codes in src/common/proto.h: 400 listener, 401 pullover,
# 402 tunes duck, 403 tunes media). The test starts its own stack from the bin dir, runs
# tracelogger with the kernel's own event classes off (-F1 -F2 -F3 -F4 -F6 -F7: only user
# events stay), replays a recorded siren under a song, and prints our events in the order they
# happened, with a count of each.
# The raw trace (.kev) and traceprinter's text stay in the guest (/tmp/po/q2): they carry the
# kernel's time stamps, which QNX licence 4.6(i) keeps out of public files. Times are used
# here only to sort the events; this log has the order and the counts, no times.
# Pass (exit 0) when tracelogger captured into this run's own file, and one warning shows:
# "listener SIREN", then "pullover SIREN" and "tunes duck on" (in either order: the listener sets
# the duck flag before it publishes the state to pullover, and tunes runs on its own), both
# before the listener leaves the warning (its next state other than CLEARING), then "tunes duck
# off" after "tunes duck on" and before the next "listener SIREN"; and the replay raised SIREN.
. /tmp/po/tests/lib.sh

[ -n "$1" ] && B=$1
P=$B/pullctl
C=/tmp/po/clips
Q=/tmp/po/q2
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }
mkdir -p $Q
echo "== bin dir $B"
po_stop
po_start
nohup sudo -n python3 -c "$DETACH" $(po_t po-tunes) $B/tunes $Q/tone.wav > $L/tunes.log 2>&1 &
sleep 4
sudo -n $P source wav $C/song.wav --loop > /dev/null
sleep 3
TL=/system/bin/tracelogger
K=$Q/po-$$.kev
nohup sudo -n $TL -F1 -F2 -F3 -F4 -F6 -F7 -s 24 -f $K > $Q/tracelogger.out 2>&1 &
tp=$!
sleep 2
sudo -n $P replay $C/siren.wav --expect SIREN > $L/replay.txt 2>&1
rrc=$?
grep -E "^(replay verdict|event)" $L/replay.txt | head -12
# An event line whose own state is SIREN with a siren pattern (not block_state=, not a final
# line), and pullctl's own verdict (rc 0: the clip's last block was judged and the warning is up).
grep -E "^event seq=[0-9]+ state=SIREN " $L/replay.txt | grep -v -q "pattern=none" && [ $rrc -eq 0 ] && \
    pass "the siren raised SIREN (a siren pattern, replay rc=0)" || fail "no SIREN from the siren clip (replay rc=$rrc)"
sudo -n $P source wav $C/song.wav --loop > /dev/null
wait $tp
tlrc=$?
[ $tlrc -eq 0 ] && [ -s $K ] && pass "tracelogger captured this run's trace (its own file, rc=0)" || \
    fail "tracelogger rc=$tlrc, file $( [ -s $K ] && echo present || echo missing)"
# traceprinter is not on the image; run.py push copies the SDP's into /tmp/po/bin.
sudo -n /tmp/po/bin/traceprinter -f $K > $Q/po.txt 2>&1
sudo -n chmod 644 $Q/po.txt
python3 - $Q/po.txt > $Q/order.txt << 'EOF2'
import re, sys
ev = []
for line in open(sys.argv[1], errors="replace"):
    m = re.match(r't:0x([0-9a-f]+) .*USREVENT\s+:EVENT:(\d+)\s+STR:"([^"]*)"', line)
    if m and 400 <= int(m.group(2)) <= 403:
        ev.append((int(m.group(1), 16), int(m.group(2)), m.group(3)))
ev.sort()
counts = {}
for i, (_, code, text) in enumerate(ev, 1):
    print(f"ORDER {i} code={code} {text}")
    counts[(code, text)] = counts.get((code, text), 0) + 1
for (code, text), n in sorted(counts.items()):
    print(f"COUNT code={code} {text}: {n}")
print(f"TOTAL our_events={len(ev)}")
EOF2
cat $Q/order.txt
python3 - $Q/order.txt << 'EOF2'
import sys
seq = [l.split(" ", 3)[3].strip() for l in open(sys.argv[1]) if l.startswith("ORDER ")]
# One warning: from a "listener SIREN" up to the next one (or the end of the trace).
starts = [i for i, s in enumerate(seq) if s == "listener SIREN"]
ok = False
for k, ls in enumerate(starts):
    end = starts[k + 1] if k + 1 < len(starts) else len(seq)
    win = seq[ls + 1:end]
    # The warning ends when the listener leaves it: its first state after SIREN other than
    # CLEARING. pullover SIREN and duck on must come before that, so they belong to this warning.
    over = next((i for i, s in enumerate(win) if s.startswith("listener ") and s != "listener CLEARING"),
                len(win))
    def at(name, after=-1, before=len(win)):
        for i, s in enumerate(win):
            if after < i < before and s == name:
                return i
        return None
    ps, on = at("pullover SIREN", before=over), at("tunes duck on", before=over)
    off = at("tunes duck off", on) if on is not None else None
    found = ps is not None and on is not None and off is not None
    print(f"TRACE warning {k + 1}: listener SIREN at {ls + 1}; pullover SIREN "
          f"{'-' if ps is None else ls + 2 + ps}, duck on {'-' if on is None else ls + 2 + on}, "
          f"duck off {'-' if off is None else ls + 2 + off}: {'complete' if found else 'incomplete'}")
    ok = ok or found
print(f"TRACE warnings={len(starts)} complete={'yes' if ok else 'no'}")
sys.exit(0 if ok else 1)
EOF2
[ $? -eq 0 ] && pass "our events are in the kernel trace in the expected order" || fail "our events are missing or out of order"
sudo -n $P source none --mix > /dev/null
echo "PO_Q2_TRACE failed_checks=$bad"
[ $bad -eq 0 ]
exit $?
