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
Prototype, not for real-world use.
"""
from __future__ import annotations

BLOCK_S = 1024 / 16000
GUARD_S = 1.0           # the crossing's interval is an estimate (ml/trend/README.md)
SPAN_S = 10.0           # seconds either side of the crossing that are scored
MIN_BLOCKS = 8          # a side of a clip is scorable with at least this many SIREN blocks
CLIP_MAJORITY = 0.5     # a scorable side passes when more than half its blocks read right
MIN_SCORABLE = 4        # pass-by sides needed for any verdict (else INCONCLUSIVE)
SIDE_PASS = 0.7         # share of scorable sides that must pass, per side
WRONG_MAX = 0.15        # wrong-direction share, pooled over every scored pass-by block
CONTROL_CLOSER_MAX = 0.10  # closer share of SIREN blocks, pooled over every control clip
CONTROL_CLIP_MAX = 0.25    # ...and in any one control clip with at least MIN_BLOCKS SIREN blocks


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


def score(pass_by: dict, controls: dict) -> dict:
    """pass_by: clip -> (blocks, t_lo, t_hi); controls: clip -> blocks. Returns the counts and
    the verdict, PASS, FAIL or INCONCLUSIVE (INCONCLUSIVE counts as a fail for the product)."""
    out = {"clips": {}, "controls": {}}
    a_scorable = a_pass = r_scorable = r_pass = 0
    scored = wrong = 0
    for clip, (blocks, t_lo, t_hi) in sorted(pass_by.items()):
        approach, recede = sides(blocks, t_lo, t_hi)
        row = {"approach_blocks": len(approach), "approach_closer": approach.count("closer"),
               "approach_passing": approach.count("passing"), "recede_blocks": len(recede),
               "recede_passing": recede.count("passing"), "recede_closer": recede.count("closer")}
        scored += len(approach) + len(recede)
        wrong += row["approach_passing"] + row["recede_closer"]
        if len(approach) >= MIN_BLOCKS:
            a_scorable += 1
            row["approach_ok"] = row["approach_closer"] > CLIP_MAJORITY * len(approach)
            a_pass += row["approach_ok"]
        if len(recede) >= MIN_BLOCKS:
            r_scorable += 1
            row["recede_ok"] = row["recede_passing"] > CLIP_MAJORITY * len(recede)
            r_pass += row["recede_ok"]
        out["clips"][clip] = row
    c_siren = c_closer = 0
    clip_bad = []
    for clip, blocks in sorted(controls.items()):
        siren = [t for s, t in blocks if s == "SIREN"]
        closer = siren.count("closer")
        c_siren += len(siren)
        c_closer += closer
        out["controls"][clip] = {"siren_blocks": len(siren), "closer": closer,
                                 "passing": siren.count("passing"), "steady": siren.count("steady")}
        if len(siren) >= MIN_BLOCKS and closer > CONTROL_CLIP_MAX * len(siren):
            clip_bad.append(clip)
    out.update({"approach_scorable": a_scorable, "approach_pass": a_pass,
                "recede_scorable": r_scorable, "recede_pass": r_pass,
                "scored_blocks": scored, "wrong_blocks": wrong,
                "control_siren_blocks": c_siren, "control_closer_blocks": c_closer,
                "control_clips_over": clip_bad})
    if a_scorable < MIN_SCORABLE or r_scorable < MIN_SCORABLE:
        out["verdict"] = "INCONCLUSIVE"
        return out
    ok = (a_pass >= SIDE_PASS * a_scorable and r_pass >= SIDE_PASS * r_scorable
          and wrong <= WRONG_MAX * scored
          and c_closer <= CONTROL_CLOSER_MAX * max(1, c_siren) and not clip_bad)
    out["verdict"] = "PASS" if ok else "FAIL"
    return out
