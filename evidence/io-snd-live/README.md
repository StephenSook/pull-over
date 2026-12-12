# Live room runs through io-snd

Prototype, not for real-world use. Protocol: `docs/PREREG-AMENDMENT-2026-12-11-snd.md`, committed
before any counted run. Harness: `tests/target/live_snd.py`. Counts and states of our own software
only.

## Counted runs

None yet. The harness refuses to start while another app on the Mac is playing audio, because the
speaker is unmuted during a run and would play that audio into the room. A macOS "Playing audio"
assertion from Google Chrome was found right after `trial-siren-3` (about 20:22 EST, 2026-12-11)
and was still held at 20:54; a check every 20 s from 20:37 to 20:52 never found it clear. The
amendment says a refused start is not a run, so nothing was written here.

To make the counted set, in this order, with guest `po-snd` booted on the sound image, the Mac audio
lock free and no other app playing audio (run from the repo root):

    python3 -I tests/target/live_snd.py --tag siren-1 --kind siren   # then siren-2 ... siren-5
    python3 -I tests/target/live_snd.py --tag quiet-1 --kind quiet   # then quiet-2, quiet-3
    python3 -I tests/target/live_snd.py --tag music-1 --kind music   # then music-2, music-3

Each writes `live-<tag>.log` and `live-<tag>-stream.jsonl` here.

## Trial runs (not counted), `trials/`

| Trial | Valid? | False alarms in the quiet window | Siren hit | Input loss | Verdict |
|---|---|---|---|---|---|
| `live-trial-siren` | yes | 1 (seq 1861) | yes, seq 1880 | old step (stop the Mac side): no NO_SOUND within 15 s, QEMU replayed its old input buffer | FAIL, 2 checks |
| `live-trial-siren-2` | no: the Mac side never connected (a process left from a manual check held QEMU's QMP socket), so the card's input was silence | 0 | no | io-snd was not killed by the run | FAIL, 5 checks |
| `live-trial-siren-3` | yes | 4 (seq 2202, 2205, 2207, 2211) | yes, seq 2217 | NO_SOUND once io-snd was gone (seq 2243), LIVE again after SLM restarted it (seq 2263) | FAIL, 1 check |

After `trial-siren-3`, macOS showed Google Chrome "Playing audio"; the unmuted speaker would have
played it into the room during the quiet window. That is why the harness now refuses to start, and
checks every 2 s during a run, while another app plays audio.

## Harness change after the amendment

One commit, `aca52a5`, before any counted run: the Mac side writes its two recordings (`--out-wav`,
`--in-copy`) as new private files (mode 0600, no symlinks), and the harness removes the previous
run's copies first. No window, count, check or pass rule changed.

## Private files

The recordings of room audio (`live-<tag>-card-out.wav`, `live-<tag>-mic-in.wav`) stay in the
gitignored `.private/snd/`. Each log prints their SHA-256.
