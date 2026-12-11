# Lane PO-Q2 evidence: QNX depth

Prototype, not for real-world use. Every run here is on QNX 8.0 in QEMU under TCG on a Mac (guest
po-b: 2 vCPUs, 2 GB, an IDE system disk and an AHCI media disk). All sound is recorded clips, our
own songs (made with Suno) and a 440 Hz test tone. Counts, states and levels of our own software
only: no timing of QNX or of its parts (QNX licence 4.6(i)). Raw kernel traces stay in the guest.

Each `.log` is one run of `tests/target/<test>.sh`, written by `tests/target/run.py run <test>
--dir po-q2`. Its header names the commit, whether the code under test was committed, the QEMU
command and the SHA-256 of the boot image. A `-red` log is the run that must fail: the same test
against the older build or a mutant, as each test's header says. `boot-image.log` is the build of
the boot image the green runs booted (`tools/build_ifs_po.py`), with its file list and SHA-256.

| Test | Green | Red | What the red run changes |
|---|---|---|---|
| `po_q2_media.sh` (media disk driver killed) | `po_q2_media-boot.log`, `po_q2_media-stream.log` | `po_q2_media-red.log` | tunes loads its songs whole (the old mode), so killing the media driver does not stop the music |
| `po_q2_noroot.sh` (system disk driver killed) | `po_q2_noroot.log` | `po_q2_noroot-red.log` | the boot image from git main (libc++ only on the system disk) |
| `po_q2_secpol.sh` (security policy) | `po_q2_secpol.log` | `po_q2_secpol-red.log` | no policy pushed |
| `po_q2_trace.sh` (our events in the kernel trace) | `po_q2_trace.log` | `po_q2_trace-red.log` | the programs from git main, which send no trace events |
| `po_q2_tunes_repair.sh` (SLM repairs the stereo) | `po_q2_tunes_repair.log` | `po_q2_tunes_repair-red.log` | the boot image from git main (the stereo not repaired) |
| `po_q2_duck.sh` (the stereo turns down during a warning) | `po_q2_duck.log` | `po_q2_duck-red.log` | a tunes built with no duck (`make -f Makefile.qnx build-qnx/po/tunes_noduck`) |

The green runs booted this lane's image (`boot-image.log`, SHA-256 9bb32d19...); the red runs
that use the git main image booted SHA-256 8c61f260... (both full values in each log's header).
A red log's header names this branch's commit (the scripts that ran), not the build under test:
the build is the boot image whose SHA-256 the header gives, or the bin dir the script names.
"git main" is commit ba511b4; its code under test (src, config, tests/target, the image recipe,
the gate) is the same as at this branch's base, 9d98387. Its boot image was built from a copy of
ba511b4 whose only change was the audio gate's Mac port (7272 instead of 7071), so this guest
never took another guest's sender; the gate is not part of these tests.
