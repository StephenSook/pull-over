# The stereo killed while its own song hides a siren (2026-12-14)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG on a Mac. Recorded sound only. Counts and states only.

`tests/target/stereo_kill.py` runs two cases of the counted build 3 set once: `c2` (the stereo's song alone), then `r2` (the stereo killed while SIREN is up). It uses the same guest script, the same two clips (pinned by hash) and the same scoring as [`../prereg-2026-12-11-ml2/software/`](../prereg-2026-12-11-ml2/software/README.md), where `r2` held in 10 of 10 runs with the stereo filter on. These runs are extra. They are not part of that count.

What it checks, in order: the song alone raises nothing while it is watched. SIREN comes up within 8 blocks of the siren's onset, with source MIXED. The stereo is killed at that SIREN and its pid is gone. The reference shows LOST, and SIREN stays up to the clip's last block.

The song stops with the stereo, so after the kill the microphone holds the siren alone.

| Log | Result |
|---|---|
| `stereo_kill-boot1.log` | PASS |
| `stereo_kill-boot2.log` | PASS |
| `stereo_kill-boot3.log` | PASS |
| `stereo_kill-red.log` | FAIL, as it must: silence played in place of the siren, so no SIREN came up and the stereo was not killed |

Each boot had a new overlay disk and an image built from 52240bf (SHA-256 in each header). `doctor-boot*.log` is the check of the stack the image started, on the same boots. The red run was on the first boot.

Run it yourself with step 6 of the main README.
