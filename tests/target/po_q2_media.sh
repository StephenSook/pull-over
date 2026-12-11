# The stereo's media disk driver is stopped while the warning path keeps working
# (lane PO-Q2, item 1). Prototype, not for real-world use. All sound is recorded clips and our
# own songs.
#
#   po_q2_media.sh [boot|stream|loaded]
#
# The guest has two disks on two buses with two drivers: the system disk on IDE (devb-eide)
# and the stereo's media disk on AHCI (devb-ahci, our boot image's /proc/boot/devb-ahci,
# config/slm/pullover.xml po-media). The media driver mounts /media; the stereo plays
# /media/tunes.
#   boot: the stack the boot image started, under our SLM instance. After the checks below,
#     SLM must start a new media driver (its 20 s repair pause) and the music must come back.
#   stream: the test stops the boot stack and starts its own copy (lib.sh) with
#     tunes --stream, which reads each block from the file as it plays (the boot image's mode).
#   loaded (the red run): the same, but tunes loads the songs whole at start (the old mode), so
#     the music does not depend on the disk after start, and the "music stops" check must fail.
# Steps: the warning path listens to a recorded song (no siren) in a loop; po_refmon counts
# what the stereo plays; the media driver is killed (kill -9); po_refmon counts again; the
# warning path's block count and pids are compared; a recorded siren is replayed.
# Pass (exit 0) when, after the kill: the media path is gone, the stereo's blocks are silent
# (at least 40 of 48), the stereo said its media read failed, /dev/pullover's block count went
# up by at least 32 with the same listener, mic and pullover pids, the siren raised SIREN,
# and no media driver had come back by the end of the siren.
# Counts and states only; no times.
. /tmp/po/tests/lib.sh

mode=${1:-boot}
P=$B/pullctl
[ "$mode" = boot ] && [ -x /proc/boot/pullctl ] && P=/proc/boot/pullctl
C=/tmp/po/clips
bad=0
fail() { echo "FAIL $*"; bad=$((bad + 1)); }
pass() { echo "PASS $*"; }
field() { sed -n "s/.* $1=\([^ ]*\).*/\1/p" | head -1; }

echo "== mode=$mode"
if [ "$mode" != boot ]; then
    po_stop
    # The media driver, as the boot image starts it (config/slm/pullover.xml po-media).
    sudo -n $(po_t po-media) /proc/boot/devb-ahci cam pnp,user=20:20 disk name=media blk automount=media0:/media:qnx6 > $L/devb-ahci.log 2>&1
fi
i=0
while [ $i -lt 20 ] && [ ! -d /media/tunes ]; do sleep 1; i=$((i + 1)); done
echo "== the two disks and their drivers"
mount | grep -E "^/dev/(hd0|media0)"
sudo -n pidin -p devb-eide arguments | grep devb
sudo -n pidin -p devb-ahci arguments | grep devb
ls /media/tunes
[ -d /media/tunes ] || fail "the media disk is not mounted at /media"

if [ "$mode" = boot ]; then
    [ -n "$(po_slm_pid)" ] && pass "our SLM instance runs (/dev/slm-po)" || fail "no SLM instance /dev/slm-po"
    sudo -n pidin -p tunes arguments | grep tunes
else
    po_start
    if [ "$mode" = loaded ]; then
        nohup sudo -n python3 -c "$DETACH" $(po_t po-tunes) $B/tunes /media/tunes > $L/tunes.log 2>&1 &
    else
        nohup sudo -n python3 -c "$DETACH" $(po_t po-tunes) $B/tunes --stream /media/tunes > $L/tunes.log 2>&1 &
    fi
    sleep 4
fi
sudo -n $P source wav $C/song.wav --loop > /dev/null
sleep 3

tp=$(po_pid tunes)
echo "tunes pid=$tp"
# This tunes' "a read failed" lines so far: the boot stack's tunes lives through a media repair,
# so an earlier outage's line must not count for this one.
# A count that could not be read is "none", never 0, so a failed read of the log cannot make a
# stale line look new.
fails() {
    if sudo -n slog2info -b tunes > $L/slog-tunes.txt 2>&1; then
        grep "tunes\.$tp " $L/slog-tunes.txt | grep -c "media: a read failed"
    else
        echo none
    fi
}
echo "== before: what the stereo plays (32 blocks)"
$B/po_refmon 32 > $L/refmon-before.txt
cat $L/refmon-before.txt
sound0=$(grep '^refmon' $L/refmon-before.txt | field sound)
[ "${sound0:-0}" -ge 28 ] && pass "the stereo plays from the media disk (sound blocks=$sound0 of 32)" || \
    fail "the stereo is not playing before the kill (sound blocks=${sound0:-none})"
