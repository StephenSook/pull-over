# Pull Over audio gate

The host sends framed audio over TCP to `pogate`. The gate checks each frame.
The mic process connects to the gate and reads raw PCM.

## Frame format

Each frame has a 24-byte header followed by the PCM payload. All multi-byte
fields use little-endian byte order.

| Byte offset | Field | Size | Rule |
|---|---|---|---|
| 0 | Magic | 4 bytes | ASCII `POGT` |
| 4 | Version | u8 | 1 |
| 5 | Source | u8 | 1 for LIVE, 2 for REPLAY |
| 6 | Flags | u16 | 0 |
| 8 | Sequence | u32 | Add 1 per frame, wrapping to 0 after the maximum |
| 12 | Sample rate | u32 | 16000 |
| 16 | Payload length | u32 | Even byte count from 0 to 4096 |
| 20 | CRC32 | u32 | IEEE CRC-32 of the header and payload, with these four bytes set to zero |

The payload holds signed 16-bit mono samples, least significant byte first.
A TCP read may contain part of a frame or several frames. Source labels describe
the sender's claim. CRC32 checks for damaged bytes.

## Rejection and recovery

- Drop a frame with bad magic, version, source, flags, sample rate, length or CRC.
  Count the reason and log one line. Count a run of skipped bytes as one bad
  magic event. Search for the next magic, including across reads.
- Count a partial frame at disconnect as truncated. Drop it and log one line.
- The first valid frame on each TCP connection sets the sequence. A bad frame
  leaves the last accepted sequence in place.
- A forward jump of 2 through 2147483647 from the last sequence counts as one
  gap. Log the number of missing frames and pass the current frame.
- Drop a repeat, an older sequence or an ambiguous jump of half the sequence
  range. Count it as a sequence rejection and log one line.

The mic and listener detect stalls downstream.

## Run in listen mode

The gate listens for the sender by default. Choose `--listen` or `--connect`.
If you omit both options, the gate listens on `127.0.0.1:7071`.

```sh
cargo run --release --manifest-path gate/Cargo.toml -- --listen 127.0.0.1:7071 --forward-port 7072
```

In a second terminal, send the WAV to the gate.

```sh
python3 host/framed_send.py input.wav --host 127.0.0.1 --port 7071
```

## Run in connect mode on the QNX guest

On the Mac, start a sender that listens on IPv4 loopback and serves one client.

```sh
python3 host/framed_send.py input.wav --serve 7071
```

In the QNX guest, run the gate in `--connect` mode against `10.0.2.2`.
QEMU routes that address to the Mac, so the guest needs no inbound producer port.

```sh
pogate --connect 10.0.2.2:7071 --forward-port 7072
```

After a failed dial or a disconnect, the first retry waits 100 ms. The delay
doubles after each consecutive failure up to 2 seconds. A successful dial
resets the delay. Restart the sender on the same port to send another WAV.

## PCM output and counters

The PCM output always binds to IPv4 loopback. It uses port 7072 by default.
The gate serves one producer and one consumer at a time. Keep both TCP
directions open on the consumer. The raw PCM connection can stay open when
the producer reconnects.

The gate keeps no output queue in user space. If the consumer is absent or its
socket would block, the gate drops the payload and counts the reason. After a
short write, the gate closes that consumer connection and counts the frame as
a partial delivery. TCP may already have sent a prefix. The mic must discard
any incomplete sample at that connection's end.

The gate prints cumulative counters to stderr every 5 seconds. `frames_ok`
counts frames that pass validation. Output drops have their own counters.
`gaps` counts forward jumps. In connect mode, `reconnects` counts retries
scheduled after failed dials or disconnects. It stays at zero in listen mode.

## WAV input and fault options

Use a 16 kHz mono signed 16-bit PCM WAV. A full frame holds 320 samples.
The sender marks WAV audio as REPLAY and starts at sequence 0 in either mode.
`--fast` turns off pacing. Fault options use frame numbers starting at 1.
`--corrupt-every N` flips a CRC bit on each Nth frame. `--gap-at N` skips a
sequence number before frame N. `--garbage-at N` inserts bytes before frame N.
Both languages check the shared frames in `tests/data/gate/`.

## QNX ability drop

After binding the PCM output and any producer listener, the QNX build asks
`procmgr_ability()` to deny and lock its unlocked abilities in both domains,
except io-sock's `network/jailroot`, which it keeps for a non-root user so it
can dial out (`gate/src/qnx_flags.c`). The gate starts serving only if the
call succeeds. The host build logs that it skipped the call.

The QNX build reads the flag values from the installed QNX 8.0 SDK header.
The build script uses the SDK's x86_64 C compiler for that one constant.
QNX guest tests verified the outbound-connect gate after the ability drop,
including a reconnect after the sender was killed and an SLM restart
(`evidence/target/gate-green.log`). They do not establish standalone
listen-mode behaviour on QNX.
