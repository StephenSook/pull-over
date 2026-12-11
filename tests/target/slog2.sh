# Our processes log to slog2 (src/qnx/slog2.cpp: slog2_register, slog2c). With the stack the
# boot image started, slog2info shows each one's buffer set and its start lines. Prints the
# buffer sets found and two start lines per process; time stamps and any time figure in a
# line are removed (QNX licence 4.6(i)). Pass (exit 0) when mic, listener and pullover each
# have lines.
. /tmp/po/tests/lib.sh

sudo -n slog2info > $L/slog2.txt 2> /dev/null
bad=0
for n in mic listener pullover classifier tunes bridge; do
    c=$(grep -c " $n\.[0-9]* " $L/slog2.txt)
    echo "== $n: $c lines"
    grep " $n\.[0-9]* " $L/slog2.txt | head -2 | sed -E 's/^[A-Z][a-z]{2} [0-9]+ [0-9:.]+ +//; s/[0-9]+ ms/<redacted> ms/g'
    case $n in mic|listener|pullover) [ "$c" -gt 0 ] || bad=$((bad + 1)) ;; esac
done
echo "SLOG2 verdict failed=$bad rc=$([ $bad -eq 0 ] && echo 0 || echo 1)"
[ $bad -eq 0 ]
