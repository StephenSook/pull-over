# Pull Over design system

One product on three surfaces: the website, the in-car dash, and the iPhone and Android apps. This file is the shared reference. The web code is the working copy of every value here.

- Status: prototype, not for real-world use. Advisory, not a safety system.
- If a value here and the web code disagree, the code wins and this file gets fixed in the same commit.
- Where each value lives in code:
  - Site tokens: `web/site/src/styles/site.css` (`:root`).
  - Dash and alert tokens: `web/shared/dash-view.css`.
  - State words, lines and labels: `web/shared/view.ts`.
  - State shapes (SVG): `web/shared/render.ts`.
  - Client rules (LINK LOST and so on): `docs/STATE-PROTOCOL.md` and `web/shared/client.ts`.
- Contrast numbers below are WCAG 2 contrast ratios, computed from the hex values with a script, not typed from memory.

## 1. Two colour systems, on purpose

1. **Brand colours** are for the website and for app screens that are not the warning screen (onboarding, pairing, settings, about).
2. **State colours** are for the warning screen only (the dash, the phone alert screen, the replay on the site). They are plainer and higher in contrast. Brand colours never appear inside the warning screen.

### 1.1 Brand colours

| Role | Name | Hex | Use |
|---|---|---|---|
| Signal | Signal yellow | `#ffd400` | Hero ground, loader, primary button on dark, the app icon ground |
| Ink | Ink navy | `#0a1633` | Main text on light, dark sections, borders |
| Ink deep | Deep navy | `#06102a` | Footer, screen bezel, hard shadows |
| Paper | Paper | `#fbf7ea` | Light sections, text on dark |
| White | White | `#ffffff` | Cards on light sections |
| Red | Signal red | `#ff4b3e` | Accent only: band, badge 1. Never a text colour, never under light text |
| Amber | Amber | `#ff9a1f` | Accent only: badge 2, the PLACEHOLDER chip |
| Sky | Sky | `#5cc8ff` | Accent only: badge 3 |
| Blue | Blue | `#2443d6` | One section ground, focus ring on light grounds |

Rules:

- Text is Ink on light grounds and Paper on dark grounds. Nothing else.
- Red, Amber and Sky carry Ink text only.
- Flat colour. No gradients, except one sheen on the loader sticker.
- A fine paper grain sits over flat grounds at 16% (light grounds) or 7% (dark grounds). It is decoration: leave it out where it costs performance.
- Focus ring: 3.2 px solid, 3.2 px offset. Signal on dark grounds, Blue on Paper and White, Ink on Signal, Paper on Blue.

Brand contrast pairs:

| Pair | Foreground | Background | Contrast | WCAG | Use |
|---|---|---|---|---|---|
| Ink on Signal | `#0a1633` | `#ffd400` | 12.48 | AAA | Hero, loader sheet, primary button on dark |
| Ink on Paper | `#0a1633` | `#fbf7ea` | 16.67 | AAA | Light sections, cards, menu sheet |
| Ink on White | `#0a1633` | `#ffffff` | 17.87 | AAA | Cards |
| Paper on Ink | `#fbf7ea` | `#0a1633` | 16.67 | AAA | Dark sections |
| Paper on Ink deep | `#fbf7ea` | `#06102a` | 17.57 | AAA | Footer, screen bezel |
| Signal on Ink | `#ffd400` | `#0a1633` | 12.48 | AAA | Accent words, focus ring on dark |
| Signal on Ink deep | `#ffd400` | `#06102a` | 13.15 | AAA | Footer wordmark |
| Paper on Blue | `#fbf7ea` | `#2443d6` | 6.88 | AA | Blue section |
| Signal on Blue | `#ffd400` | `#2443d6` | 5.15 | AA | Hand note on blue |
| Ink on Red | `#0a1633` | `#ff4b3e` | 5.38 | AA | Band, number badge |
| Ink deep on Red | `#06102a` | `#ff4b3e` | 5.67 | AA | Band text |
| Ink on Amber | `#0a1633` | `#ff9a1f` | 8.42 | AAA | Placeholder chip, number badge |
| Ink on Sky | `#0a1633` | `#5cc8ff` | 9.49 | AAA | Number badge |
| Paper on Red | `#fbf7ea` | `#ff4b3e` | 3.10 | Too low for text | Not used. No light text on Red |
| Paper on Amber | `#fbf7ea` | `#ff9a1f` | 1.98 | Fails | Not used. No light text on Amber |
| Blue on Paper | `#2443d6` | `#fbf7ea` | 6.88 | AA | Focus ring on light sections |

