"""Which way of removing the bookmaker margin calibrates best on NBA closing moneylines?

Research prototype for docs/research/nba-market-study.md.
  .venv/bin/python docs/research/nba_devig_check.py
Reads data/nba/games.csv and data/nba/lines.csv only.
"""
import csv
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
games = {r["espn_id"]: r for r in csv.DictReader((ROOT / "data/nba/games.csv").open())}
rows = []
for r in csv.DictReader((ROOT / "data/nba/lines.csv").open()):
    g = games.get(r["espn_id"])
    if not g or not r["ml_home"] or not r["ml_away"]:
        continue
    imp = lambda a: 100.0 / (a + 100.0) if a > 0 else -a / (-a + 100.0)
    qh, qa = imp(float(r["ml_home"])), imp(float(r["ml_away"]))
    over = qh + qa - 1
    if not 0 < over < 0.12:
        continue                                   # a stale or one-sided price pair
    hs, as_ = int(float(g["hs"])), int(float(g["as_"]))
    if len(g["home_abbr"]) > 4 or hs == as_:
        continue
    rows.append((qh, qa, 1.0 if hs > as_ else 0.0, int(g["season"])))
q = np.array([(a, b) for a, b, _, _ in rows]); y = np.array([w for _, _, w, _ in rows]); season = np.array([s for *_, s in rows])


def proportional(q):
    return q[:, 0] / q.sum(1)


def additive(q):
    return q[:, 0] - (q.sum(1) - 1) / 2


def power(q):
    out = []
    for a, b in q:
        lo, hi = 1.0, 3.0
        for _ in range(60):
            k = (lo + hi) / 2
            if a ** k + b ** k > 1:
                lo = k
            else:
                hi = k
        out.append(a ** k)
    return np.array(out)


def shin(q):
    out = []
    for a, b in q:
        s = a + b
        lo, hi = 0.0, 0.4
        f = lambda z: sum((math.sqrt(z * z + 4 * (1 - z) * x * x / s) - z) / (2 * (1 - z)) for x in (a, b)) - 1
        for _ in range(60):
            z = (lo + hi) / 2
            if f(z) > 0:
                lo = z
            else:
                hi = z
        out.append((math.sqrt(z * z + 4 * (1 - z) * a * a / s) - z) / (2 * (1 - z)))
    return np.array(out)


print(f"{len(y)} games with a two-sided closing moneyline; median bookmaker margin {100 * np.median(q.sum(1) - 1):.2f}%")
print("| method | log loss | Brier | underdogs under 30%: said | won | n | favourites over 70%: said | won | all underdogs: said | won |")
print("|---|---|---|---|---|---|---|---|---|---|")
for name, fn in (("proportional (the product's)", proportional), ("additive", additive), ("power", power), ("Shin", shin)):
    p = np.clip(fn(q), 1e-6, 1 - 1e-6)
    ll = -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()
    br = ((p - y) ** 2).mean()
    pd = np.where(p < 0.5, p, 1 - p); wd = np.where(p < 0.5, y, 1 - y)      # the underdog's side of every game
    m = pd < 0.30
    f = pd < 0.30
    print(f"| {name} | {ll:.5f} | {br:.5f} | {100 * pd[m].mean():.1f}% | {100 * wd[m].mean():.1f}% | {int(m.sum())} | "
          f"{100 * (1 - pd[f]).mean():.1f}% | {100 * (1 - wd[f]).mean():.1f}% | {100 * pd.mean():.1f}% | {100 * wd.mean():.1f}% |")
print("\nunderdog buckets (said / won / n):")
for name, fn in (("proportional", proportional), ("power", power), ("Shin", shin)):
    p = fn(q); pd = np.where(p < 0.5, p, 1 - p); wd = np.where(p < 0.5, y, 1 - y)
    cells = []
    for lo, hi in ((0, .15), (.15, .25), (.25, .35), (.35, .45), (.45, .5001)):
        m = (pd >= lo) & (pd < hi)
        se = math.sqrt(wd[m].mean() * (1 - wd[m].mean()) / m.sum())
        cells.append(f"{int(lo * 100)}-{int(hi * 100)}%: {100 * pd[m].mean():.1f} / {100 * wd[m].mean():.1f} (se {100 * se:.1f}) / {int(m.sum())}")
    print(f"  {name}: " + "; ".join(cells))