s0=$($P status)
echo "$s0"
b0=$(echo "$s0" | field blocks)
lp0=$(echo "$s0" | field listener); mp0=$(echo "$s0" | field mic); pp0=$(echo "$s0" | field pullover)

f0=$(fails)
echo "== kill the media disk driver (kill -9 devb-ahci)"
d=$(po_pid devb-ahci)
echo "devb-ahci pid=$d"
[ -n "$d" ] && sudo -n kill -9 $d
sleep 1
[ -z "$(po_pid devb-ahci)" ] && pass "devb-ahci is gone" || fail "devb-ahci still runs"
ls /media/tunes > /dev/null 2>&1 && fail "/media/tunes still answers" || pass "/media/tunes no longer answers"
mount | grep -q "^/dev/hd0" && pass "the system disk is still mounted (devb-eide untouched)" || fail "the system disk is gone"

echo "== after: what the stereo plays (48 blocks)"
$B/po_refmon 48 > $L/refmon-after.txt
cat $L/refmon-after.txt
silent=$(grep '^refmon' $L/refmon-after.txt | field silent)
[ "${silent:-0}" -ge 40 ] && pass "the music stopped: silent blocks=$silent of 48" || \
    fail "the music did not stop: silent blocks=${silent:-none} of 48"
# Only this tunes' own lines (buffer tunes.<pid>), and only new ones since the kill.
f1=$(fails)
[ "$f0" != none ] && [ "$f1" != none ] && [ "$f1" -gt "$f0" ] && pass "this stereo (pid $tp) reported a failed media read after the kill ($f0 -> $f1)" || \
    fail "this stereo (pid $tp) reported no new failed media read ($f0 -> $f1)"

s1=$($P status)
echo "$s1"
b1=$(echo "$s1" | field blocks)
st1=$(echo "$s1" | field state)
[ $((b1 - b0)) -ge 32 ] && pass "/dev/pullover kept advancing: blocks $b0 -> $b1, state=$st1" || \
    fail "/dev/pullover did not advance: blocks $b0 -> $b1"
[ "$(echo "$s1" | field listener)" = "$lp0" ] && [ "$(echo "$s1" | field mic)" = "$mp0" ] && \
    [ "$(echo "$s1" | field pullover)" = "$pp0" ] && pass "the warning path kept its pids (listener=$lp0 mic=$mp0 pullover=$pp0)" || \
    fail "a warning-path process changed"

echo "== a recorded siren, with the media driver gone"
sudo -n $P replay $C/siren.wav --expect SIREN > $L/replay.txt 2>&1
rrc=$?
grep -E "^(replay verdict|event)" $L/replay.txt | head -12
# An event line whose own state is SIREN with a siren pattern (not block_state=, not a final
# line), and pullctl's own verdict (rc 0: the clip's last block was judged and the warning is up).
grep -E "^event seq=[0-9]+ state=SIREN " $L/replay.txt | grep -v -q "pattern=none" && [ $rrc -eq 0 ] && \
    pass "the siren raised SIREN (a siren pattern, replay rc=0)" || fail "no SIREN from the siren clip (replay rc=$rrc)"

[ -z "$(po_pid devb-ahci)" ] && pass "the media driver was still down after the siren" || \
    fail "a media driver was back before the siren ended, so the siren did not prove the outage"

if [ "$mode" = boot ]; then
    echo "== SLM starts the media driver again (up to 60 s), and the music comes back"
    d1=""
    for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
        d1=$(po_pid devb-ahci)
        [ -n "$d1" ] && [ -d /media/tunes ] && break
        sleep 5
    done
    echo "devb-ahci pid now=${d1:-none}"
    [ -n "$d1" ] && [ "$d1" != "$d" ] && [ -d /media/tunes ] && pass "SLM started a new media driver (pid $d -> $d1) and /media is back" || \
        fail "the media driver did not come back"
    sleep 4
    $B/po_refmon 32 > $L/refmon-back.txt
    cat $L/refmon-back.txt
    snd=$(grep '^refmon' $L/refmon-back.txt | field sound)
    [ "${snd:-0}" -ge 16 ] && pass "the music came back (sound blocks=$snd of 32)" || fail "the music did not come back"
    sudo -n $P source none --mix > /dev/null
else
    sudo -n $P source none > /dev/null
fi

echo "== the stereo's own log (no times)"
sudo -n slog2info -b tunes 2>/dev/null | grep "tunes\.$tp " | sed -E 's/^([A-Z][a-z][a-z] +[0-9]+ +)?[0-9:.]+ +//' | \
    grep -E "tunes pid=|playing|media:" | tail -6
echo "PO_Q2_MEDIA mode=$mode failed_checks=$bad"
[ $bad -eq 0 ]
exit $?