### 1.2 State colours

Every state has three things: a **word**, a **shape** and a **tone**. A state is never shown by colour alone.

| Protocol state | Word on screen | Shape | Tone | Extra mark |
|---|---|---|---|---|
| `LISTENING` | LISTENING | Ring with a centre dot | calm | none |
| `SIREN` | SIREN, then PULL OVER RIGHT or PULL OVER LEFT | Block arrow on the pull-over side | alert | White frame that steps once per second |
| `CLEARING` | CLEARING | Dashed ring | caution | Solid frame in the accent colour |
| `INCONCLUSIVE` | NOT SURE | Diamond with an exclamation mark | caution | Solid frame in the accent colour |
| `NO_SOUND` | NO SOUND | Microphone with a slash | fault | Frame plus diagonal stripes on the ground |
| `HELD` | HELD | Rounded square with two bars | fault | Frame plus diagonal stripes |
| `RESTARTING` | RESTARTING | Circular arrow | fault | Frame plus diagonal stripes |
| `STATE_DOWN` | STATE SERVICE DOWN | Rounded square with a cross | fault | Frame plus diagonal stripes |
| (client) no data for 1,500 ms | LINK LOST | Broken line with a slash | link | Grey ground, no frame |
| (client) bad data | LINK ERROR | Triangle with an exclamation mark | link | Grey ground, no frame |
| (client) before the first state | CONNECTING | Three dots | link | Grey ground, no frame |

**AI OFFLINE is not a state.** It is a notice line on top of the current state: a small circled "i" and the words "AI check offline. The audio detector runs without it". The state word, shape and tone do not change. The same goes for "Stereo reference lost. Using unfiltered input". The words say what runs, never that the screen is protected.

Tone colours, night theme (the default in a car):

| Tone | Ground | Text | Accent (shape and frame) | Muted text |
|---|---|---|---|---|
| calm | `#070b14` | `#f6f2e4` | `#45e0a0` | `#b4bccb` |
| alert | `#a80018` | `#ffffff` | `#ffffff` | `#ffe3e6` |
| caution | `#070b14` | `#f6f2e4` | `#ffc533` | `#b4bccb` |
| fault | `#070b14` plus stripes at 6% white | `#f6f2e4` | `#ff9db0` | `#b4bccb` |
| link | `#3b4049` | `#eef0f3` | `#eef0f3` | `#d3d7de` |

Tone colours, day theme:

| Tone | Ground | Text | Accent (shape and frame) | Muted text |
|---|---|---|---|---|
| calm | `#f6f2e4` | `#0a1020` | `#0a6b47` | `#3d4558` |
| alert | `#a80018` | `#ffffff` | `#ffffff` | `#ffe3e6` |
| caution | `#f6f2e4` | `#0a1020` | `#8a5200` | `#3d4558` |
| fault | `#f6f2e4` plus stripes at 7% `#0a1020` | `#0a1020` | `#8f1238` | `#3d4558` |
| link | `#c3c7cf` | `#10141c` | `#10141c` | `#262c38` |

- The alert tone is the same in both themes. SIREN always looks the same.
- Label chips (REPLAY, MIXED, PLACEHOLDER, PAUSED): night `#070b14` on `#f6f2e4`; day `#f6f2e4` on `#0a1020`; on the alert, `#0a1020` on `#ffffff` (day) or `#070b14` on `#f6f2e4` (night).
- The alert red `#a80018` is not the brand Red `#ff4b3e`. Brand Red is too light for white text.

State contrast pairs, night:

