# State protocol (QNX bridge to dash and phones), version 1

The QNX `bridge` process serves the warning state. QNX can decide the warning without a connected client. The dash and the phones need a working connection and bridge to show the current state.

## Port

The bridge listens on HTTP port 8080 inside the QNX guest.
The launcher (`tools/qemu/run-po.sh`) forwards Mac loopback port 8090 (127.0.0.1 only) to guest port 8080.
Clients connect to the Mac, or to a forward bound to an address they can reach. The default client port is 8090.

## Pairing

Reading state needs no code. Never send a pairing code on a GET request.
Clients send `Authorization: Bearer <code>` on `POST /settings`.
The bridge compares the code in constant time.
A wrong or missing code normally gets 401 after a 1 second hold. The answer can be immediate, to keep a connection slot free.
A correct code passes the pairing check when it is compared. It can still get 429 while the cap is active (below).
If the bridge has no pairing code set, every settings request gets 403.
The bridge can answer a settings request with 429 for up to 1 second after wrong codes. The wrong codes can come from any device, the 429 can come even to a correct code, and repeated wrong codes can renew it.
Clients SHOULD wait 1 second after a 429 and send that request once more. After a second 429, they show "The car is busy. Try again in a second."
Clients never send a settings request again by themselves after 401 or 403.

Clients accept codes of 1 to 32 characters from `[A-Za-z0-9-]`.
Generated codes use eight characters from an unambiguous uppercase alphabet.

Clients accept these QR and link payloads:

- `http://host:port/?pair=CODE`
- `pullover://pair?url=<encoded http url>&code=CODE`
- `http://host:port`

A bare URL allows reading. Disable its settings controls and show "Ask the operator for the pairing code and enter it in Setup."
If the dash has a code in Setup, its QR contains the URL with `?pair=CODE`. Otherwise the QR contains the bare URL.
Keep the code out of every URL the dash logs or sends, except the QR payload.

## Car address

Use `http` only. Refuse `https` because the bridge serves no TLS.
Allow only these hosts:

