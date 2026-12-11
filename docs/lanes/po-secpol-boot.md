# Lane PO-Q2 follow-up: the security policy in force from boot

Prototype, not for real-world use. Runs on QNX 8.0 in QEMU under TCG on a Mac, guest po-b
(2 vCPUs, 2 GB; its gate dials Mac port 7272, never 7071). Counts and states of our own software
only; no timing of QNX or its parts. Evidence: `evidence/po-secboot/` (its README lists every log).

## What is new

- `tools/build_ifs_po.py --secpol-boot`:
  - adds `secpolpush` to the boot script, just before the system's SLM starts (as QNX's
    `mkqnximage --secpol` does), so the policy is in force before any SLM component runs;
  - starts the system's SLM itself through `on -T default`, and gives every SLM component a type
    from `config/secpol/slm-types.txt`. The system's own components (`slm.cfg`, 23 components,
    plus our `po-slm`) start in `default`, except the login sessions (`console`, `ssh`, `qconn`),
    which start in `login_t`. In our SLM config, `po-listener`, `po-mic`, `po-classifier` and
    `po-tunes` start in their own types and the rest in `default`. With a policy in force, SLM
    starts no component without a type, and the builder refuses a map that leaves one out;
  - puts a marker, `/proc/boot/secpol-boot`, in the image for the test harness.
  Without the flag the image is built as before: the policy file is in it, nothing pushes it.