| Pair | Foreground | Background | Contrast | WCAG | Use |
|---|---|---|---|---|---|
| Text on night ground | `#f6f2e4` | `#070b14` | 17.56 | AAA | All calm, caution and fault screens |
| Muted text on night ground | `#b4bccb` | `#070b14` | 10.31 | AAA | Fact labels |
| Calm accent (LISTENING) | `#45e0a0` | `#070b14` | 11.64 | AAA | Ring shape |
| Caution accent (CLEARING, NOT SURE) | `#ffc533` | `#070b14` | 12.45 | AAA | Shape and frame |
| Fault accent (NO SOUND, HELD, RESTARTING, STATE SERVICE DOWN) | `#ff9db0` | `#070b14` | 10.03 | AAA | Shape and frame |
| Alert text (SIREN) | `#ffffff` | `#a80018` | 7.84 | AAA | Words, arrow, frame |
| Alert muted text (SIREN) | `#ffe3e6` | `#a80018` | 6.49 | AA | Fact labels |
| Link text (LINK LOST, LINK ERROR, CONNECTING) | `#eef0f3` | `#3b4049` | 9.13 | AAA | Words and shape |
| Link muted text | `#d3d7de` | `#3b4049` | 7.22 | AAA | Recall line |
| Label chip | `#070b14` | `#f6f2e4` | 17.56 | AAA | REPLAY, MIXED, PLACEHOLDER chips |

State contrast pairs, day:

| Pair | Foreground | Background | Contrast | WCAG | Use |
|---|---|---|---|---|---|
| Text on day ground | `#0a1020` | `#f6f2e4` | 16.91 | AAA | All calm, caution and fault screens |
| Muted text on day ground | `#3d4558` | `#f6f2e4` | 8.55 | AAA | Fact labels |
| Calm accent (LISTENING) | `#0a6b47` | `#f6f2e4` | 5.84 | AA | Ring shape |
| Caution accent (CLEARING, NOT SURE) | `#8a5200` | `#f6f2e4` | 5.70 | AA | Shape and frame |
| Fault accent (NO SOUND, HELD, RESTARTING, STATE SERVICE DOWN) | `#8f1238` | `#f6f2e4` | 8.11 | AAA | Shape and frame |
| Alert text (SIREN) | `#ffffff` | `#a80018` | 7.84 | AAA | Same as night: the alert does not change with the theme |
| Alert muted text (SIREN) | `#ffe3e6` | `#a80018` | 6.49 | AA | Fact labels |
| Link text (LINK LOST, LINK ERROR, CONNECTING) | `#10141c` | `#c3c7cf` | 10.88 | AAA | Words and shape |
| Link muted text | `#262c38` | `#c3c7cf` | 8.26 | AAA | Recall line |
| Label chip | `#f6f2e4` | `#0a1020` | 16.91 | AAA | REPLAY, MIXED, PLACEHOLDER chips |
| Label chip on the alert | `#0a1020` | `#ffffff` | 18.96 | AAA | Chips on the SIREN screen |

## 2. Type

Three families, all under the SIL Open Font License 1.1. The apps bundle the same files.

| Family | Weights we use | Role | Web package |
|---|---|---|---|
| Barlow Condensed | 800 (ExtraBold) only | Display: headings, state words, buttons, chips on the site | `@fontsource/barlow-condensed` |
| Inter Tight (variable, `wght` axis) | 400, 600, 700, 800 | All other text | `@fontsource-variable/inter-tight` |
| Caveat | 700 | Hand notes on the website only, two at most per page. Never on the warning screen | `@fontsource/caveat` |

For apps without variable font support, bundle Inter Tight static files at 400, 600, 700 and 800.

Rules:

- Display text is always uppercase, with tight line height (0.84 to 0.95).
- Body text is sentence case, never all caps, except chips and small labels.
- Numbers that change on screen use tabular figures.
- All sizes must grow with the system text size (Dynamic Type on iOS, font scale on Android). The site uses `clamp()` with `rem` parts for the same reason.

Site scale (px at a 16 px root; the middle value follows the window width):

