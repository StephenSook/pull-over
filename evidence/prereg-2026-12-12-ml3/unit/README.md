# Lane PO-ML3 unit tests, red and green

The new host tests for the steady-tone rule (commit 53af802), run twice on the same tree:

- `green.log`: the tree as committed. `test_siren` and `test_state` exit 0.
- `red.log`: the same tree with one line changed in `src/core/state.cpp`, `may_raise = true`,
  which is the raise rule of build 3 (a steady plain tone may start a warning). Both tests
  fail: the beeper raises (`test_siren.cpp:124`), steady blocks raise in a row and with the
  hint (`test_state.cpp:246`, `:266`).

What the tests hold:

- `test_siren`, `reject_steady_beeper`: a clean 1046.5 Hz line, beeping (about 0.6 s on,
  0.425 s off, edges inside blocks) and continuous. With the rule it never raises, while its
  blocks stay siren candidates; with the flag dropped (build 3's rule) it raises.
- `test_siren`, `pure_sirens_still_raise`: sirens with no harmonic at all, in silence. A wail
  and a yelp raise on the same block with and without the rule. A pure hi-lo is held until
  its first step at or after build 3's raise, and raises by the block after that step.
- `test_state`, `steady_tone_starts_no_warning`: steady blocks start no warning in a row or
  with the hint; the first block off the line raises; steady blocks hold a warning that is
  up (no miss counted).

The whole host suite (`ctest`, 15 tests) passes with Apple clang and with GCC 11 (the
qnx-dev container); CI runs it with GCC and Clang on Ubuntu 24.04.
