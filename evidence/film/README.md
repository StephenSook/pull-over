# Film takes (live runs on the QNX guest)

Prototype, not for real-world use.

Each folder is one take recorded by `tests/target/film_take_po.py` on the final image (boot image sha256 6795d121, built from 4b53e46), with the guest cold-booted before the takes. Each holds:

- `take.json`: the commit, whether the code under test was clean, the QEMU command, the boot image's and the clip's SHA-256, and the steps in order;
- `console.txt`: the console pane's text, decoded from a real terminal recording (macOS `script -r` of `tests/target/po_film_steps.py`, each command run on the guest's serial console through `tools/guest.py`), with `console.sha256` for the raw recording;
- `stream.jsonl` (takes with the dash): the bridge's state objects as the Mac received them, `since_ms` and `age_ms` as the bridge sent them.

The media (the dash's PNG frames at 2x and the rendered console, both lossless) stay with the private captures. On the dash, every time figure on the page was replaced by the words "timing hidden" while recording (QNX licence 4.6(i)); nothing else on the page was changed. All sound is recorded: the stereo plays songs we generated, and the siren clip is `under-music.wav`, a held-out ambulance siren 6 dB under one of those songs, labelled REPLAY. No longer clip was used.

| Take | What it shows | Use |
|---|---|---|
| `po-t3-20261211T093150Z` | `pidin` of the whole stack under its SLM instance: mic 70f (and its reader 40f and loader 15f), listener 69f, pullover 68f, bridge 35f, classifier 20f, tunes 12f, pogate 40r. | PO-T3 |
| `po-t1-20261211T093449Z` | The spine as the shot list wrote it. After the first clip the stereo's song was not put back into the cabin path, so the dash went to NO SOUND before tunes was killed, not because of it. | Not the cited take |
| `po-t1-20261211T094057Z` | The spine: the stereo's song into the cabin path (LISTENING, ref OK); the clip: SIREN, then CLEARING; the song again; `kill -9` of tunes, `pidin -p tunes` empty, the stereo reference LOST and NO SOUND; the same clip: SIREN, CLEARING, SIREN, with "Stereo reference lost, listening on the raw mic". The Pixel was recorded during it by the phone lane. The phone's vibration lines for this take and for the link take are in `phone/` (`evidence/film/phone/`). | PO-T1 |
| `po-link-20261211T094231Z` | No clip played: `pullctl replay` has no `--loop`, although its usage line lists it. | Not used |
| `po-link-20261211T094334Z` | The clip looped, but tunes was started by hand while another tunes was still running, and the reference showed LOST through the warning. | Not the cited take |
| `po-link-20261211T094912Z` | From a cold boot, the boot's own stereo running (ref OK): the clip looped for about 25 s; the dash cycles through SIREN and CLEARING, with short LISTENING gaps where the loop restarts the clip. The phone lane cut only the phone's relay on the Mac about 3 s after the first SIREN, for about 10 s. | PO-T2's link shot |
| `po-t4-20261211T095012Z` | The classifier killed: SLM restarted it at once, so AI OFFLINE did not hold. The clip then raised **no** warning: LISTENING, then NO SOUND when it ended. | A miss, kept |
| `po-t4b-20261211T095114Z` | Our SLM instance paused, the classifier killed: the dash shows AI OFFLINE. The same clip raised **no** warning: LISTENING, then NO SOUND. SLM continued after, and restarted the classifier. | A miss, kept |

**PO-T4 did not show what the shot list asks for.** With the AI check off (or just restarted), this clip under the music raised no warning in either take. With the AI check on it did (both PO-T1 takes). This matches the counted runs: a siren under music is the weak case (`evidence/prereg/README.md`). The AI-offline check that passes is `evidence/target/classifier-green.log`, with the siren alone. We did not switch clips after seeing these results.