| Style | Family, weight | Size | Line height |
|---|---|---|---|
| Hero | Barlow Condensed 800 | `clamp(73.6, 22vw, 144)` under 992 px wide, `clamp(128, 14.6vw, 304)` above | 0.84 |
| Display XL | Barlow Condensed 800 | `clamp(57.6, 15.5vw, 288)` | 0.84 |
| Display L | Barlow Condensed 800 | `clamp(51.2, 11vw, 176)` | 0.84 |
| Display M | Barlow Condensed 800 | `clamp(41.6, 6.5vw, 96)` | 0.84 |
| Display S | Barlow Condensed 800 | `clamp(28.8, 3.2vw, 44.8)` | 0.92 |
| Card heading | Barlow Condensed 800 | `clamp(25.6, 2.6vw, 35.2)` | 0.95 |
| Button | Barlow Condensed 800, +2% tracking | 21.6, big: `clamp(22.4, 17.6 + 1vw, 30.4)` | 1 |
| Lede | Inter Tight 600 | `clamp(20, 16 + 1.2vw, 32)` | 1.22 |
| Body | Inter Tight 400 | `clamp(16.8, 15.2 + 0.45vw, 21.6)` | 1.4 |
| Label, chip | Inter Tight 800, uppercase, +4% tracking | 15.2 | 1.2 |
| Hand note | Caveat 700 | `clamp(28.8, 3.5vw, 48)` | 1 |

App scale for a phone (pt on iOS, sp on Android), for screens that are not the warning screen:

| Style | Family, weight | Size |
|---|---|---|
| Display L | Barlow Condensed 800, uppercase | 56 |
| Display M | Barlow Condensed 800, uppercase | 40 |
| Display S | Barlow Condensed 800, uppercase | 28 |
| Card heading | Barlow Condensed 800, uppercase | 24 |
| Button | Barlow Condensed 800, uppercase, +2% tracking | 22 |
| Lede | Inter Tight 600 | 20 |
| Body | Inter Tight 400 | 17 |
| Label, chip | Inter Tight 800, uppercase, +4% tracking | 13 |

Warning screen type is sized from the screen, not from a fixed scale. See section 8.

## 3. Spacing, radius, borders, shadows

Spacing steps (px on web, pt or dp in apps): **4, 8, 12, 16, 24, 32, 48, 64, 96**.

| Token | Web value | App value |
|---|---|---|
| Page side padding | `clamp(20, 4vw, 64)` | 20 on a phone, 32 on a tablet |
| Gap between cards | `clamp(16, 2.5vw, 32)` | 16 |
| Card inner padding | `clamp(19.2, 2.4vw, 32)` | 20 |
| Section top and bottom | `clamp(72, 10vw, 144)` | 48 |
| Smallest tap target | 46 px high | 48 pt or dp, and 64 or more for anything used while the car moves |

Radius:

| Token | Web value | App value |
|---|---|---|
| Chip | 8 | 8 |
| Button, pill, brand lockup | 14.4 | 14 |
| Card | `clamp(14.4, 1.6vw, 24)` | 16 |
| Screen bezel (the dash frame on the site) | `clamp(17.6, 2.6vw, 35.2)` | n/a |
| Status pill | fully round | fully round |
| Sticker and app icon mark | 24% of the side | 24% of the side |
| Section curve | bottom edge is a shallow bowl, depth `clamp(40, 9vw, 144)` | optional on tall onboarding screens |

Borders: 3 px solid Ink on light grounds (Paper on dark grounds). Dashed 2.5 px for "not here yet" and placeholder marks.

Shadows are hard, with no blur, like a sticker lifted off paper:

- Rest: offset 6.4 px right, 8.8 px down, `#06102a` at 34% (black at 45% on dark grounds).
- Lifted (hover or focus): 9.6 px, 12.8 px, and the element moves 2 px left and 2.5 px up.
- Pressed: 1.6 px, 2.2 px, and the element moves 3.2 px right and 4.5 px down.

## 4. Motion

Motion lives on the website and on app screens that are not the warning screen. The warning screen does not animate, apart from the one frame step below.

| Token | Value | Use |
|---|---|---|
| Ease out | quart out, `cubic-bezier(0.165, 0.84, 0.44, 1)` | Things arriving |
| Ease in-out | quart in-out, `cubic-bezier(0.77, 0, 0.175, 1)` | Curtain layers |
| Pop | back out with overshoot 1.9 (a spring with one small bounce) | Menu sheet, sticker, badges |
| Press | 160 ms ease | Buttons |
| Entrance | 800 ms, ease out, from 48 px lower and transparent, 80 ms between siblings | Content entering the screen, once. Nothing is hidden ahead of time: the from-state is set only as a section enters the window |
| Heading letters | 750 ms per letter, back out 1.6, 28 ms between letters | Page headings, once |
| Menu sheet drop | 700 ms, pop | Menu |
| Loader hold | 1,350 ms | First visit only |
| Curtain lift | 1,050 ms per layer, 90 ms between layers, ease in-out | Loader |
| Page change | cover 800 ms with 55 ms between layers, then lift 800 ms with 55 ms between layers | Between pages |
| Page entrance start | when the last curtain layer is 55% through its lift | Hero heading |
| Smooth scroll | 1.2 s | Website only |

