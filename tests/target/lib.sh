# Shared helpers for the on-target tests (sourced; QNX sh). Never prints secrets.
B=/tmp/po/bin
L=/tmp/po/log
C=/tmp/po/clips
mkdir -p $L

po_stop() {
    for n in bridge classifier tunes mic listener pullover; do
        sudo -n slay -f -Q $n > /dev/null 2>&1
    done
    sleep 1
}

wait_dev() {
    i=0
    while [ $i -lt 20 ] && [ ! -e "$1" ]; do sleep 1; i=$((i + 1)); done
    [ -e "$1" ]
}

# po_start [VAR=value ...]: the extra variables go to the listener (for example REFGATE=0).
po_start() {
    # Root makes the shared-memory objects first, as the boot image does.
    if ! sudo -n $B/po_shm_init > $L/shm_init.log 2>&1; then
        echo "FAIL po_shm_init refused:"
        cat $L/shm_init.log
    fi
    nohup sudo -n $B/pullover > $L/pullover.log 2>&1 &
    wait_dev /dev/pullover || echo "FAIL /dev/pullover did not appear"
    nohup sudo -n env "$@" $B/listener > $L/listener.log 2>&1 &
    nohup sudo -n $B/mic > $L/mic.log 2>&1 &
    wait_dev /dev/mic || echo "FAIL /dev/mic did not appear"
    sleep 2
}

show_prio() {
    for n in mic listener pullover; do
        sudo -n pidin -p $n -F "%a %b %N %U %p"
    done
}
