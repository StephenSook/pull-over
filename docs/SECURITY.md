# Security notes: the QNX warning path

Prototype, not for real-world use. This page lists what protects the warning path on the QNX side, the test that shows each protection, and the limits we know about and accept.

## Protections

| What | How | Test (evidence/target/) |
|---|---|---|
| Only the real listener can change the state | `/dev/pullover` is owned by uid 1001, mode 0644. `pullover` accepts updates only from the pid that `/po_dir` names as the listener. With no trusted `/po_dir` it accepts none and stays INCONCLUSIVE. | `forge-*.log` |
| Nobody can plant the shared memory | `po_shm_init` runs first, as root, and makes `/po_dir`, `/po_mic` and `/po_ref` with O_EXCL, owned by root, mode 0644. An object with another owner, or writable by group or others, is refused with an ALERT and left in place, never replaced. | `forge_dir-*.log` |
| Only the real classifier can send hints | The classifier publishes its pid and a generation in `/po_dir` while still root, unmaps it, then drops to uid 1000. The listener accepts hello only from that pid with that generation, one classifier at a time. Hints count only from the bound connection, only when fresh, at most four a second. When procmgr reports the classifier dead and `kill(pid, 0)` confirms the pid is gone (ESRCH), the listener clears its entry with a compare-exchange; a death pulse for a live classifier changes nothing. | `squat-*.log`, `po_slot-host-*.log`, `classifier-*.log` |
| A hint cannot raise a warning by itself | `core::step` uses a hint only while the DSP itself sees a siren candidate on the residual, and only to raise sooner. | `tests/host/test_fusion.cpp` |
| A stopped process cannot hold the warning path | Every call from the warning path is bounded (TimerTimeout for one kernel call; a repeating thread signal for open and name_open). `pullover`'s channel has no `_NTO_CHF_UNBLOCK`, which is safe because it receives on one thread and replies before it receives again. | `deadline-*.log`, `c3-*.log` |
| A web page cannot change the pull-over side | The bridge (port 8080, seen on the Mac as 127.0.0.1:8090) serves the state to anyone, but a settings request carrying a browser `Origin` that is not in `PO_BRIDGE_ORIGINS` gets 403, and so does its preflight. Settings are requests: `pullover` refuses them while a warning is up. The bridge reads `/dev/pullover` with a bounded call and drops any client it would have to wait for. | `c5-*.log` |

## Known limits

1. **uid 1001 is inside the trust boundary.** `mic` and `listener` share it because a pulse across uids is refused (spike S0). The listener keeps a writable `/po_dir` mapping after it drops root, so a compromised listener could rewrite any entry. Only those two processes run as 1001.
2. **Pids can be reused.** `/po_dir` names processes by pid. For the listener entry, a process that reused a dead listener's pid would also need uid 1001 to open `/dev/pullover` for writing. The classifier entry is cleared when the classifier dies while a listener runs; if it dies while no listener runs, the entry stays until the next classifier start or the next boot (`po_shm_init` clears it).
3. **The classifier generation is not a secret.** `/po_dir` is readable by everyone because `mic` and `pullover` read it. The generation stops a stale or accidental binding. It does not stop a process that both reuses the classifier's pid and reads the generation; the clear on death is what closes that window while the listener runs.
4. **Root is trusted.** Any root process can publish itself in `/po_dir`.
5. **The listener's death watch is best effort.** If it cannot register, the listener logs an error and keeps going: the warning path does not depend on the classifier, and hello still needs the pid and the generation.
6. **Death pulses are not checked for their sender.** A uid-1001 or root process can still send the listener a death pulse (other uids get EPERM: `squat-green.log`). The listener does not trust it: it clears the classifier's entry only after `kill(pid, 0)` fails with ESRCH, and drops a report it cannot confirm within about 2 s. A forged pulse therefore costs a log line, not the AI hint. Filtering by the pulse's sender connection is not done, because which connection a procmgr death pulse arrives on was not measured.
