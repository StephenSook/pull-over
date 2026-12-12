# Lane PO-DOCS2: today's merged lanes folded into the judge-facing docs (Dec 11)

Prototype, not for real-world use. A docs and site-copy lane, host only. It ran nothing on QNX and measured nothing new: every fact it adds comes from a committed log named next to it.

Branch `lane/po-docs2`, from `main` at `8bf2913` (after PRs #41 po-live, #46, #47 po-docs-fold and #48 po-secpol-boot).

Before writing, the five counted summaries were rescored from their raw logs with the harnesses' own `rescore` modes (`tests/target/prereg2.py`, `tests/target/prereg_ml.py`, `tests/target/live_counted.py`), on copies outside the repo. All five came out byte for byte the same as the committed `summary.txt` and `live-summary.txt`.

## Every line changed, and its source

This section is the first pass. A second-model review then found wording that went further than the logs. "Review and fixes" below lists each finding and the commit that fixed it. Where the two sections differ, the review section is current.

### `docs/QNX-MAP.md` and `web/site/src/content/qnx.json` (5039a0b, one commit so the two stay row for row)

| Line | Change | Source |
|---|---|---|
| Header | New bullet: the `po-secboot` runs (guest 2 vCPUs, 2 GB, images `ebe77117` and `a5dc3b44` from code `a9a9493`) and the live runs (image `6795d121`, code `5f509fd`) | `evidence/po-secboot/README.md`, `evidence/live/live-room-green.log` header |
| Security policy row | Renamed "pushed at run time on the default image". The limit now says our first boot-time push failed for want of types, and points at the next row | `evidence/po-q2/po_q2_secpol.log`, `docs/lanes/po-secpol-boot.md` |
| New row, WIRED | Security policy in force from boot on an opt-in image: what is allowed, what is refused, its limits (`default` keeps the services' no-policy rights, only login sessions and our types are narrowed, `pullctl doctor` needs `sudo`, the default image does not load it) | `evidence/po-secboot/po_q2_secboot.log` (rc 0, `policy id:f802618f`, our four types, `SEC :ABLE ... DENY`, uid 1000 attach EPERM), red `po_q2_secboot-red.log` (rc 1, 12 FAIL), `po_q2_tunes_repair.log`, `po_q2_media-boot.log`, `po_q2_noroot.log`, `c3.log` (all rc 0), `serial-boot-start.txt`. Code `d0c5ce0`, `0b80bd4`, `tools/build_ifs_po.py` lines 75 to 160, `config/secpol/slm-types.txt` lines 21 to 24 |
| io-sock sound-in row | Adds the LIVE path, its proof and its limit (our song over the air raised false SIRENs), plus the counted live numbers | `evidence/live/live-room-green.log` (PASS, source LIVE), `live-room-red.log` (0 SIREN in 45 s), `live-music-red.log` (FAIL, 9 false alarms), `evidence/prereg-2026-12-11/live/live-summary.txt`, `evidence/prereg-2026-12-11-ml/live/live-summary.txt`. Code `f5dadeb`, `12e5d8f`, `aea3e9d` |
| io-snd row | Stays CUT. Adds "Still not done on Dec 11: the packages wait on Stephen's myQNX login" | `docs/lanes/po-q1.md` |
| `qnx.json` `sound-in`, `secpol`, new `secpol-boot`, `io-snd` | Same facts as the map rows, in site words | as above |

`check_map`: 21 WIRED rows (was 20), 0 problems.

### Map pins (aca09fc)

`qnx.json` `map.commit`, `arch.json` `priorityCommit` and the QNX-MAP link on `/how/` moved from `de5d2f5` to `5039a0b`, the commit that holds the new rows. Every one of the 22 logs the site's pieces name exists at `5039a0b`.

### `README.md` (e3a1684)

| Line | Change | Source |
|---|---|---|
| 3 | "tested only with recorded sirens ... played as files, or played from the Mac's speaker into the Mac's own microphone" | `evidence/live/README.md` |
| 7 | Sound labels now include LIVE, with the over-air song limit. 21 WIRED, 1 CUT | `docs/QNX-MAP.md` |
| 15 | "Fault survival, with the siren alone": killing the stereo also took its song out of the mic, and with the song left in, the warning came late in every later counted run of that case | `docs/PREREG-AMENDMENT-2026-12-11.md` lines 111 to 115 (r1 rule), software summaries (`r1_lead=[10,10,10,10,10]` in normal and AI-off, both builds) |
| 21 | No longer says the changed detector has had no counted QNX runs | `evidence/prereg-2026-12-11-ml/` |
| New section "Counted QNX runs since then" | r1: lead 10 in all 10 gate-on runs on each detector, a miss under K = 8. r2: `r2_up=5`, `r2_ref_lost=5`, `r2_dropped=0` in both gate-on conditions, both builds. c3 gate on: 10 of 10 each, lead 2 (changed) against 5 (earlier) with the AI check on. c2 gate off: 15 + 12 = 27 and 19 + 17 = 36, gate on 0. c3 gate off: no hit, early raises 1 and 5 + 4 = 9. Car alarm A 0. Car alarm B 4 + 4 = 8 (one in each of 8 runs), 7 + 10 = 17 (every run), 0 gate off | `evidence/prereg-2026-12-11/software/summary.txt`, `evidence/prereg-2026-12-11-ml/software/summary.txt`, `runs.csv` in each |
| Same section, MIXED | 32 of 52 (AI on) and 31 of 52 (AI off), no song alone raised with the gate on, 4 and 5 of 52 with it off, `m01` 2 and `n01` 3 songs-alone raises, 220 of 220 valid, `po_kat` 32 of 32, held out but not unseen | `evidence/prereg-2026-12-11-ml/mixed/summary.txt` and `README.md`, `kat.log`, `docs/PREREG-AMENDMENT-2026-12-11-ml.md` line 23 |
| Same section, LIVE | Siren through the air raised SIREN in 10 of 10 (earlier) and 9 of 10 (changed). Music: 24 false SIRENs in 5 runs on each. Room: 12 in 5 of 5, then 5 in 3 of 5, cause not found | both `live-summary.txt`, both live `README.md`, `evidence/live/README.md` line 37 |
| Same section, replay fix | `pullctl replay` keeps one connection: 1 of 4 lost before, 0 of 4 after, cause not traced | `evidence/replay-long/README.md` and logs |
| "Where QNX lives" | New bullet for sound in over io-sock (REPLAY and LIVE). Run-time secpol bullet now says "on the default image" and points at the next bullet. New bullet for the boot-time policy with its allow and deny evidence and limits | as for the map rows |

### `JUDGES.md` (4731927)

| Line | Change | Source |
|---|---|---|
| 33 | Adds: with the song kept in the mic after the cut, the warning came 10 blocks after the onset, 2 past the hit window, in every run | software summaries, r1 |
| 41 | The policy is "pushed after boot by the test on the default image, and in force from boot on an opt-in image", with a link to `evidence/po-secboot/README.md`. The old text used a semicolon | `evidence/po-secboot/` |
| 45 | Drops "It has not had counted QNX runs yet" | `evidence/prereg-2026-12-11-ml/` |
| New paragraphs | Counted re-runs (10 of 10 c3 each, 32 of 52 fresh clips, no song alone raised, car alarm B false alarms) and live (10 of 10, 9 of 10, 24 false alarms in 5 music runs on each, music over the air does not work yet) | as for README |

### `docs/spikes/S1.md` (ca2024b)

Line 59 keeps "which no committed test has run" for `host/stream.py --mic` (still true: no committed log prints its `stream: LIVE input` line) and adds that the Mac microphone now reaches the guest through `host/framed_send.py --mic`, labelled LIVE. Line 68 adds a dated note that the macOS permission is in place and the gate path captured the microphone, with the over-air song limit. Source: `evidence/live/README.md` line 14.

### `docs/ARCHITECTURE.md` (438e7ef)

Line 21 (`pogate`): "The first counted runs use replay instead. The live runs send the Mac microphone through it, labelled LIVE." Line 38 (boot): "On the default image" the policy is not pushed at boot, and an opt-in `--secpol-boot` image pushes it before the system's SLM starts and types every SLM component. Source: `tools/build_ifs_po.py` lines 75 to 160, `evidence/po-secboot/README.md`.

### Site copy and tests (0ab7978)

| File | Change | Source |
|---|---|---|
| `web/site/src/content/arch.json` | The `clips` box is named "sound in" and says "Siren WAVs (REPLAY) or the Mac's mic (LIVE). Over the air, our song still false-alarms." Three proofs added: `"LIVE"` in `src/common/proto.h`, `SOURCE_LIVE` in `host/framed_send.py`, and the false-alarm FAIL line in `evidence/live/live-music-red.log` | live logs |
| `web/site/how/index.html` | Mic step: recorded clips or the Mac's microphone (LIVE), 10 of 10 and 9 of 10 through the air, 24 false alarms in 5 music runs on each, music over the air does not work yet, link pinned at `8bf2913`. Filter step: later counted runs 10 of 10 on each detector and 32 of 52 fresh clips, and through the air the filter does not yet take our song out. Fault step: the song stopped with the stereo in those runs, and with the song left in the warning came late in every counted run | live and software summaries, mixed summary, `evidence/live/README.md` line 37 |
| `web/site/index.html` | Stereo-killed moment: "with the stereo dead and its song gone" | `counted.json` stereo-kill note, `docs/PREREG-AMENDMENT-2026-12-11.md` lines 111 to 115 |
| `web/site/evidence/index.html` | New static section "Counted runs since then": song still in the mic, siren under the song, car alarms, sound through the air, with GitHub links pinned at `8bf2913`. Not recounted in the browser | as for README |
| `web/site/evidence-src/counted.json`, `web/site/public/evidence/manifest.json` | C4 label "Stereo reference cut" is now "Stereo cut, its song gone too". The manifest was rewritten by `npm run sync:evidence`. Only that label changed | `docs/PREREG-AMENDMENT-2026-12-11.md` lines 111 to 115 |
| `web/tests/text.test.ts` | Four tests for the new wording, and `arch.json` joins the never-say surfaces. Red on the pages at `438e7ef` (4 fail), green at `0ab7978` (4 pass): `evidence/docs2/` | `evidence/docs2/site-live-words-red.log`, `site-live-words-green.log` |

The `/how/` picture and the new `/evidence/` section were checked in a local browser at 1440 px from the built site: the "sound in" box holds its text inside its border.

## Left as they were, on purpose

- io-snd stays CUT everywhere. PO-SND is working on it now.
- `AGENTS.md` had no line about the stereo cut or a live microphone, so it did not change.
- Existing evidence files and PREREG texts are untouched.
- The replay chip "Recorded sound, not a live mic" on the home page, the replay index, the counted set's `sound` field and the Android app's bundled replay text describe recorded runs, so they stay.
- The map's ability-drop and sound-in rows, and their `qnx.json` pieces, still give `b0d26f2` as the code commit. The review (low) says that commit routes the gate's log, and `git log -S 'fn read_frames'` gives `10a6365`. This predates the lane and the site's piece links use the same commit, so it is left for whoever next owns the map.

## Review and fixes

One read-only Codex pass (`codex exec -s read-only`) on `8bf2913..0ab7978`, told to check every changed claim against the committed CSVs, logs, code and trees. It found 2 high, 11 medium and 6 low. Each was checked against its cited source before any change. All the high and medium findings were real.

| Finding | Fix | Commit |
|---|---|---|
| High: the evidence page said the killed stereo's own song stayed in the mic for r1. The song in the mic was `late-drive_take1`, mixed into `baked.wav` itself, and the stereo played a different song (`docs/PREREG-AMENDMENT-2026-12-11.md` lines 53 and 74) | README, JUDGES, `/how/` and `/evidence/` now say a different song was mixed into the clip itself, so music stayed in the mic after the kill | 0b245eb |
| Medium: "every run" for r1 mixed valid runs and valid cases. On the earlier build the 10 gate-off r1 cases were `err` | "every valid run", "with the stereo gate on", and the README says why the earlier gate-off runs were not counted | 0b245eb |
| High: "default keeps what the services had with no policy". The attach rules also let a non-root process in `default` register a path, which with no policy needs root (`config/secpol/pullover.policy` lines 17 to 23, `docs/lanes/po-secpol-boot.md` step 6) | README, map row and `qnx.json` name that widening. Login sessions in `login_t` do not get it (`po_attach` as uid 1000: EPERM) | 6e8917f |
| Medium: LIVE false alarms were given only for music | Room false alarms (12, then 5 in 5 runs) added to JUDGES, `/how/`, `/evidence/` | e2a2521, 354afb3 |
| Medium: the README tied the equal music count to the delay finder | Now: the changed detector gave the same count, so there is no evidence yet that it takes the song out over the air | e2a2521 |
| Medium: "the same split" for the first live runs | Now says where it started, and that the room alone raised none in their 65 s | 0c9e8cf |
| Medium: S1 put the gate path in the direct-TCP row | Split into two rows, the gate row with `pogate`, 127.0.0.1:7072 and `pullctl source gate --live` (`evidence/live/README.md` lines 14 and 15) | e2a2521 |
| Medium: the map said "labelled LIVE" in the driver column | "labelled LIVE on the state stream" | e2a2521 |
| Low: "3 times" without "in each run" | Fixed, and the LIVE hit and false-alarm rule is stated | e2a2521 |
| Medium: the 8-block hit rule read as covering every later set | Scoped to the recorded and MIXED sets, LIVE has its own rule | 03cd9fb |
| Medium: the r2 hold did not say "to the clip's end" or "gate on" | Both added | 03cd9fb |
| Medium: the MIXED numbers lacked their gate and AI settings | JUDGES and `/how/` give them, and the gate-off totals (4 and 5 of 52) | 03cd9fb |
| Low: "no measured gain" beside 32 and 31 | "a difference of one clip, so these runs show no gain" | 03cd9fb |
| Medium: the replay failure was called an open failure | The log's own line is quoted, and "which call failed was not traced" (`evidence/replay-long/replay_long-red-1.log` line 16) | 60035b6 |
| Medium: "a further guest" for the boot-policy runs | The same guest as the QNX depth runs, `po-b`, on its own image (`evidence/po-secboot/README.md` line 3) | 97adaa0 |
| Low: the io-snd row read as if it worked | "Not built: the stereo would play ..." | 97adaa0 |
| Low: four semicolons left on changed lines | Removed | e2a2521, 97adaa0 |
| Low: the wording tests' name said they check the counted runs | Renamed: they check words and link shapes, the numbers were checked by hand | 2531cb6 |
| Low: `b0d26f2` as the sound-in code commit | Left as it was, see above | none |

The map changed, so its pins moved again: `qnx.json` `map.commit`, `arch.json` `priorityCommit` and the `/how/` map link now point at `97adaa0` (ab0db4b). The bench test bans "N in M runs" on `/how/`, so the room count is written as "12 false alarms across 5 runs" (354afb3). The wording tests were run again on the fixed pages: `evidence/docs2/site-live-words-green-2.log`, 4 of 4 pass (23eac17). `evidence/docs2/README.md` is this lane's own file from this branch, and its r1 sentence got the same fix.

The review rule for wording is one pass, batch-fixed, with no second round. Every fix above was checked against the file and line named beside it.

## Checks run locally, each on a bare exit code

At `23eac17`:

| CI job | Command | Exit |
|---|---|---|
| guard | `python3 tools/check_repo.py` | 0 |
| guard | `python3 tools/check_banned_api.py` | 0 |
| guard | `python3 tools/check_map.py` (21 WIRED, 0 problems) | 0 |
| guard | AI-trailer history check, the workflow's own script (0 commits) | 0 |
| guard | `python3 tests/host/test_state_lines_parity.py` | 0 |
| evidence | `python3 -B -I tools/verify_evidence.py`, and `--self-test` | 0, 0 |
| gate | the workflow's pytest list (47 passed) | 0 |
| web | `npm run lint`, `npm run test` (298 passed), `npm run build` (includes `sync:evidence -- --check`), one at a time | 0, 0, 0 |

At `6aae6cf`, before the review fixes: `npm ci` 0. Host: `cmake -S . -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release`, build, `ctest` (13 of 13), with the Mac's AppleClang, not CI's GCC and Clang: 0, 0, 0. Gate: `cargo fmt --check`, `cargo clippy -- -D warnings`, `cargo test`: 0, 0, 0. No file these read changed after that commit (`git diff --stat 6aae6cf..HEAD` lists only docs, site copy, the site test and `evidence/docs2/`).

ios-core: not run, because no Swift or iOS file changed.
