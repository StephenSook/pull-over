# Lane FILM-PO: the PO-T5 film take (stereo killed during a warning)

Branch `lane/film-po`, from `origin/main` at `8eb8864`. Prototype, not for real-world use.

PO-T5 is the film's spine take in which the stereo is killed while the dash shows a siren
warning. Before this lane no harness recorded it. Now `tests/target/film_take_po.py po-t5`
records it the same way as `po-t1`: the dash as lossless 2x frames with every time figure
replaced by "timing hidden", and the console pane as a real terminal recording.

## What changed

| File | Change |
| --- | --- |
| `tests/target/po_film_steps.py` | New `po-t5` steps: counted case r2's commands (`tests/target/prereg2_run.sh`, case r2) on the boot image's own stereo, SLM instance and songs. New step kind `stream`: each command is shown as its own `$` line, the commands run as one guest line (so `$b` and the background replay carry over), and each output line is printed as the console prints it. `join()` puts no `;` after a command sent to the background. |
| `tools/guest.py` | `run()` takes an optional `on_line` callback, called with each complete output line as it arrives. `new_lines()` picks those lines out of the console text. Without `on_line` nothing changes. |
| `tests/target/film_take_po.py` | `po-t5` added to the takes and the dash takes. `take.json` names the clip the take really plays (`siren-long.wav` for `po-t5`; `under-music.wav` for the others, as before). |

## Run it (Monday, on the merged build)

1. Build and boot the final image on guest `po` as the README's build section says
   (`build_ifs_po.py`, `build_media_po.py --songs-dir <own-music>`, the launcher
   `tools/qemu/run-po.sh`). Then `python3 -I tests/target/run.py push`.
2. Push the counted clip and the cut helper (they are not in `run.py push`):

```sh
python3 -I tools/guest.py run -- "mkdir -p /tmp/po/prereg2 /tmp/po/tests"
python3 -I tools/guest.py push .private/prereg2/siren-long.wav /tmp/po/prereg2/siren-long.wav
python3 -I tools/guest.py push tests/target/prereg2_cut.py /tmp/po/tests/prereg2_cut.py
```

   The clip's SHA-256 must match `tests/target/prereg2_clips.sha256` (`b6321c7f...`).
3. Build the dash (`npx vite build --config dash/vite.config.ts` in `web/`) and record:

```sh
<venv>/bin/python -I tests/target/film_take_po.py po-t5 web/dash/dist ~/dev/qnx-films/captures/pull-over/live --hold 4
```

   The venv needs Playwright and Pillow (`~/dev/qnx-films/.venv` has both). The take
   writes `evidence/film/po-t5-<UTC>/` and the private media under the captures folder.

## Dry run on today's main (2026-12-12)

Guest `po` (ports 2222 and 8090), cold-booted on a boot image built from `8eb8864`
(clean build in the `qnx-dev` container, `build_gate_qnx.sh` OK) with a media disk of two
of our songs. `doctor.sh`: 0 failed checks, the AI check and the stereo running. The three
harness files above were uncommitted during the run, so `take.json` says the code under
test was dirty; every guest binary came from `8eb8864`.

The first try failed before the clip: `a &; b` is a shell syntax error, so the guest never
ran the streamed line and the step timed out. `join()` fixes it. Checked on the guest red
and green before the second try: `b=5; sleep 2 & echo got $b; ...; wait` printed `got 5`
line by line with exit 0, and `false` returned 1 with `stream: guest exit status 1`.

The second try, `po-t5-20261212T151613Z`, steps exit 0, console render exit 0. Its frames,
console recording, `take.json`, `console.txt` and `stream.jsonl` stay in the private
captures folder (`~/dev/qnx-films/captures/pull-over/live/`); a dry run is not committed
evidence. Every rule was read off the frames, the console text and the state stream:

| Rule (PO-CAPTURE.md, PO-T5) | Result | What shows it |
| --- | --- | --- |
| 1. `uname` prints QNX 8.0.0 x86pc x86_64 | PASS | console: `QNX qnxqemu 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64` |
| 2. Before the clip: LISTENING, song label, Stereo ref OK, AI check ON | PASS | frame 80: LISTENING, "MIXED, SONG MIXED IN SOFTWARE", "Stereo ref OK", "AI check ON" |
| 3. SIREN with the stereo alive | PASS | frame 128: SIREN, "PULL OVER RIGHT", "Siren detected.", "Stereo ref OK"; stream: SIREN, ref OK, source MIXED, stereo pid 28683 |
| 4. TRIGGER, KILL of the stereo pid with rc 0, GONE | PASS | console: `TRIGGER seq=4040`, `KILL pid=28683 rc=0` (28683 is the tunes pid `pidin` listed first), `GONE seq=4042` |
| 5. After the kill: "Stereo ref LOST" and the notice | PASS | frame 136: "Stereo ref LOST", "Stereo reference lost. Using unfiltered input", still SIREN |
| 6. No fall from SIREN/CLEARING before the clip ends; END reads SIREN or CLEARING | PASS on the state, FAIL on the END line as written | The stream holds SIREN from the kill to the clip's last block, and pullctl's own log says `replay final state=SIREN`. The helper's `END` line reads `NO_SOUND`, because it prints its last poll after the clip ended and the source went NONE. Counted run r2 ends the same way (`evidence/prereg-2026-12-11/software/raw.log`: `replay final state=SIREN`, then `END ... state=NO_SOUND`). The capture doc's END clause should name pullctl's final state, not the helper's END line. |
| 7. No time figure in the dash or console frames | PASS | the dash frames read at full size (80, 128, 136, 257, 262, 854) show "timing hidden" for the sound age and no other time figure; the recorder's page mask replaces every number with a time unit on every frame; the console prints counts, states and pids only |
| 8. SIREN on screen at least 2 s in total after the kill | PASS | measured on the frames and the stream; the figure stays private |

No gap in the window: frames run back to back, none more than half a second apart, and a
one-frame-per-second strip shows LISTENING, then SIREN, then NO SOUND with nothing missing.

## What the boot image's SLM does when the stereo is killed during SIREN

It does not restart the stereo inside the take. The console shows SLM's own line between
TRIGGER and KILL: `slm: Component 'po-tunes' (pid 28683) terminated by uncaught signal 9`.
From the kill to the end of the recording the state stream names no stereo pid, the dash
keeps "Stereo ref LOST", and the take's last `pidin -p tunes` lists no tunes. After the take,
`pidin -p tunes` listed a new tunes, pid 7127051, whose parent is pid 20485,
`slm -n /dev/slm-po /proc/boot/pullover.xml`. So our SLM instance restarted the stereo
later, as `config/slm/pullover.xml` asks (`po-tunes`: `<SLM:repair backoff="60">restart`).
The script never claims either way; this is what the dry run showed.

## For the edit

- After the clip ends the dash reads NO SOUND (the stereo is gone and the clip is over),
  and it stays there while the cut helper waits out its own bound (the microphone sequence
  stops when the source goes NONE). The film should cut at the clip's end.
- SLM's line appears on the console between TRIGGER and KILL. It is real console output.

## Checks run (the CI jobs these files touch, run locally, each with its own exit code)

| Command | Exit |
| --- | --- |
| `python3 tools/check_repo.py` | 0 |
| `python3 tools/check_banned_api.py` | 0 |
| `python3 tools/check_map.py` | 0 |
| `python3 tools/numbers.py --check` | 0 |
| `python3 tests/host/test_state_lines_parity.py` | 0 |
| the CI job's `python3 -m pytest -q tests/host/...` list (116 passed) | 0 |
| the CI job's AI-trailer check over history (0 commits with trailers) | 0 |

The C++ host build, the Rust gate, the web and the phone jobs use none of these files.
