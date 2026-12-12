# Round 4 build record (io-snd, third counted set)

Prototype, not for real-world use.

How the boot images for the round 4 tests and the third counted set were made, so a log's `# boot image: ifs-po.bin sha256=...` line can be traced to code. Hashes only; no timings (QNX licence 4.6(i)).

## Code

| | commit | tree |
|---|---|---|
| fixed code (third counted set, round 4 green tests) | `4ce1a14fb9bd160663e3f52e80bfa66d2c134855` | `b5dfcf1c9d31b847ecb79889e4353727d0f00f70` |
| first round 4 build (replay capture `r4` only) | `a2b9e13c042ec13af92e8cc602c763d54c3568e9` | `87c9617d45228a236fd97b16bfa4491a1e7d9b60` |
| code the second set ran (red, host tests) | `1ff8158c35dbcd0ca2d971c6d818cef5b52983d4` | `97639339a365c3b07f07c3c88410472d70bda883` |

Each tree was taken with `git archive <commit>` into an empty folder (no working-tree files), and its QNX programs were built in the build container with `make -f Makefile.qnx` (`make` exit 0, warnings as errors).

`git diff a2b9e13 4ce1a14 -- src gate Makefile.qnx config ml tools` changes only comments in `src/common/repeat.h`; mic, tunes, pullctl and listener built from the two archives are the same file for file. `po_snd` (a test tool) changed.

`git diff 1ff8158 cbb37a5 -- src` is empty, so the second set's programs (`evidence/io-snd/round2-build.md`, image `665a2ad6...`) are the red side for anything on the guest.

## Programs in the images (SHA-256)

| program | `4ce1a14` | `a2b9e13` |
|---|---|---|
| mic | `5f02471e64a2a14bfbd55b6fa667cbf6358f744f1295bed332e4678c55993ba2` | same |
| tunes | `6b0bff6d094e7492057187ebe4a07a9d45082fb716148f7070bc5a70ebafd5af` | same |
| pullctl | `3aad6ceeaa7e6c2ef744d968d8fc319ae06ae84e71154f14be39770ff9d46fb6` | same |
| listener | `85ba38d3393f653471df211928a6df86c647e3ae316a9947ac8fcec2c4ad194b` | same |
| po_snd | `142f30f60bf5db73b2a36ededb129cd7a34b0039b726d33128e6238fe25bb91b` | `340e2e15341a610f2c4e7428015f5a1f86f0be214d6c616214d569d28f927b1e` |

tunes, pullctl and listener are the same as in round 2 (`cbb37a5`); mic and po_snd changed.

Two files were not built from the archive and are the same as in round 2:

- `pogate` `0430f2c5af5e2e9c79948410d72cf99c3af037a1785d8ad537c6aea59cc08bd6`, built by `tools/build_gate_qnx.sh` in the lane worktree. `git diff cbb37a5 4ce1a14 -- gate` is empty.
- the virtio sound driver `sndrv-ctrl-virtio_snd.so` `f4ddee01a5af19cee9e034437411efdbfbac50f8fa1dd0d2214d6659cac87b33`, built by `tools/build_vsnd.py`.

## Boot images (SHA-256)

Built with `tools/build_ifs_po.py --gate-port 7373` from each archive (`--sound` where named).

| image | built from | SHA-256 |
|---|---|---|
| sound: round 4 green tests and the third counted set | `4ce1a14` | `5f7021ea3fbdb5bdaf41dd23d8e877b9d007e76cfa34160fa6c65ec2199f809a` |
| no sound card support: round 4 refusal test | `4ce1a14` | `fefd2483808e78a89890c2376459f9d38abe7fe97e18b154789ba12ff5fa5c0a` |
| sound: replay capture `r4` only | `a2b9e13` | `c1413e8e7eca6d35cb1e017394e0888fba5535f7133eeec5681e4a925bdf4ec4` |
| no sound card support, not used for any result | `a2b9e13` | `2963510139e98d45be296ecb283dd9dd22477f30671fe37d9fcd6c12c517ab85` |

`mkifs` output is not reproducible (`evidence/io-snd/round2-build.md`), so an image hash names the file that booted; the programs inside it can be checked by building again.
