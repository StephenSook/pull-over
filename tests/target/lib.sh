# Shared helpers for the on-target tests (sourced; QNX sh). Never prints secrets.
B=/tmp/po/bin
L=/tmp/po/log
C=/tmp/po/clips
mkdir -p $L

# python3 -c "$DETACH" cmd args: runs cmd in its own session and process group (it forks
# first, because a group leader cannot call setsid). The stack is started this way so that
# a stop signal sent to one of its processes (C3 part 1) is not taken by the serial shell
# as the whole test job stopping.
DETACH='import os, sys; os.fork() and os._exit(0); os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])'

# The pid of our own SLM instance (/dev/slm-po), if one runs.
po_slm_pid() {
    sudo -n pidin -p slm arguments 2>/dev/null | grep "slm-po" | awk '{print $1}'
}

po_stop() {
    # Our SLM first, or it restarts what we stop.
    p=$(po_slm_pid)
    if [ -n "$p" ]; then sudo -n kill $p; sleep 1; fi
    for n in pogate bridge classifier tunes mic listener pullover devb-ahci; do
        sudo -n slay -f -Q $n > /dev/null 2>&1
    done
    sleep 1
}

# As root: under a security policy a process that is not root and has no type cannot look up a
# typed process's path (for example /dev/mic on an image built with --secpol-boot).
wait_dev() {
    i=0
    while [ $i -lt 20 ] && ! sudo -n ls "$1" > /dev/null 2>&1; do sleep 1; i=$((i + 1)); done
    sudo -n ls "$1" > /dev/null 2>&1
}

# po_start [VAR=value ...]: the extra variables go to the listener (for example REFGATE=0).
# po_t <component>: on an image that pushes our policy at boot, "on -T <type>" for that SLM
# component's type in config/secpol/slm-types.txt ("slm" is our SLM instance: the system's
# "system *" type), so a test starts each process in the type the boot image would; empty on
# any other image. Under that policy only "default" may attach a path, so a server started from
# a login shell (type login_t) without it could not serve its path.
po_t() {
    [ -e /proc/boot/secpol-boot ] || return 0
    if [ "$1" = slm ]; then
        ty=$(awk '$1 == "system" && $2 == "*" { print $3 }' /tmp/po/cfg/slm-types.txt)
    else
        ty=$(awk -v c="$1" '$1 == c { print $2 }' /tmp/po/cfg/slm-types.txt)
    fi
    if [ -z "$ty" ]; then
        # No type: start nothing rather than let the process run in the caller's type.
        echo "FAIL po_t: no type for $1 in /tmp/po/cfg/slm-types.txt" >&2
        echo false
        return 1
    fi
    echo "on -T $ty"
}

po_start() {
    # Root makes the shared-memory objects first, as the boot image does.
    if ! sudo -n $(po_t po-shm-init) $B/po_shm_init > $L/shm_init.log 2>&1; then
        echo "FAIL po_shm_init refused:"
        cat $L/shm_init.log
    fi
    nohup sudo -n python3 -c "$DETACH" $(po_t po-pullover) $B/pullover > $L/pullover.log 2>&1 &
    wait_dev /dev/pullover || echo "FAIL /dev/pullover did not appear"
    nohup sudo -n python3 -c "$DETACH" $(po_t po-listener) env "$@" $B/listener > $L/listener.log 2>&1 &
    nohup sudo -n python3 -c "$DETACH" $(po_t po-mic) $B/mic > $L/mic.log 2>&1 &
    wait_dev /dev/mic || echo "FAIL /dev/mic did not appear"
    sleep 2
}

# po_start_tunes [song or dir ...]: the stereo; PO_SINK=host:port streams it to the Mac.
po_start_tunes() {
    nohup sudo -n python3 -c "$DETACH" $(po_t po-tunes) env ${PO_SINK:+PO_SINK=$PO_SINK} $B/tunes "$@" > $L/tunes.log 2>&1 &
    i=0
    while [ $i -lt 10 ] && ! grep -q "tunes pid=" $L/tunes.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
}

