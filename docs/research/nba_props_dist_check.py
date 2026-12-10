"""One more candidate per stat: a negative binomial whose variance is the fitted line a + b * mean.

Research prototype for docs/research/nba-market-study.md.
  .venv/bin/python docs/research/nba_props_dist_check.py <logs_dir>

Everything is fitted on 2024-25 and scored on 2025-26 regular-season player-games
(the product's projection, walk-forward), with the level correction from 2024-25.
"""
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
sys.argv = [sys.argv[0], sys.argv[1]]
from backend import nba  # noqa: E402
import nba_market_eval as me  # noqa: E402
import nba_props_eval as pe  # noqa: E402

games = me.load(); me.rest_features(games); me.walk_forward(games)
tid = {t["name"]: t["id"] for t in nba._team_info().values()}
by_id = {}
for g in games:
    g["home_id"] = tid.get(g["home"]); by_id[g["espn_id"]] = g
tune = [r for r in pe.records(2025, by_id) if r["kind"] == "reg"]
ev = [r for r in pe.records(2026, by_id) if r["kind"] == "reg"]
BINS = [(0, .1), (.1, .2), (.2, .3), (.3, .4), (.4, .45), (.45, .5), (.5, .55), (.55, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)]


def nb_line_sf(line, mu, a, b):
    var = max(a + b * mu, 1.02 * mu)
    return pe.nb_sf(line, mu, mu * mu / (var - mu))


def nb_line_logpmf(y, mu, a, b):
    var = max(a + b * mu, 1.02 * mu)
    return math.log(max(pe.nb_pmf(y, mu, mu * mu / (var - mu)), 1e-300))


rows = []
for k in pe.STATS:
    d = pe.fit_dispersion(tune, k)
    level = float(sum(r["act"][k] for r in tune) / sum(r["mean"][k] for r in tune))
    a, b = d["curve"]
    dists = {"normal, the product's sd": (lambda L, r, mu: pe.p_over("normal", L, r["mean"][k], r["sd"][k]), False),
             "normal, var = a + b * mean, level corrected": (lambda L, r, mu: pe.p_over("normal", L, mu, pe.curve_sd(d, mu)), True),
             "same with the skew term": (lambda L, r, mu: pe.skew_sf(L, mu, pe.curve_sd(d, mu), d["skew"]), True),
             "neg. binomial, var = phi * mean": (lambda L, r, mu: pe.p_over("nb1", L, mu, d["nb1"]), True),
             "neg. binomial, var = a + b * mean": (lambda L, r, mu: nb_line_sf(L, mu, a, b), True)}
    for name, (fn, lev) in dists.items():
        res = {}
        for mode in ("nearest", "grid"):
            P, Y = [], []
            for r in ev:
                if r["mean"][k] < nba.MIN_PROP_MEAN:
                    continue
                mu = r["mean"][k] * (level if lev else 1.0)
                L0 = math.floor(mu) + 0.5
                for dd in ((0,) if mode == "nearest" else pe.GRID[k]):
                    L = L0 + dd
                    if L < 0.5:
                        continue
                    P.append(fn(L, r, mu)); Y.append(1.0 if r["act"][k] > L else 0.0)
            p = np.clip(np.array(P), 1e-6, 1 - 1e-6); y = np.array(Y)
            ece = sum(abs(y[m].mean() - p[m].mean()) * m.sum() for lo, hi in BINS for m in [(p >= lo) & (p < hi)] if m.sum()) / len(p)
            side = np.where(p >= 0.5, y, 1 - y); ps = np.where(p >= 0.5, p, 1 - p)
            b60 = (ps >= 0.575) & (ps < 0.625)
            over60 = (p >= 0.575) & (p < 0.625); under60 = (p > 0.375) & (p <= 0.425)
            res[mode] = (100 * ece, -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean(), int(b60.sum()),
                         100 * side[b60].mean() if b60.sum() else float("nan"),
                         int(over60.sum()), 100 * y[over60].mean() if over60.sum() else float("nan"),
                         int(under60.sum()), 100 * (1 - y[under60]).mean() if under60.sum() else float("nan"))
        rows.append({"stat": k, "distribution": name,
                     "nearest_line_calibration_error": me.r2(res["nearest"][0], 2), "nearest_line_log_loss": me.r2(res["nearest"][1], 4),
                     "calls_near_60 (n, right %)": f"{res['nearest'][2]}, {res['nearest'][3]:.1f}",
                     "over_calls_near_60 (n, right %)": f"{res['nearest'][4]}, {res['nearest'][5]:.1f}",
                     "under_calls_near_60 (n, right %)": f"{res['nearest'][6]}, {res['nearest'][7]:.1f}",
                     "grid_calibration_error": me.r2(res["grid"][0], 2), "grid_log_loss": me.r2(res["grid"][1], 4),
                     "grid_calls_near_60 (n, right %)": f"{res['grid'][2]}, {res['grid'][3]:.1f}"})
me.show(rows, "D1. Candidates per stat, fitted on 2024-25, scored on 2025-26 (calibration error in percentage points)")