The curtain is seven flat layers with bowl-shaped bottom edges: Signal on top, then Red, Amber, Paper, Sky, Blue, Ink deep. Apps can use the same stack as the launch screen exit.

**During an alert (SIREN on screen):**

1. The state change is a cut. No fade, no slide, no scale.
2. One thing moves: the white frame steps between 100% and 30% opacity, once per second (500 ms each). It is a hard step, not a fade.
3. Hard limit from the protocol: nothing flashes faster than 3 times per second. Ours is 1.
4. No decorative motion anywhere on the screen. No parallax, no confetti, no icon wiggle.
5. With reduced motion on, the frame stays solid and does not step.

The same applies to CLEARING and to every fault and link state: cuts only, no decoration.

**Reduced motion** (`prefers-reduced-motion`, Reduce Motion on iOS, Remove animations on Android): no loader, no page curtain, no entrances, no smooth scroll, no pinned sideways sections. The content and its order stay the same. A replay does not start by itself.

Haptics belong to the app lanes. Keep the visual step at 1 per second whatever the haptic pattern is.

## 5. Shapes and icons

- All state shapes are drawn on a 100 by 100 grid in one colour (the tone accent). Source: `SHAPES` in `web/shared/render.ts`. Port the paths as they are.
- Stroke weight is heavy: 9 to 14 units on the 100 grid, round caps and joins. Shapes must read at arm's length.
- Solid, simple, geometric. No outlines thinner than 9 units, no gradients, no detail.
- The pull-over arrow is one block arrow: `M4 38h50V12l42 38-42 38V62H4z`, mirrored for left.
- **The arrow shows the side to pull over to (the `side` setting). It does not show where the siren is.** `docs/PREREG.md` forbids a direction arrow until a direction test passes. Never label or animate the arrow as a bearing.
- The brand mark is a Signal rounded square (radius 15 of 64) with an Ink "turn right" arrow: `web/site/public/art/mark.svg`.
- Brand shape language outside the warning screen: stickers (rounded squares and circles tilted 3 to 8 degrees, hard shadow), bowl-curved section edges, a luggage-tag menu button, dashed outlines for anything that is a placeholder.
- No emoji. No stock icon set on the warning screen.

## 6. Components

Website and app screens that are not the warning screen:

| Component | Notes |
|---|---|
| Button | Barlow Condensed 800 uppercase, 3 px border, hard shadow. Kinds: Ink (on Signal and Paper), Signal (on dark), Paper (second choice). One primary button per screen |
| Chip | Small uppercase label on Paper. Source chips: REPLAY, MIXED |
| PLACEHOLDER chip | Amber with a dashed inner outline. Text is always "PLACEHOLDER, not a QNX run" |
| Status pill | PLANNED: dashed outline, hollow round dot. WIRED: solid Ink, square dot. CUT: dashed outline, struck through, a cross. Word plus shape, not colour alone |
| Card | White, 3 px Ink border, hard shadow |
| Notice | Dashed outline, heading in display type. For empty states and warnings such as "Pairing code needed" |
| Number badge | Circle, Red, Amber or Sky with Ink text, tilted |
| Numbered step | Card with a Signal number badge. Used for the judge path and for pairing steps |
| Menu | A Paper sheet that drops from the top. Closes on Escape or back, returns focus |
| Curtain | Loader and page change (section 4) |
| Replay player | The real warning screen in a bezel, Play or Pause, a timeline with a word and a pattern per state, one caption line. It opens on a poster step (a SIREN step) and never starts by itself. Chapter buttons (a numbered pill each) jump to named steps; the chapter in force is a filled pill with a square badge |
| Result mark | A counted run's result: a small shape and a word on a chip. HIT (check, solid Ink), MISS (cross, Red), FALSE ALARM (triangle, Amber), QUIET (ring, dashed), REF LOST (broken line, Sky), N/A (dots, dashed). Word plus shape; the tint is extra |
| Header | Brand, the judges pill and the menu tag sit on one Ink deep bar with a Paper outline, so the header never runs into the page under it |
| Wire | On the system picture, a kind of link is a line pattern as well as a colour: solid (pulse or message), long dash (devctl), short dash (network), dots (shared memory), dash and dot (file copy) |
| Store button | Signal button when the link exists. Dashed "not published yet" when it does not |
| Pairing code | QR of the car address. When Setup has a pairing code, include it in the QR. |

