# guest.py: exit statuses of two or more digits

`tools/guest.py` read the guest's end marker `E<tag> rc=<status>` as soon as the digits
seen so far matched. The serial console can deliver the marker in two pieces, so a status
of 11 could be read as 1. Long Night's lane LN-P5G found this on its guest (the guest
printed 11, the wrapper returned 1). The same code is in this repo.

The fix: the marker counts only once its newline has arrived (`run()` and `put_secret()`).
`tests/host/test_guest_exit_split.py` plays a stand-in console on a Unix socket that sends
the marker split after its first digit.

- `red.log`: before the fix, 11 read as 1 and 137 read as 1 (2 failed, 1 passed).
- `green.log`: after the fix, 3 passed.

Effect on earlier results: the bug could only turn one nonzero status into another nonzero
status, never into 0 and never 0 into anything else. Pull Over's checks use 0 for pass and
single-digit codes for each failure kind (`pullctl`: 1 fail, 2 inconclusive, 3 no audio),
so no recorded pass or fail changes. The on-guest `selftest` now also checks 11, 137 and
255; it runs on the next guest boot.
