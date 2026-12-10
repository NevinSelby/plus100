"""NBA totals: rest, pace and line movement against the closing total.

Uses data/nba/games.csv + data/nba/lines.csv (ESPN-listed retail closing lines).
'Pace' has no possessions column in these files, so the proxy is each team's average
combined score over its previous 10 games of the season (known before tip-off).
Run from the repo root:  .venv/bin/python docs/research/pro-strategy-scripts/nba_totals.py
"""
import numpy as np
import pandas as pd

from common import ROOT

g = pd.read_csv(ROOT / "data" / "nba" / "games.csv", parse_dates=["date"])
l = pd.read_csv(ROOT / "data" / "nba" / "lines.csv")
g = g.dropna(subset=["hs", "as_"]).sort_values("date").reset_index(drop=True)
g["tot"] = g.hs + g.as_

last, hist = {}, {}
hr, ar, hp, ap = [], [], [], []
for d, s, h, a, t in zip(g.date, g.season, g.home, g.away, g.tot):
    for team, rest_out, pace_out in ((h, hr, hp), (a, ar, ap)):
        prev = last.get((s, team))
        rest_out.append((d - prev).days if prev is not None else np.nan)
        hh = hist.setdefault((s, team), [])
        pace_out.append(np.mean(hh[-10:]) if len(hh) >= 10 else np.nan)
    for team in (h, a):
        last[(s, team)] = d
        hist[(s, team)].append(t)
g["h_rest"], g["a_rest"], g["h_pace"], g["a_pace"] = hr, ar, hp, ap

m = g.merge(l, on="espn_id")
m = m[(m.stype == 2)].dropna(subset=["total", "h_rest", "a_rest"]).copy()
m["err"] = m.tot - m.total                     # > 0 over
print(f"regular-season games with a closing total: {len(m):,}  seasons {m.season.min()}-{m.season.max()}")


def line(lab, d):
    d = d[d.err != 0]
    k, n = int((d.err > 0).sum()), len(d)
    se = np.sqrt(k / n * (1 - k / n) / n)
    print(f"  {lab:<58} over {100*k/n:5.1f}% (n={n:,}, se {100*se:.1f})  actual minus line {d.err.mean():+.2f} (se {d.err.std()/np.sqrt(n):.2f})  avg closing total {d.total.mean():.1f}")


print("\n=== 1. REST AND THE TOTAL (break-even at -110 is 52.38% either way) ===")
line("all games", m)
hb, ab = m.h_rest == 1, m.a_rest == 1
line("neither team on a back-to-back", m[~hb & ~ab])
line("exactly one team on a back-to-back", m[hb ^ ab])
line("both teams on a back-to-back", m[hb & ab])
line("both teams with 3+ days of rest", m[(m.h_rest >= 3) & (m.a_rest >= 3)])

print("\n=== 2. RECENT SCORING ENVIRONMENT (average combined score in each team's previous 10 games) ===")
p = m.dropna(subset=["h_pace", "a_pace"]).copy()
p["env"] = (p.h_pace + p.a_pace) / 2
p["gap"] = p.env - p.total                     # recent scoring minus the closing total
print(f"  correlation of the closing total with the recent-scoring proxy: {np.corrcoef(p.env, p.total)[0,1]:.2f} (n={len(p):,})")
for lo, hi, lab in ((-99, -6, "recent games 6+ points BELOW the closing total"), (-6, -2, "2 to 6 below"), (-2, 2, "within 2"), (2, 6, "2 to 6 above"), (6, 99, "recent games 6+ points ABOVE the closing total")):
    line(lab, p[(p.gap >= lo) & (p.gap < hi)])

print("\n=== 3. OPENER TO CLOSE ON THE TOTAL (games with an opening total recorded) ===")
o = m.dropna(subset=["total_open"]).copy()
o["move"] = o.total - o.total_open
print(f"  games: {len(o):,}; moved at all {100*(o.move != 0).mean():.0f}%; mean absolute move {o.move.abs().mean():.2f} points; moved 2+ {100*(o.move.abs() >= 2).mean():.0f}%; 4+ {100*(o.move.abs() >= 4).mean():.0f}%")
print(f"  mean absolute error: opener {(o.tot - o.total_open).abs().mean():.3f}, closer {(o.tot - o.total).abs().mean():.3f} points")
for thr in (2, 4):
    mv = o[o.move.abs() >= thr]
    side = np.sign(mv.move)                    # +1 the total went up: the 'steam' side is the over
    at_open = side * (mv.tot - mv.total_open)
    at_close = side * (mv.tot - mv.total)
    for lab, v in (("at the OPENING total", at_open), ("at the CLOSING total", at_close)):
        v = v[v != 0]
        k, n = int((v > 0).sum()), len(v)
        print(f"  side the total moved toward by {thr}+ points, graded {lab}: {100*k/n:5.1f}% (n={n:,}, se {100*np.sqrt(k/n*(1-k/n)/n):.1f})")
