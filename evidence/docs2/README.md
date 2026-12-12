# Docs fold 2: the site's live-sound and stereo-cut wording (host only)

Prototype, not for real-world use. Host only: these logs are web unit tests on the Mac. Nothing here ran on QNX.

The site said the sound was "recorded clips played inside QNX, not a live mic", and called the first counted runs' stereo cut a plain 5 of 5. Since then the Mac's own microphone reached the guest through the gate, labelled LIVE (`evidence/live/`, `evidence/prereg-2026-12-11/live/`, `evidence/prereg-2026-12-11-ml/live/`), and our song through the air raised false alarms. A later counted case mixed a different song into the siren clip itself, so music stayed in the microphone after the stereo was killed, and the warning came late in every run with the stereo gate on (`evidence/prereg-2026-12-11/software/`, `evidence/prereg-2026-12-11-ml/software/`). The pages now say both, and say the first stereo cut was a siren alone.

| File | What |
|---|---|
| `site-live-words-red.log` | The new tests in `web/tests/text.test.ts` against the pages before the edit (438e7ef): all four fail (exit 1) |
| `site-live-words-green.log` | The same tests against the edited pages (0ab7978): all four pass (exit 0) |
| `site-live-words-green-2.log` | The same four tests, reworded after a second-model review, against the pages at 2531cb6: all four pass (exit 0) |

Paths in the logs are shortened to `~`.
