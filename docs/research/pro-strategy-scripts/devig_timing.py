"""How long do the de-vig methods take? (numpy only, synthetic prices, timing on this machine)

Run:  .venv/bin/python docs/research/pro-strategy-scripts/devig_timing.py
"""
import time

import numpy as np

from common import devig_additive, devig_multiplicative, devig_power, devig_shin

rng = np.random.default_rng(1)
o = 1 / (rng.dirichlet([4, 2.5, 3], size=10000) * 1.06)      # 10,000 three-way markets with a 6% overround
for name, fn in (("multiplicative", devig_multiplicative), ("additive", devig_additive), ("power", devig_power), ("shin", devig_shin)):
    t = time.perf_counter()
    for _ in range(5):
        r = fn(o)
    print(f"{name:<15} 10,000 three-way markets: {1000*(time.perf_counter()-t)/5:7.2f} ms  (largest error in the sum {np.abs(r.sum(axis=1)-1).max():.1e})")
t = time.perf_counter()
for _ in range(200):
    devig_power(o[:1])
print(f"power, one market per call: {1e6*(time.perf_counter()-t)/200:.0f} microseconds")
