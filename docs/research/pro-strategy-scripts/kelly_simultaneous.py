"""Kelly staking when several bets are open at once (exact, no simulation).

For N independent identical bets at decimal odds d with true win probability p, find the
per-bet stake fraction f that maximises expected log growth of the bankroll when all N
settle together, and compare it with the single-bet Kelly fraction (p*d - 1)/(d - 1).
Also shows the effect of two fully correlated bets (same side of the same game at two books).
"""
from math import comb, log

import numpy as np


def growth(f, n, p, d):
    g = 0.0
    for k in range(n + 1):
        w = 1 + f * (k * (d - 1) - (n - k))
        if w <= 0:
            return -np.inf
        g += comb(n, k) * p ** k * (1 - p) ** (n - k) * log(w)
    return g


def best(n, p, d):
    fs = np.linspace(0, min(0.5, 0.999 / n), 5000)
    gs = [growth(f, n, p, d) for f in fs]
    i = int(np.argmax(gs))
    return fs[i], gs[i]


for lab, p, d in (("-110 with a 3% edge", 1.03 / 1.909, 1.909), ("-110 with a 5% edge", 0.55, 1.909), ("+150 with a 5% edge", 0.42, 2.5), ("+400 with a 5% edge", 0.21, 5.0)):
    k1 = (p * d - 1) / (d - 1)
    print(f"{lab}: single-bet full Kelly = {100*k1:.2f}% of bankroll")
    for n in (1, 5, 10, 20):
        f, g = best(n, p, d)
        print(f"   {n:>2} bets at once: best stake per bet {100*f:.2f}% ({f/k1:.2f} x single Kelly), total at risk {100*f*n:.1f}%; "
              f"half-Kelly on each puts {100*0.5*k1*n:.1f}% at risk, quarter-Kelly {100*0.25*k1*n:.1f}%")
    print(f"   two fully correlated bets (same outcome): each should be {100*k1/2:.2f}% so the pair totals the single Kelly stake")