- `config/secpol/pullover.policy`: a process started in a type gets abilities only from the
  policy, so `default` and `login_t` get what QNX gives a process with no policy: every static
  ability and the listed custom abilities as root, with `unlock` (a process may change its own
  abilities, as drivers that drop to their own user do), and as non-root the abilities QNX does
  not count as privileged plus `network/jailroot` (io-sock's sockets for non-root processes).
  Only `default` may attach a path or make a link (rules that cover `/` itself and the plain
  form of every file-type prefix). Login sessions and what they start run in `login_t`, which
  has no attach rule: in QNX's policy language an attach rule for a type also gives that type the
  pathspace ability as non-root, so with logins in `default` an ordinary user could register any
  path, which with no policy needs root. No connect rule names `default` or `login_t` (see step 7
  below).
- `tests/target/lib.sh`: on an image with the marker, a test's own SLM copy gets the same types
  (from `/tmp/po/cfg/slm-types.txt`, pushed by `tests/target/run.py`), a process a test starts
  from its shell gets its boot type through `on -T` (`po_t`), and `wait_dev` looks paths up as
  root.
- `tests/target/po_attach.cpp`: tries to attach a path and prints whether it was refused.

## How it got there (each found on the guest)

1. Policy pushed first, system components untyped: SLM refused every component ("No secpol type
   specified ... Security type invalid"); the guest never got a console.
2. System components typed `default`, no ability rules for it: a process started in a type is
   fully controlled by the policy, so `default` had no abilities; pci-server died, our SLM could
   not start its components ("Operation not permitted").
3. All abilities as root for `default`: pullover and devb-eide still failed, because both change
   their own abilities before they drop root; `unlock` fixed that.
4. devb-eide could not attach its mounter: `PATH_ATTACH ... status:NO_RULE path:mount:/` in the
   kernel trace (devb-ahci started in `default` at run time showed it); the rule set needed the
   plain `mount:/`, not only `mount+:/...`.
5. dumper died: it needs the `dumper` ability, which QNX's ability list does not name; the gate
   (user 1000) died: `network/jailroot` as non-root.
6. A second-model review (Codex) asked whether the attach rules for `default` widened what a
   user may do. Measured on the guest with the policy in force: the login user (uid 1000, not
   root) attached `/dev/po_attach_probe` and `/dev/pullover_squat` (`result=ok`), and
   `secpol -f ability -a pathspace` listed `default: PATHSPACE allow root non-root`. With no
   policy that needs root. First fix tried: services in a new type `sys_t` with the attach rules,
   logins left in `default`. The system's SLM (started by the boot script, no type, so
   `default`) could not register: `slm: slm_resmgr_init: unable to register server: Permission
   denied`; started through `on -T sys_t` it booted.
7. That image booted to a login, but mic never served `/dev/mic`: `ls: /dev/mic: Operation not
   permitted` as root, and our SLM's waitfor on it timed out. What changed was the connect rules
   that `sys_t` needed (`allow default sys_t : channel connect` and the like); our reading is that
   a connect rule narrows a type's `channel_connect` to the types it names, so root in `default`
   and `sys_t` lost its reach to the typed channels. Fix kept: services stay in `default` (a
   channel of that type needs no connect rule), logins move to a new type `login_t` with no attach
   rule and no connect rule.
8. A second Codex round on that fix found five test and builder gaps (an attach refusal accepted
   on any error, a login session that could silently fall back to `default`, `po_t` starting a
   process in the caller's type when a mapping was missing, a parse that could type the wrong
   component, an image check that could not see `on -T`); all five are fixed. Reading the red
   log then showed the policy check itself passing on `policy id:0`: its pattern matched the
   letters of "policy". It now needs a non-zero id.

## Results

Evidence: `evidence/po-secboot/` (its README lists every log). Green image SHA-256
`ebe7711783f3...`, red image (the same build without `--secpol-boot`) `a5dc3b4401ea...`.

| Pass condition | Green (policy from boot) | Red (no policy) |
|---|---|---|
| Policy in force from the start | `---> Loading the Pull Over security policy` before `Startup complete` on the serial console; `secpol -Q`: id `f802618f` | no such line; `policy id:0` |
| Every SLM component typed | our four in their types, sshd and qconn in `login_t`, devb-eide in `default`; all 21 named processes (system services and our stack) running | our four untyped; FAIL |
| LISTENING and SIREN on a clip | LISTENING on a recorded song; SIREN, pattern `wail`, `replay verdict expect=SIREN final=SIREN rc=0` | also reached (the stack works with no policy) |
| The stereo's connect to the listener refused | refused (EPERM) in `po_tunes_t`, the AI check's type let through, `DENY as non-root` for that pid in the kernel trace | `on: Not supported`; FAIL |
| A login user cannot attach a path | uid 1000: refused, EPERM; control (root in `default`): attaches | uid 1000: refused, EPERM (the no-policy behaviour the green run keeps) |
| Root-only tools through sudo | `sudo pidin`, `sudo slog2info`, `sudo pullctl doctor` pass | pass |

`pullctl doctor` behaviour: with sudo it passes on both images. Without sudo it exits 1 under the
boot policy, because the login user (not root, type `login_t`) cannot reach mic's channel, so
its `/dev/mic` check fails; on the red image it exits 0. The same holds for any process a login
user starts without sudo that talks to the listener or mic directly.

The PO-Q2 tests also pass on the green image with the policy in force from boot:
`po_q2_tunes_repair`, `po_q2_media` (boot), `po_q2_noroot` and `c3`, each rc 0.

## What this does not do

- It is not a hardening of the system's own services: they all run in `default`, which the
  policy gives what they had with no policy, attach rights for any path included (as non-root
  too). The login sessions are the only part of the system it narrows. A per-service policy
  (QNX's `secpolgenerate` route, a type and rules for each service) was not built in this time
  box.
- Root in `login_t` may not attach a path either (EACCES, printed in the green log): a server a
  user starts by hand needs `sudo on -T default` (the test harness does that, `po_t`). Tests
  other than the ones above that start servers from a shell without it (the bridge and
  classifier tests, for example) were not run on this image.
- Seen and left: slogger2 (user 21) is refused `xprocess_query` for user-1000 clients
  (`DENY as non-root`); our processes' logs still arrive (`slog2info` shows them).
- `pullctl doctor` without sudo fails one check under the policy (above); with sudo it passes.
- The default image build is unchanged; `--secpol-boot` is opt-in, so other lanes' guests are not
  affected until an image is built with it.
