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
