# Lane PO-Q2 follow-up evidence: the security policy in force from boot

Prototype, not for real-world use. Every run here is on QNX 8.0 in QEMU under TCG on a Mac (guest
po-b: 2 vCPUs, 2 GB; its gate dials Mac port 7272). All sound is recorded clips and our own songs.
Counts and states of our own software only: no timing of QNX or of its parts (QNX licence 4.6(i)).
Raw kernel traces stay in the guest.

Each `.log` is one run of `tests/target/<test>.sh`, written by `tests/target/run.py run <test>
--dir po-secboot`. Its header names the commit, whether the code under test was committed, the
QEMU command and the SHA-256 of the boot image.

## The images

| File | Image | SHA-256 (start) |
|---|---|---|
| `boot-image.log` | green: `tools/build_ifs_po.py --gate-port 7272 --secpol-boot` | `ebe7711783f3` |
| `boot-image-red.log` | red: the same command without `--secpol-boot` | `a5dc3b4401ea` |

Both were built at commit a9a9493 from a clean tree. The later commit 3099137 changes only
`tests/target/po_q2_secboot.sh`, which is not in either image, and 993f275 changes only comments
(the compiled policy is byte-identical). `serial-boot-start.txt` holds the
first serial-console lines of a cold boot of each: only the green one prints
`---> Loading the Pull Over security policy` before `Startup complete`.

## The test and its red run

| Test | Green | Red |
|---|---|---|
| `po_q2_secboot.sh` (the policy in force from boot), commit 3099137 | `po_q2_secboot.log`: rc 0, 31 PASS | `po_q2_secboot-red.log`: rc 1, 12 FAIL |

Each ran right after a cold boot of its image, on the stack the boot image started; the test pushes
no policy. What the green run shows:

- `secpol -Q` reports policy id `f802618f`; the red image reports `policy id:0`.
- Our SLM started the listener, mic, the AI check and the stereo from `/proc/boot` in their own
  types. The test's own login shell, `sshd` and `qconn` run in `login_t`; `devb-eide` runs in
  `default` (pidin prints it as `-`). Every named system service and our whole stack are running.
- The warning path: LISTENING on a recorded song (polled up to 15 s), then SIREN with the `wail`
  pattern on a recorded siren (`replay verdict expect=SIREN final=SIREN rc=0`).
- `po_secpol` as user 1000 reaches the listener in the AI check's type and is refused in the
  stereo's type, and the kernel trace has `SEC :ABLE ... (CHANNEL_CONNECT) ... DENY as non-root`
  for that pid.
- `po_attach` as the login user (uid and euid 1000) is refused with EPERM; the same probe attaches
  as root started in `default` (the control). As root in `login_t` it is refused with EACCES
  (printed, not checked). In the red run the login user's attach is refused with EPERM too: with
  no policy that needs root, and that is what the green run keeps.
- `sudo pidin`, `sudo slog2info` and `sudo pullctl doctor` work.

The one line starting `FAIL` in the green log is not a test check: it is `pullctl doctor`'s own
output, run without sudo under the heading "pullctl doctor without sudo (printed, not checked)".
Under the policy, a process that is not root and not in a type with a connect rule cannot reach
mic's channel, so doctor's `/dev/mic` check fails and it exits 1; with sudo it passes. In the red
run the same command exits 0.

## The earlier tests on the green image

These are the PO-Q2 tests run again with the policy in force from boot (green image, commit
a9a9493, code under test clean), each rc 0. They show the stack still works under the policy; the
red runs that make them meaningful are the PO-Q2 ones in `evidence/po-q2/` and, for c3,
`evidence/target/`.

| Log | What it shows under the boot policy |
|---|---|
| `po_q2_tunes_repair.log` | SLM repairs a killed stereo; the warning path keeps its pids |
| `po_q2_media-boot.log` | the media disk driver started by our SLM in `default`, killed and restarted; the music stops and comes back |
| `po_q2_noroot.log` | the system disk gone; SLM starts a new listener, which reaches LISTENING and raises SIREN |
| `c3.log` | pullover stopped (HELD), the listener killed (RESTARTING, then LISTENING), no audio (NO_SOUND) |

`c3.log` ran after a second cold boot of the green image.