Warning screen (the dash, and the phone alert screen):

| Part | Notes |
|---|---|
| Label row | Source chips at the top left. Always shown when the source is REPLAY or MIXED |
| Shape | Left of the words. For SIREN it sits on the pull-over side |
| Word | The state word, display type |
| Action | SIREN only: PULL OVER RIGHT or PULL OVER LEFT, the largest text on the screen |
| Line | One short sentence |
| Recall | An older state, always with its age: "Last state: SIREN, 590 ms ago." |
| Notices | Circled "i" plus a sentence: AI check offline, stereo reference lost |
| Facts row | Sound age, AI check, Stereo ref. Small, at the bottom. In a replay: "Sound: fresh" or "Sound: late" instead of the age (late after 2 block periods, 128 ms, the late-block rule in `docs/PREREG.md`) |
| Frame | Section 1.2 |
| Bridge address line | "Bridge address: ..." shown whenever the address in use is not the default one |
| Key (dash page only) | One line under the warning screen: "Sound: how new the last sound is. AI check: ON when the helper program runs. Stereo ref: the stereo's signal the filter uses." Plain text in the page, never moves. It sits outside the warning screen, so the phone apps and the site replay keep the same screen |
| Bottom bar | Details, Pair phone, theme, Setup, and the line "Prototype, not for real-world use. Advisory only." |

## 7. Words

- Few words. One job per screen. Proof lives on the evidence page, not on every screen.
- Short sentences, active voice, common words. One idea per sentence.
- Say what is true now. If the screen can not warn, it says so: "This screen can not warn you now."
- The same word for the same thing, everywhere: siren, warning, dash, phone, stereo, mic, AI check, replay.
- State words are fixed. Do not reword them per platform.
- No em dashes, no en dashes, no curly quotes. A test in `web/tests/text.test.ts` enforces this for the web.
- Every public surface carries both lines: "Prototype, not for real-world use." and an advisory line. The site says "Advisory, not a safety system."; the dash, where space is short, says "Advisory only." On the site they sit together in the footer, once, and the hero says where the tests were run. They are not repeated in the page body.
- Any replayed, recorded, mixed or simulated input is labelled where it is shown: REPLAY, "REPLAY, song mixed in software", "MIXED, song mixed in software", "PLACEHOLDER, not a QNX run".
- Numbers come from data. Never type a result into copy.
- Ages use one format (`fmtAge`): under 1 s as "590 ms", under 10 s as "8.4 s", under 60 s as "42 s", then "2 min 5 s".
- A count next to a number of runs is written in full when the run counts differ: "1 false alarm across 20 runs" and "10 false alarms across 5 runs", never "10 in 5".
- A replay shows no time readings. Times in a recording were taken on QNX under QEMU and would read as QNX timing on a public page, so the replay says "Sound: fresh" or "Sound: late", Details says "In this state: shown live only", and HELD says "Sound is late." Live mode, on the screen owner's own machine, keeps the readings. A test in `web/shared/view.test.ts` checks every frame of the shipped run.

Fixed strings (source: `web/shared/view.ts`):

| Screen | Line |
|---|---|
| LISTENING | No siren warning. |
| SIREN | PULL OVER RIGHT (or LEFT). Then the pattern and trend when known, for example "Yelp. Getting closer.", or "Siren detected." |
| CLEARING | Siren fading. Keep looking. |
| NOT SURE | The sound is not clear. Look around. |
| NO SOUND | The mic hears nothing. No warnings now. |
| HELD | The listener is not answering. Last sound 8.4 s ago. (the age is live) |
| RESTARTING | The listener is coming back. Last state: SIREN, 590 ms ago. |
| STATE SERVICE DOWN | No warnings on this screen now. Last state: LISTENING, 588 ms ago. |
| LINK LOST | No data for 2.0 s. This screen can not warn you now. (plus "Last heard: SIREN, 2.0 s ago." only for SIREN or CLEARING) |
| LINK ERROR | Bad data from the car. This screen can not warn you now. |
| CONNECTING | Looking for the car. |
| Notice | AI check offline. The audio detector runs without it |
| Notice | Stereo reference lost. Using unfiltered input |
| Pairing | Ask the operator for the pairing code and enter it in Setup. |

