"""NBA: does the closing spread already price rest? Uses data/nba/games.csv + data/nba/lines.csv.

lines.csv holds ESPN closing lines (spread_home < 0 means the home team is favoured).
Home covers when (home score - away score) + spread_home > 0. Pushes are dropped.
Also: opener-to-close movement (where an opening spread is recorded) and the totals market.
"""
import numpy as np
import pandas as pd

from common import ROOT

g = pd.read_csv(ROOT / "data" / "nba" / "games.csv", parse_dates=["date"])
l = pd.read_csv(ROOT / "data" / "nba" / "lines.csv")
g = g.dropna(subset=["hs", "as_"]).sort_values("date").reset_index(drop=True)

# rest days per team, computed on the full schedule (regular season + playoffs) before joining lines
last = {}
hr, ar = [], []
for d, s, h, a in zip(g.date, g.season, g.home, g.away):
    for team, out in ((h, hr), (a, ar)):
        prev = last.get((s, team))
        out.append((d - prev).days if prev is not None else np.nan)
        last[(s, team)] = d
g["h_rest"], g["a_rest"] = hr, ar

m = g.merge(l, on="espn_id")
m = m[(m.stype == 2) & (m.neutral == 0)].dropna(subset=["h_rest", "a_rest", "spread_home"]).copy()
m["margin"] = m.hs - m.as_
m["ats"] = m.margin + m.spread_home            # > 0 home covers
m["tot"] = m.hs + m.as_
print(f"regular-season games with a closing spread: {len(m):,}  seasons {m.season.min()}-{m.season.max()}")


def rate(k, n):
    se = np.sqrt(k / n * (1 - k / n) / n) if n else float("nan")
    return f"{100*k/n:5.1f}% (n={n:,}, se {100*se:.1f})"


np_ = m[m.ats != 0]
print("\n=== 1. BASELINES against the closing spread (pushes excluded) ===")
print("  home team covers:", rate(int((np_.ats > 0).sum()), len(np_)))
fav = np_[np_.spread_home != 0]
fav_cov = np.where(fav.spread_home < 0, fav.ats > 0, fav.ats < 0)
print("  favourite covers:", rate(int(fav_cov.sum()), len(fav)))
print(f"  closing spread error: mean {m.ats.mean():+.2f}, sd {m.ats.std():.2f} points")
t = m[m.tot != m.total]
print("  over hits:", rate(int((t.tot > t.total).sum()), len(t)), f"; total error mean {(m.tot-m.total).mean():+.2f}, sd {(m.tot-m.total).std():.2f}")
print(f"  push rate on the spread: {100*(m.ats==0).mean():.2f}% ; share of closing spreads on a half point: {100*((m.spread_home*2)%2==1).mean():.0f}%")

print("\n=== 2. REST against the closing spread ===")
hb, ab = np_.h_rest == 1, np_.a_rest == 1
s = np_[hb & ~ab]
print("  home on a back-to-back, away rested: home covers", rate(int((s.ats > 0).sum()), len(s)), f"| avg closing home spread {s.spread_home.mean():+.2f}")
s = np_[ab & ~hb]
print("  away on a back-to-back, home rested: home covers", rate(int((s.ats > 0).sum()), len(s)), f"| avg closing home spread {s.spread_home.mean():+.2f}")
s = np_[~ab & ~hb]
print("  neither on a back-to-back:           home covers", rate(int((s.ats > 0).sum()), len(s)), f"| avg closing home spread {s.spread_home.mean():+.2f}")
k = int((np_[hb & ~ab].ats < 0).sum() + (np_[ab & ~hb].ats > 0).sum())
n = int((hb & ~ab).sum() + (ab & ~hb).sum())
print("  betting AGAINST the team on a back-to-back (opponent rested):", rate(k, n), "  break-even at -110 is 52.38%")
adv = np_.h_rest - np_.a_rest
k = int((np_[adv >= 2].ats > 0).sum() + (np_[adv <= -2].ats < 0).sum()); n = int((adv.abs() >= 2).sum())
print("  team with 2+ more rest days covers:", rate(k, n))

