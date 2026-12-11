# Phone records for the film takes

Prototype, not for real-world use. Advisory, not a safety system.

These two files back one statement in the film: during the takes, Android's vibrator service logged one vibration of the Pull Over app for each SIREN span the phone was sent.

| File | Take | What it shows |
|---|---|---|
| `po-t1-20261211T094057Z.jsonl` | The PO-T1 spine take (`../po-t1-20261211T094057Z/`) | 3 SIREN spans and 3 vibration lines |
| `po-link-20261211T094912Z.jsonl` | The link take (`../po-link-20261211T094912Z/`) | 5 SIREN spans and 5 vibration lines. The first span ends when the phone's link was held back. |

## What is in each file

Line 1 (`"kind": "take"`):

- the take id, and the phone video's file name, SHA-256, size and length. The video itself stays with the private captures.
- the guest's `boot_id` and its boot image SHA-256. The image hash is copied from that take's `take.json`: `6795d121763ac4324f7d323564150b54500ce8efe3c8298d914559fdfe4e4cdf` for both takes.
- the phone, the app build and the path the bytes took.
- one clock check: the phone's `date` and the Mac's UTC time around the same adb call. The phone clock was about 2 s ahead of the Mac clock.

Each later line (`"kind": "siren_span"`) is one SIREN span:

- `first_siren_seq` and `first_siren_relay_utc`: the first SIREN frame of the span, with the Mac's UTC time when the relay passed it to the phone.
- `ended_by`, `end_seq`, `end_relay_utc`: the next state frame the relay passed (CLEARING or HELD).
- `relayed_span_ms`: the time between those two.
- `same_frame_in_take_stream`: the same `seq` in the QNX lane's own stream log of the take (`../<take id>/stream.jsonl`), with the time that log gives. The two logs were written by two different programs on the same Mac.
- `vibration`: the vibrator-service line of `com.stephensookra.pullover` for that span. It holds the line as captured, and from it the duration, the start and end on the phone's clock, the usage (ALARM) and the status.
- `start_after_first_siren_s_with_clock_check`: the vibration's start minus the first SIREN frame's time, after the clock check is taken off. It is between -0.04 s and 0 s in every span.

To check a span, put `relayed_span_ms` beside `vibration.duration_ms`. They differ by at most 11 ms in every span but one, which is explained next.

## The first span of the link take

In the link take the relay stopped passing bytes to the phone 3 s after the first SIREN frame, on purpose, while the bridge kept sending SIREN. So that span has no end frame. Its record gives `hold_on_utc`, and `link_lost_screen_from_utc`: when the phone's screen changed to LINK LOST, measured from the phone video. The vibration ran 4,303 ms; the time from the first SIREN frame to the LINK LOST screen is 4,299 ms. The app stops the vibration when it shows LINK LOST.

## How it was captured

- Phone: Pixel 10, Android 17, on USB. App: the Pull Over release build of `6bf546d` (`evidence/android/release-install.md`).
- Path: the app read `http://localhost:8090` on the phone; `adb reverse` carried that to a byte relay on the Mac; the relay connected to the guest's bridge at `127.0.0.1:8090`. The relay passed bytes unchanged and wrote each chunk with the Mac's UTC time. The phone sent `GET /state` and nothing else.
- Guest: the Pull Over QNX guest in QEMU on the same Mac, cold-booted by the QNX lane for each take, on the boot image named above. All sound in the guest was recorded (`../README.md`).
- Vibration lines: `adb shell dumpsys vibrator_manager`, read right after each take and filtered to lines that name `com.stephensookra.pullover`. Each line was cut at 520 characters when it was saved. No other app's lines were saved.
- The files hold no device serial, IMEI or account. `uid=10415` in a line is the app's own user id on that phone.

## Limits

- A vibration line shows that the vibrator service ran the app's pattern. Nobody held the phone.
- There is one line per SIREN span. CLEARING has no vibration.
- The status `cancelled_by_user` is Android's word for a vibration the app stopped itself. The app stops it when SIREN ends.
- The phone was in Do Not Disturb with the ringer off.
- The link in the link take was cut at the relay on the Mac. No radio was switched off.
