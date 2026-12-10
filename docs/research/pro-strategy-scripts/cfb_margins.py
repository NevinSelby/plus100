"""College football (FBS) key numbers from data/cfb/games.csv (ESPN results, no betting lines).

Shows how often games end on each margin, to compare with the NFL key numbers. With no
closing spreads in this file, nothing here says whether the market prices these numbers.
"""
import numpy as np
import pandas as pd

from common import ROOT

g = pd.read_csv(ROOT / "data" / "cfb" / "games.csv")
g = g[(g.status == "F") & (g.home_fbs == 1) & (g.away_fbs == 1)].dropna(subset=["hs", "as_"])
mg = (g.hs - g.as_).abs().astype(int)
tot = (g.hs + g.as_)
print(f"FBS v FBS finished games: {len(g):,}  seasons {g.season.min()}-{g.season.max()}")
vc = mg.value_counts(normalize=True)
print("  share of games decided by exactly N points: " + ", ".join(f"{k}: {100*vc.get(k,0):.1f}%" for k in (3, 7, 10, 14, 4, 17, 21, 1, 6, 24, 28, 2, 8)))
print(f"  decided by 14 or more: {100*(mg>=14).mean():.1f}%; by 21 or more: {100*(mg>=21).mean():.1f}%; by 28 or more: {100*(mg>=28).mean():.1f}%; median margin {mg.median():.0f}")
print(f"  home margin (non-neutral): mean {(g[g.neutral==0].hs-g[g.neutral==0].as_).mean():+.2f} sd {(g[g.neutral==0].hs-g[g.neutral==0].as_).std():.1f}; total points mean {tot.mean():.1f} sd {tot.std():.1f}")
print(f"  overtime games: {100*(g.ot>0).mean():.1f}%")
close = mg[mg <= 10]
print(f"  within one score (8 or fewer): {100*(mg<=8).mean():.1f}%")
