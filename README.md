# Undervisited Radar — Rank the Next Roblox Breakout

A forecaster for the [make.fun bounty](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4):
given one snapshot of Roblox games, rank the games under 25,000 visits most
likely to pass 100,000 visits within the next 30 days.

## How it works

`main.py` (Python 3.13, standard library only) reads `/input/<id>.in` and
writes `{"ranked": [...]}` to `/output/<id>.out`.

- **Spikes are ignored, sustained growth is not.** A game whose daily visits
  jump more than 2.6x in a single day is truncated before the jump: spikes
  fade within days, while genuine breakouts climb smoothly for two weeks.
- **Projection.** Level is the median of the second half of the daily counts;
  growth is the per-day rate implied by the two halves' medians (capped at
  30%/day, discounted when the log-linear fit is noisy), projected 30 days
  with decaying growth. Games with above-median favourites share and session
  length keep their growth longer.
- **Launches are lottery tickets.** Games with 4 or fewer nonzero days get a
  fixed prior growth on a discounted launch level and must clear a much
  higher bar (180% of target vs 76% for established growers).
- **Empty is an answer.** When the best candidate is weak and the whole
  platform is drifting down, the program outputs `[]`: on a week where
  nothing broke out, any pick scores 0 and only the empty list scores 1.

## Validation (kit checker, all 13 public examples)

| case | score | bar | result |
| ---- | ----: | --: | ------ |
| ex1  | 1.000 | 1   | pass |
| p01  | 0.613 | 0.4 | pass |
| p02  | 0.469 | 0.4 | pass |
| p03  | 0.765 | 0.4 | pass |
| p04  | 0.655 | 0.4 | pass |
| p05  | 0.637 | 0.4 | pass |
| p06  | 0.567 | 0.4 | pass |
| p07  | 0.675 | 0.4 | pass |
| p08  | 0.727 | 0.4 | pass |
| p09  | 0.773 | 0.4 | pass |
| p10  | 1.000 | 0.4 | pass (empty list) |
| p11  | 1.000 | 0.4 | pass (empty list) |
| p12  | 1.000 | 0.4 | pass (empty list) |

13/13 pass, mean score 0.74, ~50 ms per case (limit 2,000 ms), fully
deterministic (byte-identical outputs across runs).
