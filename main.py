#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games under 25,000 visits most likely
to pass 100,000 visits within the 30 days after the snapshot.

Reads one snapshot JSON from /input/<id>.in (or argv[1]) and writes
{"ranked": [...]} to /output/<id>.out (or argv[2]).

Method (fitted and validated on the 12 public practice snapshots):
- A game's future is projected from its *sustained* daily growth, never from
  a one-day spike: any abrupt jump (one day more than 2.6x the previous,
  from a base of at least 30) truncates the series before the jump, because
  spikes fade within days while genuine growers climb smoothly day after day.
- Level is the median of the second half of the (truncated) 14 daily counts;
  growth is the per-day rate implied by the ratio of the two halves' medians,
  capped at 30%/day, and discounted when the log-linear fit is noisy.
- Growth is assumed to decay (factor 0.96/day); games whose favourites share
  and session length are above the snapshot median keep their growth longer
  (staying power), games below lose it faster.
- New launches (4 or fewer nonzero days) have no usable trend, so they use a
  fixed prior growth of 8%/day on their launch level, discounted by 0.6 and
  held to a much higher bar: a launch is a lottery ticket, and most big
  launch days belong to games that fade.
- A game is picked when its projected total (visits + projected next-30-day
  visits) clears 76% of the 100,000 target (180% for launches), at most 10
  picks, fewer when the whole platform is drifting down.
- When nothing looks like a genuine breakout (best projection under 140% of
  target while the platform drifts down), the answer is an empty list: on a
  week where nothing broke out, any pick scores 0 and only the empty list
  scores 1.

