# C2: the three-process warning path judges a replayed clip in the guest.
# Pass: a siren clip ends in SIREN (rc 0) and a song-only clip ends clear (rc 0).
. /tmp/po/tests/lib.sh
po_stop
po_start
echo "== processes: pid tid name uid priority (pidin as root)"
show_prio
echo "== replay siren clip, expect SIREN (input labelled REPLAY)"
sudo -n $B/pullctl replay $C/siren.wav --expect SIREN
r1=$?
echo "pullctl rc=$r1"
echo "== replay song-only clip, expect NONE (input labelled REPLAY)"
sudo -n $B/pullctl replay $C/song.wav --expect NONE
r2=$?
echo "pullctl rc=$r2"
$B/pullctl status
echo "== listener log"
tail -8 $L/listener.log
rc=1
[ $r1 -eq 0 ] && [ $r2 -eq 0 ] && rc=0
echo "C2 verdict siren_rc=$r1 song_rc=$r2 rc=$rc"
exit $rc
