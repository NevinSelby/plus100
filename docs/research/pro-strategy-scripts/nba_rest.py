"""NBA: how many points is rest worth? Uses data/nba/games.csv (ESPN results already in the repo).

Least squares on home margin with: home court, each team's season strength (season average
margin excluding nothing, a simple control), and back-to-back indicators for each side.
No odds are in this file, so this measures the effect on the scoreboard, not whether the market prices it.
"""
import numpy as np
import pandas as pd

from common import ROOT

g = pd.read_csv(ROOT / "data" / "nba" / "games.csv", parse_dates=["date"])
g = g[(g.stype == 2) & (g.neutral == 0)].dropna(subset=["hs", "as_"]).sort_values("date").reset_index(drop=True)
g["margin"] = g.hs - g.as_
print(f"regular-season non-neutral games: {len(g):,}  seasons {g.season.min()}-{g.season.max()}")

# rest days per team
last = {}
hr, ar = [], []
for d, s, h, a in zip(g.date, g.season, g.home, g.away):
    for team, out in ((h, hr), (a, ar)):
        prev = last.get((s, team))
        out.append((d - prev).days if prev is not None else np.nan)
        last[(s, team)] = d
g["h_rest"], g["a_rest"] = hr, ar
g = g.dropna(subset=["h_rest", "a_rest"])

# season strength control: team's average margin over the season (home and away)
tm = pd.concat([g[["season", "home", "margin"]].rename(columns={"home": "t"}),
                g[["season", "away", "margin"]].assign(margin=-g.margin).rename(columns={"away": "t"})])
st = tm.groupby(["season", "t"]).margin.mean()
g["h_str"] = [st[(s, t)] for s, t in zip(g.season, g.home)]
g["a_str"] = [st[(s, t)] for s, t in zip(g.season, g.away)]

h_b2b = (g.h_rest == 1).astype(float)
a_b2b = (g.a_rest == 1).astype(float)
h_long = (g.h_rest >= 3).astype(float)
a_long = (g.a_rest >= 3).astype(float)
X = np.column_stack([np.ones(len(g)), g.h_str - g.a_str, h_b2b, a_b2b, h_long, a_long])
y = g.margin.to_numpy(float)
beta, *_ = np.linalg.lstsq(X, y, rcond=None)
resid = y - X @ beta
cov = np.linalg.inv(X.T @ X) * resid.var(ddof=X.shape[1])
se = np.sqrt(np.diag(cov))
for name, b, s in zip(("home court (both on 2 days rest)", "strength difference", "home team on back-to-back",
                       "away team on back-to-back", "home team 3+ days rest", "away team 3+ days rest"), beta, se):
    print(f"  {name:34s} {b:+.2f} points (se {s:.2f})")
print(f"  residual sd of margin: {resid.std():.1f} points; n={len(g):,}")
print(f"  share of team-games on a back-to-back: home {h_b2b.mean()*100:.1f}%, away {a_b2b.mean()*100:.1f}%")
both = (h_b2b == 1) & (a_b2b == 1)
print(f"  raw home win rate: all {100*(g.margin>0).mean():.1f}%; away on b2b only {100*(g.margin[(a_b2b==1)&(h_b2b==0)]>0).mean():.1f}%; "
      f"home on b2b only {100*(g.margin[(h_b2b==1)&(a_b2b==0)]>0).mean():.1f}%")
