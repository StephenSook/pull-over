# The stereo killed while its own song hides a siren (2026-12-14)

Prototype, not for real-world use. QNX 8.0 in QEMU under TCG on a Mac. Recorded sound only. Counts and states only.

`tests/target/stereo_kill.py` runs two cases of the counted build 3 set once: `c2` (the stereo's song alone), then `r2` (the stereo killed while SIREN is up). It uses the same guest script and the same two clips (pinned by hash) as [`../prereg-2026-12-11-ml2/software/`](../prereg-2026-12-11-ml2/software/README.md), where `r2` held in 10 of 10 runs with the stereo filter on. It scores them with the counted set's code and then asks for more. These runs are extra. They are not part of that count.

What it checks, in order:

- The song alone, watched for longer than its 625 blocks, raises nothing.
- SIREN comes up within 8 blocks of the siren's onset, with source MIXED.
- The stereo is killed at that SIREN and its pid is gone.
- The state is read with the reference LOST after the kill.
- The warning never drops, and the clip's last block is judged SIREN.

The song stops with the stereo, so after the kill the microphone holds the siren alone.

| Image | Log | Result |
|---|---|---|
| final, built from 7192b21 | `stereo_kill-final-boot1.log`, `-final-boot2.log`, `-final-boot3.log` | PASS on 3 of 3 fresh boots |
| final | `stereo_kill-final-red.log` | FAIL, as it must: silence played in place of the siren, so no SIREN came up and the stereo was not killed |
| earlier, built from 52240bf | `stereo_kill-boot1.log`, `-boot2.log`, `-boot3.log` | PASS on 3 of 3 fresh boots |
| earlier | `stereo_kill-red.log` | FAIL, as it must |

Each boot had a new overlay disk. The image's SHA-256 is in each header. `doctor-boot*.log` and `doctor-final-boot1.log` check the stack the image started. Each red run was on the first boot of its image.

The four logs from the earlier image were written by a less strict version of the script. Those logs are unchanged. I scored them again with the version that wrote the final ones, and the results are the same. Anyone can do that without QNX:

```sh
python3 -I tests/target/stereo_kill.py rescore evidence/stereo-kill-20261214/stereo_kill-*boot*.log
python3 -I tests/target/stereo_kill.py rescore evidence/stereo-kill-20261214/stereo_kill-*red.log
```

The first command exits 0 and the second exits 1. To make a new run, follow step 6 of the main README.