- Loopback (`localhost`, `127.0.0.0/8`, `::1`).
- RFC 1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`).
- Link-local (`169.254.0.0/16`, `fe80::/10`).
- IPv6 unique local (`fd00::/8`).
- Names ending in `.local`.

Refuse any other host with a plain reason.

## Endpoints
- `GET /state` : Server-Sent Events stream (`text/event-stream`). One `state` event on every change, and named `heartbeat` events at the bridge's configured interval.
- `GET /state.json` : the latest state object once (for polling clients and tests).
- `GET /health` : `200 ok` with a JSON body `{"v":1,"boot_id":"...","uptime_ms":N}`.
- `POST /settings` : a request, never a command. Body `{"v":1,"side":"right"|"left"}`. Reply `202` with `{"accepted":true|false,"reason":"..."}`. QNX may refuse (for example while a warning is active). `429` ("too many wrong codes; try again in a second") can come even with the right code, for up to a second after wrong codes from any device (all devices behind the QEMU forward share one address): wait a second and send again. Inside the guest, `pullover` takes side requests only from root and from the bridge (the process that wrote the key in `/po_bkey`, sending that key) (`docs/SECURITY.md`).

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

Every field in the table is required, including `procs` and `qnx`. Clients ignore extra fields.

| Field | Values | Meaning |
|---|---|---|
| `v` | 1 | protocol version; clients refuse other versions and show LINK ERROR |
| `seq` | nonnegative integer | increases with each emitted state object and is reinitialized when the bridge starts. A client that sees it go backwards without a new `boot_id` shows LINK ERROR |
| `boot_id` | nonempty string | changes when `pullover` restarts |
| `state` | `INCONCLUSIVE`, `LISTENING`, `SIREN`, `CLEARING`, `NO_SOUND`, `HELD`, `RESTARTING`, `STATE_DOWN` | the warning state decided on QNX |
| `since_ms` | nonnegative integer | time in the current state |
| `age_ms` | nonnegative integer | a protocol field: time since the last real audio block. Public replay displays use freshness words instead of the number |
| `pattern` | `wail`, `yelp`, `hilo`, `none` | siren pattern heard |
| `trend` | `closer`, `passing`, `steady`, `unknown` | whether the siren is getting louder (`closer`), quieter (`passing`) or neither (`steady`), from one microphone's siren-band level, never a distance. Only under `SIREN` and `CLEARING`; `unknown` under every other state and whenever the trend is off. It never raises, holds or clears a warning. Each word is sent only if its own part of the pre-registered test passed (`docs/PREREG-AMENDMENT-2026-12-12-trend.md`, `-trend-2.md`, `-trend-3.md`); a word that did not pass is sent as `unknown` |
| `ref` | `OK`, `LOST`, `NONE` | the stereo reference used to remove the music's own sounds; `LOST` means detection runs on the raw microphone (fails toward the alert) and shows "Stereo reference lost. Using unfiltered input" |
| `ai` | `ON`, `OFF`, `OFFLINE` | the classifier helper; `OFFLINE` shows "AI check offline. The audio detector runs without it" |
| `side` | `right`, `left` | which way to pull over (country rule) |
| `source` | `LIVE`, `REPLAY`, `MIXED`, `NONE` | `REPLAY` and `MIXED` are labelled on every screen that shows them. `NONE` means no input is selected (the microphone process has no source); clients show it as "No input" |
| `procs` | object with nonnegative integer values | process ids, so a restart is visible as a new id |
| `qnx` | string | selected `uname` fields of the guest (system, node, release, machine) |

Before the bridge has read one state from `pullover`, it sends `state` `STATE_DOWN`, `boot_id` `none`, `ai` `OFFLINE`, `ref` `NONE` and `source` `NONE`. `age_ms` then counts from the bridge's start. After a first read it keeps the last known fields under `STATE_DOWN`.

## Link rules

Show LINK LOST after 1500 ms with no state frame or heartbeat. Do not show a stale clear state.
A valid frame clears LINK LOST, even if it is identical to the last frame.
A heartbeat clears LINK LOST. Show CONNECTING if the current stream has yet to provide a state.

Show LINK ERROR for any of these:

- A frame that fails to parse, an unsupported `v`, or a missing required field.
- A lower `seq` with the same `boot_id`.
- The same `boot_id` and `seq` with different values in the state table.
- A non-200 response to a state read, a `/state` Content-Type other than `text/event-stream`, or a redirect.

A client SHOULD also show LINK ERROR for a frame with a `boot_id` that the client saw replaced by another `boot_id`.
A boot that ended does not come back, so such a frame is old or replayed data. The `should_links` vectors cover this rule.

On the web dash, `redirect: 'error'` blocks redirects, but the browser reports both a blocked redirect and an unreachable bridge as a `TypeError` before headers arrive, so a fetch failure before headers counts as no data toward LINK LOST.

Close the stream on LINK ERROR. Wait before reconnecting and back off after repeated failures.
Silence, heartbeats and later frames on the failed stream leave LINK ERROR in place.
Only the first valid state frame on a new stream clears LINK ERROR.

## Display rules

- For SIREN, show a full-screen alert and the arrow for `side` (the pull-over side setting, not a direction to the siren). Use strong phone haptics. Flash at most three times per second.
- For STATE_DOWN or RESTARTING, show the last known state only with its age.
- Keep the source label on a recalled alert during a link fault. Use REPLAY, LIVE, MIXED or PLACEHOLDER.
- Keep PLACEHOLDER on each saved drive-log entry from placeholder demo data.
- Label displayed replay and mixed input. Show the bridge's answer to a settings request.

## Replay files
`evidence/replays/*.jsonl` hold recorded state objects from QNX runs, one per line, in their recorded order. The archived files still carry an added `t_ms` field (the Mac's receive time from the start of the recording) and the bridge's `since_ms` and `age_ms`. The demo drive in the phone apps and the site replays play these and set `source` to `REPLAY`.
