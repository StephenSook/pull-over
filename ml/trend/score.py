#!/usr/bin/env python3
"""The trend's scorer (docs/PREREG-AMENDMENT-2026-12-12-trend.md), shared by the host
evaluation and the counted runs. Standard library only.

A clip's blocks are numbered from its first sample: block k holds samples k*1024 to
k*1024+1023, so it spans [k * 0.064, (k + 1) * 0.064) seconds of the clip. Only blocks whose
state is SIREN are scored (the trend word shows under the arrow only then).

  approach blocks: SIREN, the block ends at or before t_lo - GUARD_S and starts at or after
                   t_lo - SPAN_S
  recede blocks:   SIREN, the block starts at or after t_hi + GUARD_S and ends at or before
                   t_hi + SPAN_S

where [t_lo, t_hi] is the clip's crossing from ml/trend/truth.csv. The crossing says where the
vehicle was only while it passes along the road in front of the microphones; further away
(a turn, another street) the recording does not say where it went, so only SPAN_S either
side counts.

Each word is decided on its own (a word that fails is never published; see
src/core/tuning.hpp kTrendShow*):
  closer   at least MIN_SIDES scorable approach sides, every one passing (closer in more than
           half its blocks); recede blocks reading closer at most WRONG_MAX of all recede
           blocks; control SIREN blocks reading closer at most CONTROL_MAX pooled and at most
           CONTROL_CLIP_MAX in any control with at least MIN_BLOCKS SIREN blocks.
  passing  the same with recede sides, approach blocks reading passing, and controls reading
           passing.
  steady   only if closer and passing both pass, and control SIREN blocks reading steady are
           at least STEADY_MIN pooled (no control SIREN block: INCONCLUSIVE).
A side is scorable with at least MIN_BLOCKS blocks. Fewer than MIN_SIDES scorable sides, or no
scored block on the other side or in the controls (a share of nothing proves nothing), is
INCONCLUSIVE for that word, which counts as a fail.
Prototype, not for real-world use.
"""
from __future__ import annotations

BLOCK_S = 1024 / 16000
GUARD_S = 1.0           # the crossing's interval is an estimate (ml/trend/README.md)
SPAN_S = 10.0           # seconds either side of the crossing that are scored
MIN_BLOCKS = 8          # a side of a clip is scorable with at least this many SIREN blocks
MIN_SIDES = 2           # scorable sides a word needs for any verdict (else INCONCLUSIVE)
CLIP_MAJORITY = 0.5     # a scorable side passes when more than half its blocks read right
WRONG_MAX = 0.15        # the word on the other side, share of all that side's scored blocks
CONTROL_MAX = 0.10      # the word on control SIREN blocks, pooled over every control
CONTROL_CLIP_MAX = 0.25  # ...and in any one control with at least MIN_BLOCKS SIREN blocks
STEADY_MIN = 0.5        # steady on control SIREN blocks, pooled


def sides(blocks, t_lo, t_hi):
    """blocks: list of (state, trend) per clip block. Returns (approach, recede) trend lists."""
    approach, recede = [], []
    for k, (state, trend) in enumerate(blocks):
        if state != "SIREN":
            continue
        start, end = k * BLOCK_S, (k + 1) * BLOCK_S
        if t_lo - SPAN_S <= start and end <= t_lo - GUARD_S:
            approach.append(trend)
        elif t_hi + GUARD_S <= start and end <= t_hi + SPAN_S:
            recede.append(trend)
    return approach, recede


def _word(word, own, other, controls):
    """own: the scorable-or-not sides where the word is right; other: the blocks of the sides
    where it is wrong; controls: clip -> SIREN trend list."""
    scorable = [s for s in own if len(s) >= MIN_BLOCKS]
    passed = sum(1 for s in scorable if s.count(word) > CLIP_MAJORITY * len(s))
    wrong = sum(s.count(word) for s in other)
    scored_other = sum(len(s) for s in other)
    c_all = sum(len(s) for s in controls.values())
    c_word = sum(s.count(word) for s in controls.values())
    c_over = sorted(c for c, s in controls.items() if len(s) >= MIN_BLOCKS and s.count(word) > CONTROL_CLIP_MAX * len(s))
    out = {"scorable_sides": len(scorable), "passing_sides": passed, "wrong_blocks": wrong,
           "other_side_blocks": scored_other, "control_blocks": c_word, "control_siren_blocks": c_all,
           "controls_over": c_over}
    if len(scorable) < MIN_SIDES or scored_other == 0 or c_all == 0:
        out["verdict"] = "INCONCLUSIVE"
    elif (passed == len(scorable) and wrong <= WRONG_MAX * scored_other
          and c_word <= CONTROL_MAX * c_all and not c_over):
        out["verdict"] = "PASS"
    else:
        out["verdict"] = "FAIL"
    return out


def score(pass_by: dict, controls: dict) -> dict:
    """pass_by: clip -> (blocks, t_lo, t_hi); controls: clip -> blocks (state, trend).
    Returns per-clip counts and a verdict per word: PASS, FAIL or INCONCLUSIVE."""
    out = {"clips": {}, "controls": {}}
    approach_sides, recede_sides = [], []
    for clip, (blocks, t_lo, t_hi) in sorted(pass_by.items()):
        approach, recede = sides(blocks, t_lo, t_hi)
        approach_sides.append(approach)
        recede_sides.append(recede)
        out["clips"][clip] = {
            "approach_blocks": len(approach), "approach_closer": approach.count("closer"),
            "approach_passing": approach.count("passing"), "approach_steady": approach.count("steady"),
            "recede_blocks": len(recede), "recede_passing": recede.count("passing"),
            "recede_closer": recede.count("closer"), "recede_steady": recede.count("steady")}
    siren = {}
    for clip, blocks in sorted(controls.items()):
        s = [t for st, t in blocks if st == "SIREN"]
        siren[clip] = s
        out["controls"][clip] = {"siren_blocks": len(s), "closer": s.count("closer"),
                                 "passing": s.count("passing"), "steady": s.count("steady")}
    out["closer"] = _word("closer", approach_sides, recede_sides, siren)
    out["passing"] = _word("passing", recede_sides, approach_sides, siren)
    c_all = sum(len(s) for s in siren.values())
    c_steady = sum(s.count("steady") for s in siren.values())
    steady_ok = (out["closer"]["verdict"] == "PASS" and out["passing"]["verdict"] == "PASS"
                 and c_steady >= STEADY_MIN * c_all)
    out["steady"] = {"control_steady_blocks": c_steady, "control_siren_blocks": c_all,
                     "verdict": "INCONCLUSIVE" if c_all == 0 else "PASS" if steady_ok else "FAIL"}
    return out