## 8. The alert layout (the reference for the phone alert screen)

Units: **u** is 1% of the screen's shorter side, **w** is 1% of its width, **h** is 1% of its height.

Wide screen (the dash, a phone in landscape):

- Rows, top to bottom: label row, main area (takes all spare height), notices, facts row.
- Main area: two columns, 6w side padding, 5w gap. Shape column 32w wide (34w for the arrow), shape at most 62h tall.
- SIREN: words on one side, arrow on the pull-over side. Right: words left, arrow right. Left: arrow left, words right.
- Word: `min(21h, 9.2w)`, at least 22 px. On SIREN the word "SIREN" drops to `min(13h, 6w)` and the action is `min(22h, 10w)`, at least 28 px.
- Line: 5.8u, weight 600. Recall: 5u, muted. Notice: 3.8u, weight 700. Chips and facts: 3.4u.
- Frame: 1.6u inset for caution and fault; 2.2u white border for the alert. Fault stripes: 45 degree bands, 4u on and 4u off.

Tall screen (a phone in portrait in the mount):

- One column, centred: shape, then word, action, line, recall.
- Shape 56w wide, at most 34h tall. Word 17w. On SIREN: "SIREN" 13w, action 19w.
- Line 5.4u, recall 4.8u, notice 4.2u, chips and facts 3.6u.
- The arrow still points to the pull-over side.

The phone alert screen is this layout, full screen, with the screen kept awake. It follows every rule in section 9 and every client rule in `docs/STATE-PROTOCOL.md`.

## 9. Safety rules for in-car screens

These beat every style choice above.

1. Readable at a glance from arm's length. The state word and the action are the biggest things on the screen.
2. State is never shown by colour alone: word plus shape plus tone, every time.
3. Nothing flashes faster than 3 times per second. The alert frame steps once per second.
4. No decorative motion while a warning, a fault or a link state is on screen. State changes are cuts.
5. Never show a stale clear state. With no data for 1,500 ms the screen says LINK LOST. It may recall only SIREN or CLEARING, and only with its age.
6. Bad data means LINK ERROR. The object is thrown away. The screen never guesses.
7. If the screen can not warn, it says so in words.
8. A dead AI check or a lost stereo reference is a notice, not a new state. The warning keeps its normal look.
9. A replay or a mix is labelled on every frame it is shown.
10. Nothing needs a tap while the car moves. Setup, pairing and details sit behind buttons at the bottom, and they are for a parked car.
11. Text contrast is at least 4.5 to 1, and 7 to 1 or more for the state word, action and line. The tables in section 1.2 hold for both themes.
12. Night theme is the default in a car. Day theme is for bright light. The alert looks the same in both.
13. A link can never point the screen at another car address by itself. The person confirms a new address in Setup, only local and private network addresses are accepted, and the address in use is shown whenever it is not the default.
14. Sound is never the only channel. Pull Over is built for drivers who do not hear it.
15. The screen says "Prototype, not for real-world use. Advisory only." at all times.

## 10. Checklist for the app lanes

1. Bundle Barlow Condensed 800, Inter Tight 400, 600, 700 and 800, and (only if a hand note is used) Caveat 700, with their OFL licence files.
2. Copy the hex values in section 1 into named colours. Keep the brand set and the state set apart.
3. Port the twelve shapes from `web/shared/render.ts` as vector paths on a 100 grid.
4. Build the alert screen from section 8 first, in portrait and landscape, night and day.
5. Use the fixed strings in section 7 as they are.
6. Follow the client rules in `docs/STATE-PROTOCOL.md`. The reducer in `web/shared/client.ts` and its tests are a working reference.
7. Honour the system reduced-motion and text-size settings.
8. Check each state against the web dash: `web/scripts/shots.mjs` makes a screenshot of every state in both themes.
