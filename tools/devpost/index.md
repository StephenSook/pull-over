# Pull Over images

Prototype, not for real-world use. I tested recorded sirens on the bench. I have never fitted this prototype to a vehicle.

Put the film first. Follow it with the numbered gallery images in order. [captions.json](captions.json) uses each filename without its extension as the key. Use the five wide strips in the write-up under the opening, driver experience, architecture, results and scorecard.

## Files and sources

<!-- files -->

## Read the evidence

- The dash comes from [the deployed replay](https://pull-over-web.vercel.app/dash/?replay=1). The builder checks the replay against the index and [original stream](../../evidence/target/wow-final-stream.jsonl). It captures the dash at double pixel density. The Pixel image is a crop of the [USB bench test](../../evidence/android/README.md). Both omit the sound age.
- Slide 5 separates the dash replay from the counted stereo cuts. The replay shows a new warning after the cut. The r2 tests stopped the stereo during an alert. The disk test on slide 6 stopped the driver before replaying the siren. Slide 8 is a separate restart test.
- Slide 7 shows the same siren alone before and after I stopped the AI helper. See the [classifier log](../../evidence/target/classifier-green.log).
- For the [counted tests](../PREREG-AMENDMENT-2026-12-11-ml.md), a hit means the detector met the recorded test rule. A miss can still produce a warning. The paired chart sums the hit field for siren clips only, by stereo filter and AI setting. All bars start at zero and use the same scale.
- The scorecard compares the same mixes, with AI on both times, stereo filter on and off. It counts r2 holds with the stereo filter on across both AI settings. The phone counts come from the drive log and Android vibration records in the separate USB test.
- Slide 13 counts r1 hits across both AI settings with the stereo filter on. A different song stayed in the clip after the stereo stopped. The car alarm count uses normal settings. The speaker tests used music through the air. A run can have several false alarms. The [filmed miss](../../evidence/film/README.md) used a different siren under music.

## Rebuild

Run from the repository root with Python 3.12, Playwright for Python and Pillow. The tested versions were Playwright 1.58.0 and Pillow 12.2.0. Use a local Inter Latin variable WOFF2 and the Mermaid 11.17.2 browser bundle. For example, with those files in the current directory, run

```sh
python3 -m pip install playwright==1.58.0 Pillow==12.2.0
python3 -m playwright install chromium
python3 -B tools/devpost/build.py --inter inter.woff2 --mermaid mermaid.min.js
```

Use `--chromium PATH` for an existing Chromium executable. The build needs network access to the deployed site. It reads the site's signal yellow and navy and uses Inter for board text. The captures keep the product fonts. The two Mermaid sources are in [docs/diagrams](../diagrams/). The builder draws them in Chromium at double pixel density.

The default evidence set is `evidence/prereg-2026-12-11-ml`. Use `--results-dir` with a repository path for a replacement set with the same CSV schema. Check the affected boards listed by `PENDING` in [results.py](../../tools/devpost/results.py) when new audio or detection records arrive. Update the sources and labels before clearing each flag. The normal build renders the current evidence. Add `--require-final` to refuse export while any flag remains. Edit [index.md](../../tools/devpost/index.md) to change this page.

## Cover and video thumbnail brief

These are separate from slide 1. Neither is part of this build.

- Devpost cover, 2400x1600. Show the driver's view of a green light at a junction. Leave a quiet dark area on the left for "Pull Over" and "See the siren." Use Inter ExtraBold, navy #0a1633 and a short yellow #ffd400 rule. Keep the whole title inside the central safe area.
- YouTube thumbnail, 1280x720. Recompose the scene for widescreen. Keep the title large and leave the lower right clear for the player badge.
- Label the scene as an illustration. Use no real incident, identifiable person or invented product screen. If a screen appears, use the real red replay capture with its replay label. Keep "Prototype, not for real-world use" legible.