# po_start_bridge [--pair-file <path>]: the HTTP state stream on port 8080 (the Mac sees it as 8090).
po_start_bridge() {
    nohup sudo -n python3 -c "$DETACH" $(po_t po-bridge) $B/bridge "$@" > $L/bridge.log 2>&1 &
    i=0
    while [ $i -lt 10 ] && ! grep -q "bridge pid=" $L/bridge.log 2> /dev/null; do sleep 1; i=$((i + 1)); done
}

show_prio() {
    for n in mic listener pullover; do
        sudo -n pidin -p $n -F "%a %b %N %U %p"
    done
}

# need <what> <number> ...: a FAIL line, and status 1, unless every value is a whole number. A
# check that compares counts calls it first, so a reading that did not happen never passes.
need() {
    what=$1
    shift
    for v in "$@"; do
        case $v in '' | *[!0-9]*) echo "FAIL $what: no reading"; return 1 ;; esac
    done
}

# The pid of a running process by name, or nothing.
po_pid() {
    sudo -n pidin -p $1 -F "%a" 2>/dev/null | grep -v pid | head -1 | tr -d ' '
}

# Writes our SLM config for a test to /tmp/po/slm.xml: config/slm/pullover.xml with the
# /proc/boot/ paths of our programs rewritten to $B/. The media disk driver stays the boot
# image's (/proc/boot/devb-ahci); on an image without it, its component is left out.
po_slm_config() {
    sed -e "s#/proc/boot/devb-ahci#@DEVB_AHCI@#" -e "s#/proc/boot/#$B/#g" \
        -e "s#@DEVB_AHCI@#/proc/boot/devb-ahci#" /tmp/po/cfg/pullover.xml > /tmp/po/slm.xml.1
    if [ ! -x /proc/boot/devb-ahci ]; then
        sed '/<SLM:component name="po-media">/,/<\/SLM:component>/d' /tmp/po/slm.xml.1 > /tmp/po/slm.xml.2
    else
        cp /tmp/po/slm.xml.1 /tmp/po/slm.xml.2
    fi
    # On an image that pushes our security policy at boot (tools/build_ifs_po.py --secpol-boot),
    # SLM starts no component without a type: give each the type config/secpol/slm-types.txt
    # names. As in the builder, every component must be named there once; a missing or repeated
    # one, or no output, is a failure, never "default" by omission.
    if [ -e /proc/boot/secpol-boot ]; then
        awk 'FILENAME == ARGV[1] { sub(/#.*/, ""); if (NF == 0 || $1 == "system") next
                                   if (NF != 2 || ($1 in t)) { print "bad row: " $0 > "/dev/stderr"; bad = 1 }
                                   t[$1] = $2; next }
             { print }
             /<SLM:component/ {
                 # The type goes on the line after the opening tag, so the tag must be alone on its line.
                 if ($0 !~ /^[ \t]*<SLM:component name="[^"]+">[ \t]*$/) { print "bad component line: " $0 > "/dev/stderr"; bad = 1; next }
                 match($0, /<SLM:component name="[^"]+">/)
                 n = substr($0, RSTART + 21, RLENGTH - 23)
                 if (!(n in t)) { print "no type for " n > "/dev/stderr"; bad = 1; next }
                 print "    <SLM:type>" t[n] "</SLM:type>"; typed++
             }
             END { if (bad || typed == 0) exit 1 }' /tmp/po/cfg/slm-types.txt /tmp/po/slm.xml.2 > /tmp/po/slm.xml || {
            echo "FAIL could not give our SLM config's components their types (/tmp/po/cfg/slm-types.txt)"
            return 1
        }
    else
        cp /tmp/po/slm.xml.2 /tmp/po/slm.xml
    fi
}

# Starts the stack under our own SLM instance when the config was pushed
# (po_slm_config). Without it, the unsupervised C2 start: nothing restarts a process that dies.
po_start_supervised() {
    if [ -f /tmp/po/cfg/pullover.xml ]; then
        po_slm_config || return 1
        nohup sudo -n python3 -c "$DETACH" $(po_t slm) /proc/boot/slm -v -n /dev/slm-po /tmp/po/slm.xml > $L/slm.log 2>&1 &
        wait_dev /dev/mic || echo "FAIL /dev/mic did not appear under SLM"
        sleep 2
        echo "started under our SLM instance /dev/slm-po"
    else
        echo "no SLM config pushed: unsupervised start (the C2 start)"
        po_start
    fi
}
