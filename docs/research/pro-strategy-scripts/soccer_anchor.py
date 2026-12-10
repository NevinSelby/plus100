"""How much weight does the sharp price deserve? And does top-down work on totals?

1. Linear pool of de-vigged (power) probabilities from Pinnacle, Bet365 and the market average,
   pre-close and close. Weight fitted by log loss on seasons up to 2021-22, tested on later seasons.
2. Top-down on over/under 2.5 goals (two-way market, so the de-vig method hardly matters).
3. What taking the best early price is worth against the Pinnacle no-vig close.
"""
import numpy as np
import pandas as pd

from common import devig_multiplicative, devig_power, load_club, logloss, odds3

m = load_club(1213)
res = m.res.to_numpy()
season = m.season.astype(int).to_numpy()
N = len(m)
PS, PSC, B3, B3C = odds3(m, "PS"), odds3(m, "PSC"), odds3(m, "B365"), odds3(m, "B365C")
AV, AVC, MX, MXC = odds3(m, "Avg"), odds3(m, "AvgC"), odds3(m, "Max"), odds3(m, "MaxC")
AV = np.where(np.isnan(AV), odds3(m, "BbAv"), AV)
MX = np.where(np.isnan(MX), odds3(m, "BbMx"), MX)


def ok(*a):
    k = np.ones(N, bool)
    for x in a:
        k &= ~np.isnan(x).any(axis=1)
    return k


print("=== 1. WEIGHT ON THE SHARP PRICE (linear pool, power de-vig) ===")
for lab, sharp, soft in (("pre-close: Pinnacle vs Bet365", PS, B3), ("pre-close: Pinnacle vs market average", PS, AV),
                         ("close: Pinnacle vs Bet365", PSC, B3C), ("close: Pinnacle vs market average", PSC, AVC)):
    k = ok(sharp, soft)
    tr, te = k & (season <= 2122), k & (season >= 2223)
    ps, pf = devig_power(sharp), devig_power(soft)
    grid = np.linspace(0, 1, 21)
    ll_tr = [logloss(w * ps[tr] + (1 - w) * pf[tr], res[tr]) for w in grid]
    w = grid[int(np.argmin(ll_tr))]
    print(f"\n{lab}: train n={tr.sum():,} (to 2021-22), test n={te.sum():,} (2022-23 on)")
    print(f"  best weight on Pinnacle in training = {w:.2f}")
    for ww, nm in ((1.0, "Pinnacle only"), (0.0, "soft only"), (w, f"fitted pool ({w:.2f})"), (0.5, "50/50")):
        print(f"    test logloss {nm:20s} {logloss(ww * ps[te] + (1 - ww) * pf[te], res[te]):.5f}")
    print("    training curve: " + ", ".join(f"{g:.1f}:{l:.5f}" for g, l in zip(grid[::4], ll_tr[::4])))

print("\n=== 2. TOP-DOWN ON OVER/UNDER 2.5 GOALS ===")
goals = pd.to_numeric(m.FTHG, errors="coerce").to_numpy(float) + pd.to_numeric(m.FTAG, errors="coerce").to_numpy(float)
over = goals > 2.5


def two(c1, c2):
    if c1 not in m.columns:
        return np.full((N, 2), np.nan)
    o = m[[c1, c2]].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    o[(o <= 1).any(axis=1) | np.isnan(o).any(axis=1)] = np.nan
    return o


P, PC = two("P>2.5", "P<2.5"), two("PC>2.5", "PC<2.5")
B, BC = two("B365>2.5", "B365<2.5"), two("B365C>2.5", "B365C<2.5")
M_, MC = two("Max>2.5", "Max<2.5"), two("MaxC>2.5", "MaxC<2.5")
A_ = two("Avg>2.5", "Avg<2.5")
win2 = np.column_stack([over, ~over]).astype(float)
for lab, sharp, soft in (("truth Pinnacle pre-close, bet Bet365 pre-close", P, B), ("truth Pinnacle pre-close, bet best pre-close price", P, M_),
                         ("truth market-average pre-close, bet best pre-close price", A_, M_)):
    k = ok(sharp, soft, PC) & ~np.isnan(goals)
    pf = devig_multiplicative(sharp[k])
    ev = soft[k] * pf - 1
    r = win2[k] * soft[k] - 1
    c = soft[k] * devig_multiplicative(PC[k]) - 1
    print(f"\n{lab}: matches={k.sum():,}")
    for t in (0.0, 0.01, 0.02, 0.03, 0.05):
        s = ev >= t
        if s.sum() < 50:
            continue
        rr = r[s]
        print(f"  edge >= {t*100:.0f}%: bets={s.sum():>6,} ({s.sum()/k.sum():.2f}/match) expected={ev[s].mean()*100:+.2f}% realised={rr.mean()*100:+.2f}% "
              f"(se {rr.std(ddof=1)/np.sqrt(s.sum())*100:.2f}) CLV vs Pinnacle close={c[s].mean()*100:+.2f}% beat close {100*(c[s]>0).mean():.0f}%")

print("\n=== 3. VALUE OF TAKING AN EARLY BEST PRICE (1X2) ===")
k = ok(MX, PSC, AV, B3)
pc = devig_power(PSC[k])
print(f"n={k.sum():,} matches; mean CLV vs Pinnacle no-vig close of: best early price {100*(MX[k]*pc-1).mean():+.2f}%, "
      f"average early price {100*(AV[k]*pc-1).mean():+.2f}%, Bet365 early price {100*(B3[k]*pc-1).mean():+.2f}%")
k = ok(MXC, PSC, AVC, B3C)
pc = devig_power(PSC[k])
print(f"at the close (n={k.sum():,}): best price {100*(MXC[k]*pc-1).mean():+.2f}%, average price {100*(AVC[k]*pc-1).mean():+.2f}%, Bet365 {100*(B3C[k]*pc-1).mean():+.2f}%")