# regression of the ATS residual on rest flags: anything left over after the market's price?
X = np.column_stack([np.ones(len(m)), (m.h_rest == 1).astype(float), (m.a_rest == 1).astype(float)])
y = m.ats.to_numpy(float)
beta, *_ = np.linalg.lstsq(X, y, rcond=None)
resid = y - X @ beta
se = np.sqrt(np.diag(np.linalg.inv(X.T @ X) * resid.var(ddof=3)))
print(f"  points left on the table after the closing spread: home b2b {beta[1]:+.2f} (se {se[1]:.2f}), away b2b {beta[2]:+.2f} (se {se[2]:.2f})")
# how much the market itself moves the spread for a back-to-back (controlling nothing: raw averages above)

print("\n=== 3. OPENER TO CLOSE (games with an opening spread recorded) ===")
o = m.dropna(subset=["spread_home_open"]).copy()
o["move"] = o.spread_home - o.spread_home_open            # negative = moved toward the home team
print(f"  games: {len(o):,}; spread moved at all: {100*(o.move!=0).mean():.0f}%; mean absolute move {o.move.abs().mean():.2f} points; moved 1+ point: {100*(o.move.abs()>=1).mean():.0f}%; 2+ points: {100*(o.move.abs()>=2).mean():.0f}%")
err_open = (o.margin + o.spread_home_open).abs().mean()
err_close = (o.margin + o.spread_home).abs().mean()
print(f"  mean absolute error: opener {err_open:.3f}, closer {err_close:.3f} points  (rmse {np.sqrt(((o.margin+o.spread_home_open)**2).mean()):.3f} vs {np.sqrt(((o.margin+o.spread_home)**2).mean()):.3f})")
# bet the side the line moved toward, at the OPENING number (what an early bettor who was right got)
mv = o[o.move.abs() >= 1]
ats_open = mv.margin + mv.spread_home_open
win = np.where(mv.move < 0, ats_open > 0, ats_open < 0)
push = ats_open == 0
print("  side the line moved toward by 1+ points, graded at the OPENING spread:", rate(int(win[~push].sum()), int((~push).sum())))
ats_close = mv.margin + mv.spread_home
win = np.where(mv.move < 0, ats_close > 0, ats_close < 0)
push = ats_close == 0
print("  same side, graded at the CLOSING spread (chasing the move late):     ", rate(int(win[~push].sum()), int((~push).sum())))
win = np.where(mv.move < 0, ats_close < 0, ats_close > 0)
print("  fading the move at the CLOSING spread:                               ", rate(int(win[~push].sum()), int((~push).sum())))
# how many closing-spread points is one point of spread worth in win probability? (for CLV in points)
sd = m.ats.std()
print(f"\n=== 4. VALUE OF A POINT ===\n  sd of margin around the closing spread: {sd:.2f}; density at zero ~ {1/(sd*np.sqrt(2*np.pi))*100:.2f}% per point")
whole = m[(m.spread_home * 2) % 2 == 0]
print(f"  closing spread on a whole number (n={len(whole):,}): exact push {100*(whole.ats==0).mean():.2f}%; lands 1 point either side {100*(whole.ats.abs()==1).mean()/2:.2f}% per side; 2 points {100*(whole.ats.abs()==2).mean()/2:.2f}% per side")
half = m[(m.spread_home * 2) % 2 == 1]
print(f"  closing spread on a half point (n={len(half):,}): lands half a point either side {100*(half.ats.abs()==0.5).mean()/2:.2f}% per side; 1.5 points {100*(half.ats.abs()==1.5).mean()/2:.2f}% per side")
print("  reading: each single margin next to the spread happens about 3 to 3.6% of the time, so a half point of NBA spread is worth about 1.5 to 1.8 points of win probability")
