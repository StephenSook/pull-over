# Pull Over priorities on QNX

Prototype, not for real-world use.

Every number below is in `src/common/priorities.h`. Each process sets `SCHED_FIFO` itself at start, because SLM starts children round-robin (spike S0, item 7).

The warning path runs above 63. On QNX an ordinary user may take any priority up to 63 (the unprivileged maximum), and with the warning path at 59 to 61, four ordinary-user threads spinning at 63 (one per CPU of the guest) starved it, and the load test (`tests/target/prio_busy.sh`) failed (`evidence/target/prio_busy-red.log`). At 70, 69 and 68 it passes (`prio_busy-green.log`; the counts are in the logs). Each of `mic`, `listener` and `pullover` sets its priority while still root, then keeps the PRIORITY ability only for priorities 1 to its own ceiling, locked (`drop_privileges` in `src/qnx/ability.cpp`): 70 for `mic`, 69 for `listener`, and 68 for `pullover`, whose fixed-priority channel keeps it at its own 68 whoever sends to it. On a plain channel (FLAT, flag-only) inheritance could raise `pullover` to the listener's 69, and QNX counts a boost above 63 as a use of that ability, so there it keeps up to 69. Root is denied it. Every other process has PRIORITY denied and locked.

| Process (thread) | Priority | Policy | Why this level |
|---|---|---|---|
| `mic` (main) | 70 | FIFO | Takes each 64 ms block on its timer before anything else can delay it. |
| `listener` | 69 | FIFO | Decides the warning from each block. Below `mic` so it never starves its own input. |
| `pullover` | 68 | FIFO | Holds the state the screens read. Never above the decider. |
| `mic` (network reader) | 40 | FIFO | Fills the jitter buffer for the TCP microphone feed (spike S1 fail path). Only copies bytes. |
| `mic` (WAV loader) | 15 | FIFO | Reads a replay clip and allocates its buffer, so the thread that takes the timer pulses never waits on a file or the allocator. The clip is swapped in on the next tick. |
| `bridge` | 35 | FIFO | HTTP state stream to the dash and phones. Never on the warning path. |
| `floodgen` | 30 | FIFO | The fixed CPU load in the PREREG runs. |
| `classifier` | 20 | FIFO | The AI helper. It can lower the raise threshold, never decide. |
| `tunes` | 12 | FIFO | The stereo. Allowed to starve, stall or die. |
| `tunes` (PCM sender) | 11 | FIFO | Sends the stereo's output to the Mac (S1 fail path). |

`PULLOVER_FLAT=1` (PREREG condition FLAT) puts every process at priority 10 and removes the fixed-priority flag. `PULLOVER_NOFIXED=1` (PREREG flag-only) keeps the designed priorities and removes only the flag.

## Why the listener's channel has `_NTO_CHF_FIXED_PRIORITY`

The channel is the listener's own (`make_channel` in `src/listener/main.cpp`, named `po_listener`), and the listener runs at 69. Its senders are the classifier (20, a hint by `MsgSend`, which waits for the reply), the listener's own 64 ms timer and procmgr's death notices (pulses at 69), and `mic` (70, one pulse per block). The usual trap with this flag is a low-priority server with a high-priority client that waits for it: the flag stops the server from being raised, and the client waits on low-priority work. Here the receiver is above the only sender that waits for it, so inheritance could only lower the listener, and the flag prevents that.

One sender is above the receiver: `mic` at 70. It sends pulses only, and `MsgSendPulse` never waits for the listener, so the listener running at its own 69 cannot hold `mic` back. Each block is in the shared-memory ring before its pulse is sent, and each pulse makes the listener read every block it has not judged yet, so a late pulse delays blocks but drops none while they are still in the ring.

On a plain QNX channel, the receiving thread runs at the sender's priority while it handles a message or pulse. That is priority inheritance, and it is usually what you want for a server.

The listener is not a server for low-priority work. The classifier (priority 20) sends it hints. On a plain channel, the listener's only thread would drop to 20 while it handles a hint. Then the stereo (12) is still below it, but the bridge (35) and the load generator (30) are above it. A block that arrives at that moment would wait behind work that does not matter for safety.

With `_NTO_CHF_FIXED_PRIORITY`, the listener handles every message and pulse at its own 69, whoever sends it. A low-priority sender can never drag the decision down. Spike S0 probe 1 showed this on the guest: on a fixed-priority channel the handler stayed at its own priority for messages and pulses from a higher or lower sender; on a plain channel it ran at the sender's.

The same channel also has:

- `_NTO_CHF_DISCONNECT`: when the classifier exits or crashes, the listener gets a pulse, shows `ai: OFFLINE` and keeps warning without it.
It does not have `_NTO_CHF_UNBLOCK`. With that flag, QNX keeps a client that is waiting for a reply blocked when its time limit passes and sends the server a pulse instead (QNX 8.0 `ChannelCreate()`), so a stopped listener would hold the classifier past its 20 ms bound. Without it the kernel releases the classifier when the bound passes. That is safe because the listener receives on one thread and replies to each message before it receives the next (`make_dispatch` in `src/qnx/qnx.hpp` explains why).

## Where priority inheritance is kept on purpose

`/dev/mic` is a resource manager on a plain channel. `/dev/pullover`'s channel has `_NTO_CHF_FIXED_PRIORITY` (off under FLAT and `PULLOVER_NOFIXED=1`), so `pullover` handles every request at its own 68: a read from the bridge at 35 cannot lower the thread that holds the state, and the listener's update at 69 is handled at 68, just below the decider. So `pullover` keeps the PRIORITY ability only up to 68. Before this change its thread took the priority of each message (captures at `35f` idle in `evidence/target/doctor-gate-boot.log`); `prio_busy-plainchannel.log` measured reads during the load on that plain channel and found them live (10 of 10), so the change was not needed to pass that test.

## Who runs as whom

| Process | uid | Why |
|---|---|---|
| `mic`, `listener` | 1001 (warning path) | Only this uid and root may send state updates to `/dev/pullover` (checked by `pullover`; group 1000 may open it for writing, for the bridge's side requests). `mic` and `listener` share it because a pulse across uids is refused (spike S0 probe 1). |
| `pullover` | 1002 | Holds the state; shares a uid with nobody. |
| `bridge`, `classifier`, `tunes` | 1000 | Ordinary user. They can read the state and the microphone ring, never write the state. |

`mic`, `listener` and `pullover` start as root only to attach their paths, then drop to these uids and lock their dangerous abilities (checked by effect in each start log).

`po_shm_init` runs first, as root, and makes the shared-memory objects (`/po_dir`, `/po_mic`, `/po_ref`) owned by root with mode 0644. Writers open them before dropping root. `/dev/pullover` accepts state updates only from the pid that the root-written `/po_dir` names; with none, the state stays INCONCLUSIVE.

## Checked against `pidin`

`pidin` must run as root to see other users' processes (S0 item 8). The capture is in `evidence/target/prio_busy-green.log` (commit 6bbe2a7, boot image 77ac0c38), from `sudo -n pidin -p <name> -F "%a %b %N %U %p"`:

```
   94228   1 mic                      1001  70f
   94228   2 mic                      1001  40f
   94227   1 listener                 1001  69f
   94226   1 pullover                 1002  68f
```

`mic` main 70, `mic` network reader 40, `listener` 69, `pullover` 68. The earlier priorities (61, 60, 59) are in `evidence/target/c2_replay.log` (commit 9a881c7).
