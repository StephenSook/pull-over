# Shared state protocol test vectors

Clients use [vectors.json](vectors.json) to test [the state protocol](../STATE-PROTOCOL.md).
The inputs are test data.

- `pairing` gives a payload and the expected clean URL and code. A null code means read-only access.
- `addresses` gives a car URL and the expected result of checking it.
- `base_frame` is a complete state object. Each entry in `frames` starts with a fresh copy of it. Apply `omit` or the shallow `set` if present. Use `text` as the raw frame if present. Feed the frame on an open stream. If `after` names another frame, feed that frame first on the same stream.
- Each entry in `links` starts a fresh client at time zero. Feed its events in order at `at_ms`. `open` means a new stream with valid response headers. `close` means the stream ended. `frame` names a raw state frame from `frames`. `heartbeat` is a complete heartbeat. `tick` checks the clock. `http_status` and `content_type` give failed response headers.
- `should_links` has the same form as `links`. It holds the rules the protocol marks SHOULD. A client that follows such a rule runs its entries. A client that does not follow the rule skips them.
- Link results are `CONNECTING`, `LIVE`, `LOST` and `ERROR`. `LIVE` means a current state is shown. Its source can still be REPLAY, MIXED or NONE (no input selected).

| Reason ID | Meaning |
|---|---|
| `invalid_address` | The car address is empty or malformed, includes credentials, or has an invalid port. |
| `http_only` | Use HTTP. The bridge serves no TLS. |
| `host_not_allowed` | Use a loopback, private, link-local or .local address. |
| `invalid_code` | Use a pairing code of 1 to 32 letters, digits or hyphens. Supply a single code. |
