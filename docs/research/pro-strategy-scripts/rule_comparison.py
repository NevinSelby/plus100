"""Scanner rule comparison on soccer 1X2 (football-data.co.uk, 2012-13 on).

Rule X (what backend/bestbets.py does today, without the model term): market view = consensus of
books de-vigged multiplicatively (the average price stands in for the median of de-vigged books),
bet the best price, flag when edge > 1% (or > 2.5% when the probability is under 25%).
Rule Y (proposed): market view = Pinnacle pre-close de-vigged with the power method, bet the best
price, flag when edge >= 2% and the price is 5.0 or shorter.
Rule Z: Rule Y with a worst-case de-vig (lowest probability across multiplicative, additive,
power and Shin), so an edge must survive every method.
Each is also run against ONE soft book (Bet365) instead of the best price.
CLV is measured against the Pinnacle closing price (power de-vig).
"""
import numpy as np

from common import (devig_additive, devig_multiplicative, devig_power, devig_shin, load_club, odds3)

m = load_club(1213)
res = m.res.to_numpy()
N = len(m)
onehot = np.eye(3)[res]
PS, PSC, B3 = odds3(m, "PS"), odds3(m, "PSC"), odds3(m, "B365")
AV, MX = odds3(m, "Avg"), odds3(m, "Max")
AV = np.where(np.isnan(AV), odds3(m, "BbAv"), AV)
MX = np.where(np.isnan(MX), odds3(m, "BbMx"), MX)
season = m.season.astype(int).to_numpy()


def ok(*a):
    k = np.ones(N, bool)
    for x in a:
        k &= ~np.isnan(x).any(axis=1)
    return k


def worst_case(o):
    return np.minimum.reduce([devig_multiplicative(o), devig_additive(o), devig_power(o), devig_shin(o)])


def run(label, p_fn, anchor, price, flag):
    k = ok(anchor, price, PSC)
    p = p_fn(anchor[k])
    ev = price[k] * p - 1
    s = flag(ev, p, price[k])
    r = (onehot[k] * price[k] - 1)[s]
    c = (price[k] * devig_power(PSC[k]) - 1)[s]
    n = int(s.sum())
    half = season[k][np.where(s)[0]] >= 2021
    print(f"  {label:66s} bets={n:>6,} ({n/k.sum():.2f}/match) avg odds {price[k][s].mean():.2f} win {100*(r>0).mean():4.1f}%  expected {100*ev[s].mean():+5.2f}%  "
          f"CLV {100*c.mean():+5.2f}%  realised {100*r.mean():+5.2f}% (se {100*r.std(ddof=1)/np.sqrt(n):.2f})  | 2020-21 on: {100*r[half].mean():+5.2f}% (n={int(half.sum()):,})")


rule_x = lambda ev, p, o: ev > np.where(p < 0.25, 0.025, 0.01)
rule_y = lambda ev, p, o: (ev >= 0.02) & (o <= 5.0)
for lab, price in (("best price across books", MX), ("one soft book (Bet365)", B3)):
    print(f"\nBet at {lab}:")
    run("X  consensus anchor, multiplicative, edge > 1% (2.5% under 25%)", devig_multiplicative, AV, price, rule_x)
    run("X' consensus anchor, power, same thresholds", devig_power, AV, price, rule_x)
    run("Y  Pinnacle anchor, power, edge >= 2%, price <= 5.0", devig_power, PS, price, rule_y)
    run("Z  Pinnacle anchor, worst-case de-vig, edge >= 2%, price <= 5.0", worst_case, PS, price, rule_y)
    run("Y3 Pinnacle anchor, power, edge >= 3%, price <= 5.0", devig_power, PS, price, lambda ev, p, o: (ev >= 0.03) & (o <= 5.0))
    run("Y short: Pinnacle anchor, power, edge >= 2%, price <= 2.5", devig_power, PS, price, lambda ev, p, o: (ev >= 0.02) & (o <= 2.5))
print("\nnotes: the best-price column is optimistic (it can include Pinnacle itself, exchange prices before commission and stale prices);")
print("       'pre-close' prices are collected one to two days before kick-off; books that limit winners are not modelled.")
