# State protocol (QNX bridge to dash and phones), version 1

The QNX `bridge` process serves the warning state over HTTP on port 8080 in the guest. The dash and the phone apps are read-only views of it. They are never on the safety path: the warning is decided and shown by QNX whether or not any client is connected.

## Endpoints
- `GET /state` : Server-Sent Events stream (`text/event-stream`). One `state` event on every change and a heartbeat at least every 500 ms.
- `GET /state.json` : the latest state object once (for polling clients and tests).
- `GET /health` : `200 ok` with a JSON body `{"v":1,"boot_id":"...","uptime_ms":N}`.
- `POST /settings` : a request, never a command. Body `{"v":1,"side":"right"|"left"}`. Reply `202` with `{"accepted":true|false,"reason":"..."}`. QNX may refuse (for example while a warning is active).

## The state object
```json
{
  "v": 1,
  "seq": 1042,
  "boot_id": "b7f3c2a1",
  "state": "SIREN",
  "since_ms": 1830,
  "age_ms": 64,
  "pattern": "wail",
  "trend": "closer",
  "ref": "OK",
  "ai": "ON",
  "side": "right",
  "source": "LIVE",
  "procs": {"mic": 12345, "listener": 12350, "pullover": 12351, "classifier": 12360, "tunes": 12370},
  "qnx": "QNX qnxqemu 8.0.0 x86_64"
}
```

| Field | Values | Meaning |
|---|---|---|
| `v` | 1 | protocol version; clients refuse other versions and show LINK ERROR |
| `seq` | integer | increases by one per state object from this boot; a client that sees it go backwards without a new `boot_id` shows LINK ERROR |
| `boot_id` | string | changes when `pullover` restarts |
| `state` | `INCONCLUSIVE`, `LISTENING`, `SIREN`, `CLEARING`, `NO_SOUND`, `HELD`, `RESTARTING`, `STATE_DOWN` | the warning state decided on QNX |
| `since_ms` | integer | time in the current state |
| `age_ms` | integer | time since the last real audio block; never hidden |
| `pattern` | `wail`, `yelp`, `hilo`, `none` | siren pattern heard |
| `trend` | `closer`, `passing`, `steady`, `unknown` | from loudness and pitch over time; `unknown` unless measured |
| `ref` | `OK`, `LOST`, `NONE` | the stereo reference used to remove the music's own sounds; `LOST` means detection runs on the raw microphone (fails toward the alert) |
| `ai` | `ON`, `OFF`, `OFFLINE` | the classifier helper; `OFFLINE` shows "AI check offline, warnings still work" |
| `side` | `right`, `left` | which way to pull over (country rule) |
| `source` | `LIVE`, `REPLAY`, `MIXED` | `REPLAY` and `MIXED` are labelled on every screen that shows them |
| `procs` | object | process ids, so a restart is visible as a new id |
| `qnx` | string | `uname` of the guest |

## Client rules (dash, iOS, Android)
1. No event or heartbeat for 1,500 ms: show LINK LOST in grey. Never keep showing the last state as if live, and never show a stale CLEAR.
2. Malformed JSON or an unknown `v`: show LINK ERROR.
3. `SIREN`: full-screen alert, the pull-over arrow for `side`, a strong haptic pattern on phones, no flashing faster than 3 times per second.
4. `STATE_DOWN` and `RESTARTING`: say so plainly; the last known state is shown only with its age.
5. `source` other than `LIVE`: a visible label on every frame.
6. Settings are requests; show QNX's answer.

## Replay files
`evidence/replays/*.jsonl` hold recorded state objects from real QNX runs, one per line, each with an added `t_ms` field (time from the start of the recording). The demo drive in the phone apps and the site replays play these and set `source` to `REPLAY`.
