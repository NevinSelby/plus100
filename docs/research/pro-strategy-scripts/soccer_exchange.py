"""Is the Betfair Exchange closing price as good an anchor as Pinnacle's? (football-data BFE columns, 2024-25 on)"""
import numpy as np

from common import devig_multiplicative, devig_power, load_club, logloss, odds3

m = load_club(2425)
res = m.res.to_numpy()
N = len(m)
PSC, BFC, AVC, B3C, MXC = odds3(m, "PSC"), odds3(m, "BFEC"), odds3(m, "AvgC"), odds3(m, "B365C"), odds3(m, "MaxC")
PS, BF = odds3(m, "PS"), odds3(m, "BFE")
k = ~np.isnan(PSC).any(axis=1) & ~np.isnan(BFC).any(axis=1) & ~np.isnan(AVC).any(axis=1) & ~np.isnan(B3C).any(axis=1)
print(f"matches with Pinnacle, Betfair Exchange, average and Bet365 closing odds: {k.sum():,} (seasons {m.season[k].min()}..{m.season[k].max()})")
for lab, o in (("Pinnacle", PSC), ("Betfair Exchange", BFC), ("market average", AVC), ("Bet365", B3C)):
    print(f"  {lab:18s} overround {((1/o[k]).sum(axis=1)-1).mean()*100:5.2f}%  logloss power {logloss(devig_power(o[k]), res[k]):.5f}  multiplicative {logloss(devig_multiplicative(o[k]), res[k]):.5f}")
for w in (0, 0.25, 0.5, 0.75, 1):
    p = w * devig_power(PSC[k]) + (1 - w) * devig_power(BFC[k])
    print(f"  pool {w:.2f} Pinnacle + {1-w:.2f} Betfair: logloss {logloss(p, res[k]):.5f}")
d = np.abs(devig_power(PSC[k]) - devig_power(BFC[k]))
print(f"  mean absolute gap between Pinnacle and Betfair fair probabilities: {d.mean()*100:.2f} points; 95th pct {np.quantile(d, .95)*100:.2f}")
# top-down with Betfair as the anchor, bet Bet365 close / best close
oh = np.eye(3)[res]
for lab, soft in (("Bet365 close", B3C), ("best closing price", MXC)):
    kk = k & ~np.isnan(soft).any(axis=1)
    for anchor_lab, anchor in (("Betfair", BFC), ("Pinnacle", PSC)):
        ev = soft[kk] * devig_power(anchor[kk]) - 1
        r = oh[kk] * soft[kk] - 1
        s = (ev >= 0.02) & (soft[kk] <= 5)
        print(f"  anchor {anchor_lab:8s} bet {lab:18s} edge>=2%, odds<=5: n={s.sum():>5,} expected {ev[s].mean()*100:+.2f}% realised {r[s].mean()*100:+.2f}% (se {r[s].std(ddof=1)/np.sqrt(s.sum())*100:.2f})")
# 2026-27 season: no Pinnacle. What is available?
m2 = load_club(2627)
print(f"\n2026-27 files: {len(m2):,} matches; columns with closing odds present: " + ", ".join(c for c in ("PSCH", "BFECH", "AvgCH", "MaxCH", "B365CH") if c in m2.columns and m2[c].notna().any()))
