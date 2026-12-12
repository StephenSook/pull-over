# Round 2 build record (io-snd, second counted set)

Prototype, not for real-world use.

How the boot images for the round 2 tests and the second counted set were made, so a log's `# boot image: ifs-po.bin sha256=...` line can be traced to code. Hashes only; no timings (QNX licence 4.6(i)).

## Code

| | commit | tree |
|---|---|---|
| fixed code (green, second counted set) | `cbb37a5a1d8e38b4c170f686f77cad4c415cdaa0` | `6426cac59b830ed9a8f6abeb294e482a15c0e5eb` |
| code the first set ran (red) | `fc2a4f1cf3cd4f17d5ab9ebd2e1f5eece5d4d447` | `1fb3874423b67bdf4a5eef86ad761bb7a2cba156` |

Each tree was taken with `git archive <commit>` into an empty folder (no working-tree files), and its QNX programs were built in the build container with `make -f Makefile.qnx`.

`git diff 726bbd2 cbb37a5 -- src gate Makefile.qnx config ml` is empty: between the two commits only tools, tests and docs changed. The programs built from `cbb37a5` have the same SHA-256 as the ones built from a separate archive of `726bbd2`, file for file, so the compiled programs are reproducible.

## Programs in the images (SHA-256)

| program | fixed (`cbb37a5`) | first set's code (`fc2a4f1`) |
|---|---|---|
| mic | `20fc363371a1d06a9e060408d5691081da087095edb44f278fd0386710e6cacc` | `1e53f2c988f9e49769419310b70366be3f3d360dfc0038c6f91e65480fd8efbf` |
| tunes | `6b0bff6d094e7492057187ebe4a07a9d45082fb716148f7070bc5a70ebafd5af` | `889f918795d2b63de50dfb0ba68b462f68dd4df01cf6757ea03bb83985e0b4bb` |
| pullctl | `3aad6ceeaa7e6c2ef744d968d8fc319ae06ae84e71154f14be39770ff9d46fb6` | `404a3b2f534ab3245ffa0c7aebd14102a0f211334fa14c42310dc2149f155521` |
| listener | `85ba38d3393f653471df211928a6df86c647e3ae316a9947ac8fcec2c4ad194b` | `789b638a13f3992c7bb043d1333df396d80622a6e3265b9ec9a5835ea2ed2abd` |
| po_snd | `c9f0462bafc30e7b7c9377e67b4355776d1f573fabad3188094b2f0149962682` | `c80aeae56f3d413b1f7bc70d3671b8c3b0c073736b9776a4cc83ff3556596397` |

Two files were not built from the archive and are the same in every image below:

- `pogate` `0430f2c5af5e2e9c79948410d72cf99c3af037a1785d8ad537c6aea59cc08bd6`, built by `tools/build_gate_qnx.sh` in the lane worktree. `git diff fc2a4f1 cbb37a5 -- gate` is empty.
- the virtio sound driver `sndrv-ctrl-virtio_snd.so` `f4ddee01a5af19cee9e034437411efdbfbac50f8fa1dd0d2214d6659cac87b33`, built by `tools/build_vsnd.py` (pinned upstream commit plus our one change).

## Boot images (SHA-256)

All three were built with `tools/build_ifs_po.py` from commit `cbb37a5` (`--gate-port 7373`), so all three carry the media driver MSI change of that commit. The red image is the first set's programs with that image builder: it differs from the green image in our programs only.

| image | built from | SHA-256 |
|---|---|---|
| green, sound (`--sound`): round 2 green tests and the second counted set | `cbb37a5` | `665a2ad6dcdab03fbe35fa1a425b91c5aa327b5a11713409c90cc602b6b99d29` |
| green, no sound card support | `cbb37a5` | `5f1432ce4b7fc5207c60f96733a5c8a4ae31cf6ee3ca9d69bd3f3d1b3b66e173` |
| red, sound (`--sound`): round 2 red tests | `fc2a4f1` programs, `cbb37a5` image builder | `0a0c6451ea12d6fba92f8b724c8619e650af53bdc7835d376a2995e795513152` |

`mkifs` output is not reproducible: two image builds of one `726bbd2` archive gave `84e57d996a9bac4a482f067cac124e6d25b59b3149dd94c542dd699649fa4d2d` and `433ca46666a3741375f8f2a459158892ae622f8bc7e7a188cd883c9f60890f17`. So an image hash names the file that booted; it cannot be checked by building again. The programs inside it can be (above).

Images built earlier in round 2 and not used for any result: `84e57d99...` (`726bbd2`, sound) and `a0e67fbb62a311a625e94f6c5b2c572120d4e0987d27884e704e30073c7c0181` (`fc2a4f1`, sound), both without the media MSI change; their media disk reads hung (see the fourth amendment).

The earlier claim that a rebuilt image was byte-identical (`dc31d737`) is withdrawn in `docs/lanes/po-snd.md`.
