"""Risk of ruin for flat staking, formula against simulation.

A flat bettor stakes one unit per bet from a bank of B units and never re-sizes. With an
expected profit of mu units per bet and a variance of s2 per bet, the chance of ever losing
the whole bank is approximately
        ruin = exp(-2 * mu * B / s2)                      (diffusion approximation)
At a price of -110: mu = p * 1.909 - 1 and s2 = p * (1 - p) * 1.909^2.
The simulation plays 10,000 bets per path (long enough to stand in for 'ever').
Run:  .venv/bin/python docs/research/pro-strategy-scripts/risk_of_ruin.py
"""
import numpy as np

rng = np.random.default_rng(7)
D = 1 + 100 / 110
PATHS, BETS = 4000, 10000

print("flat one-unit stakes at -110; bank in units; chance of losing the whole bank")
print(f"  {'true edge':>9} {'bank':>5} {'formula':>9} {'simulated':>10}")
for edge in (0.01, 0.02, 0.03, 0.05):
    p = (1 + edge) / D
    mu, s2 = p * D - 1, p * (1 - p) * D * D
    for bank in (20, 50, 100, 200):
        f = np.exp(-2 * mu * bank / s2)
        wins = rng.random((PATHS, BETS)) < p
        path = np.cumsum(np.where(wins, D - 1, -1.0), axis=1)
        sim = (path.min(axis=1) <= -bank).mean()
        print(f"  {100*edge:>8.0f}% {bank:>5} {100*f:>8.1f}% {100*sim:>9.1f}%")

print("\nbank needed (units) for a 1% chance of ruin, by true edge and price:")
for lab, d in (("-110", D), ("+150", 2.5), ("+400", 5.0)):
    row = []
    for edge in (0.01, 0.02, 0.03, 0.05):
        p = (1 + edge) / d
        mu, s2 = p * d - 1, p * (1 - p) * d * d
        row.append(f"{100*edge:.0f}% edge: {np.log(100) * s2 / (2 * mu):,.0f}")
    print(f"  {lab}: " + "; ".join(row))
print("\nwith no edge the formula gives 100%: a flat bettor without an edge is certain to lose the bank eventually.")
