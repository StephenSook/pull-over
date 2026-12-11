#!/bin/sh
# S0 probe 1 scenario. Runs as qnxuser; root parts use sudo -n.
B=/tmp/s0
reset_files() {  # truncate files and make them writable by qnxuser and root
    for f in "$@"; do sudo -n sh -c ": > $f; chmod 666 $f"; done
}

wait_line() {  # wait_line FILE PATTERN: up to 30 s for PATTERN to appear
    i=0
    while [ $i -lt 30 ]; do
        grep -q "$2" "$1" 2>/dev/null && return 0
        sleep 1
        i=$((i + 1))
    done
    return 1
}

echo "== p1 flags (qnxuser)"
$B/p1_channel flags; echo "rc=$?"
echo "== p1 flags (root)"
sudo -n $B/p1_channel flags; echo "rc=$?"

for mode in fixed plain; do
    echo "== p1 thread $mode (qnxuser)"
    $B/p1_channel thread $mode; echo "rc=$?"
done

xproc() {  # xproc MODE SERVER_AS(user|root|root:UID) CLIENT_AS(user|root)
    echo "== p1 cross-process mode=$1 server_as=$2 client_as=$3"
    reset_files $B/p1.chan $B/p1.srv.out
    case "$2" in
        root) sudo -n $B/p1_channel server $1 > $B/p1.srv.out 2>&1 & ;;
        root:*) sudo -n $B/p1_channel server $1 "${2#root:}" > $B/p1.srv.out 2>&1 & ;;
        *) $B/p1_channel server $1 > $B/p1.srv.out 2>&1 & ;;
    esac
    SP=$!
    if wait_line $B/p1.srv.out READY; then
        if [ "$3" = root ]; then
            sudo -n $B/p1_channel client; echo "client rc=$?"
        else
            $B/p1_channel client; echo "client rc=$?"
        fi
    else
        echo "server never became ready"
    fi
    wait $SP; echo "server rc=$?"
    echo "-- server output"
    cat $B/p1.srv.out
}
xproc fixed user user
xproc plain user user
xproc fixed root user
xproc fixed root:1000 user
xproc fixed root:2001 user
xproc fixed user root
echo "== end"