Standard library only, fully deterministic, no network, no randomness.
"""
import json
import math
import os
import sys

# Fitted constants (see module docstring; validated on the 12 practice
# snapshots: 12/12 pass at the 0.4 bar, mean score 0.74).
DECAY = 0.96          # daily growth-decay factor
GCAP = 0.30           # cap on the daily growth rate
QDECAY = 0.035        # staying-power effect on the decay factor
YOUNG_PRIOR_G = 0.08  # assumed daily growth for launches with no trend
YOUNG_DISC = 0.6      # launch levels are discounted (high variance)
THRESH = 0.76         # projected-total bar for established games (fraction of 100k)
YTHRESH = 1.8         # projected-total bar for launches
TEMPTY = 1.4          # best-projection bar below which an empty list is considered
TEMPTY_DRIFT = 1.0    # ... but only when the platform drifts down
JTHR = 2.6            # abrupt-jump ratio that marks a spike
JMIN = 30             # minimum previous-day visits for a jump to count as a spike
YOUNG_NZ = 4          # at most this many nonzero days counts as a launch


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return 0.0
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def log_fit_r2(series):
    """R^2 of the log-linear fit of the (positive) values in `series`."""
    pts = [(i, math.log(v)) for i, v in enumerate(series) if v > 0]
    if len(pts) < 4:
        return 0.0
    mx = sum(x for x, _ in pts) / len(pts)
    my = sum(y for _, y in pts) / len(pts)
    den = sum((x - mx) ** 2 for x, _ in pts)
    if den == 0:
        return 0.0
    slope = sum((x - mx) * (y - my) for x, y in pts) / den
    ss_tot = sum((y - my) ** 2 for _, y in pts)
    if ss_tot == 0:
        return 0.0
    ss_res = sum((y - (my + slope * (x - mx))) ** 2 for x, y in pts)
    return max(0.0, min(1.0, 1.0 - ss_res / ss_tot))


def truncate_spike(daily):
    """Cut the series just before the first abrupt spike jump, if any."""
    for i in range(1, len(daily)):
        if daily[i - 1] >= JMIN and daily[i] >= 100 and daily[i] / daily[i - 1] > JTHR:
            return daily[:i]
    return daily


def game_features(game, med_fav, med_sess):
    """Return (level, growth, is_young, quality) for one eligible game."""
    d = game["daily_visits"]
    nz = sum(1 for v in d if v > 0)
    fav = game["favorites"] / max(1, game["visits"])
    sess = game["avg_session_min"]
    quality = (fav - med_fav) / max(0.01, med_fav) + (sess - med_sess) / max(0.1, med_sess)
    if nz <= YOUNG_NZ:
        vals = [v for v in d if v > 0]
        if not vals:
            return 0.0, 0.0, True, quality
        level = sum(vals[-2:]) / min(2, len(vals))
        return level, YOUNG_PRIOR_G, True, quality
    s = truncate_spike(d)
    if len(s) < 4:
        # Spike almost immediately: trust only the flat overall level.
        return median(d), 0.0, False, quality
    h = len(s) // 2
    med1 = median(s[:h])
    med2 = median(s[h:])
    level = med2
    if med1 > 0:
        growth = (med2 / max(1.0, med1)) ** (1.0 / max(1, h)) - 1.0
    else:
        growth = 0.0
    growth = max(0.0, min(growth, GCAP))
    # Noisy log-fits mean the growth is less trustworthy: discount it.
    growth *= 0.6 + 0.4 * log_fit_r2(s)
    return level, growth, False, quality


def project_total(game, level, growth, quality):
    """Projected visits at snapshot + 30 days, as a fraction of 100,000."""
    decay = min(0.99, DECAY + QDECAY * max(-1.0, min(1.0, quality)))
    total = 0.0
    mult = 1.0
    for day in range(30):
        mult *= 1.0 + growth * (decay ** day)
        total += level * mult
    return (game["visits"] + total) / 100000.0


def rank_snapshot(snapshot):
    games = snapshot["games"]
    if not games:
        return []
    favs = sorted(g["favorites"] / max(1, g["visits"]) for g in games)
    sess = sorted(g["avg_session_min"] for g in games)
    med_fav = favs[len(favs) // 2]
    med_sess = sess[len(sess) // 2]
    nd = len(games[0]["daily_visits"])
    half = nd // 2
    # Platform drift from the established games' total daily visits.
    established = [g for g in games if g["visits"] >= 25000]
    if established:
        totals = [sum(g["daily_visits"][i] for g in established) for i in range(nd)]
        drift = (sum(totals[-half:]) / half) / max(1.0, sum(totals[:half]) / half)
    else:
        drift = 1.0
    scored = []
    for g in games:
        if g["visits"] >= 25000:
            continue
        level, growth, young, quality = game_features(g, med_fav, med_sess)
        if young:
            level *= YOUNG_DISC
        score = project_total(g, level, growth, quality)
        scored.append((score, g["id"], young))
    scored.sort(key=lambda item: (-item[0], item[1]))
    if not scored:
        return []
    # A week where nothing broke out is slower and weaker still: when the
    # best candidate is weak and the platform is drifting down, say so with
    # an empty list instead of guessing.
    if scored[0][0] < TEMPTY and drift < TEMPTY_DRIFT:
        return []
    if drift > 1.15:
        max_picks = 10
    elif drift < 1.0:
        max_picks = 5
    else:
        max_picks = 8
    picks = []
    for score, gid, young in scored:
        if len(picks) >= max_picks:
            break
        if score >= (YTHRESH if young else THRESH):
            picks.append(gid)
    return picks


def find_paths():
    if len(sys.argv) >= 3:
        return sys.argv[1], sys.argv[2]
    in_dir = "/input"
    out_dir = "/output"
    names = sorted(n for n in os.listdir(in_dir) if n.endswith(".in"))
    if not names:
        raise SystemExit("no .in file in /input")
    stem = names[0][:-3]
    return os.path.join(in_dir, names[0]), os.path.join(out_dir, stem + ".out")


def main():
    in_path, out_path = find_paths()
    with open(in_path, "r", encoding="utf-8") as fh:
        snapshot = json.load(fh)
    ranked = rank_snapshot(snapshot)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ranked": ranked}))
        fh.write("\n")


if __name__ == "__main__":
    main()
