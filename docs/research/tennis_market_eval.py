"""Model against the betting market on the same matches (research script).

Input: yearly result-and-odds files in the tennis-data.co.uk layout (columns Date,
Winner, Loser, Comment, PSW/PSL for Pinnacle, B365W/B365L, AvgW/AvgL, MaxW/MaxL),
named <year>m.csv for men and <year>f.csv for women, in --odds DIR. The files are
NOT part of this repository and are not redistributed; see docs/research/tennis.md
for where they came from and their limits.

Each odds row is joined to a match in data/tennis by tour, date (within two days)
and both players' names ("Carreno Busta P." against "Pablo Carreno Busta"). The
model probability is the walk-forward Elo of tennis_model.py with the production
calibration, so nothing about a match or its odds is used to predict it.

Usage: python tennis_market_eval.py --odds DIR [--out file.json]
"""
import argparse
import collections
import csv
import datetime as dt
import glob
import json
import math
import os
import unicodedata

import numpy as np

import tennis_model as T

PARAMS = T.RECOMMENDED


def norm(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower().replace("-", " ").replace("'", "")
    return " ".join(s.split())


def split_td(name):
    """'Carreno Busta P.' -> ('carrenobusta', 'p'); 'Zhang Zh.' -> ('zhang', 'zh')."""
    toks = norm(name).split()
    ini = [t.rstrip(".") for t in toks if t.endswith(".")]
    sur = [t for t in toks if not t.endswith(".")]
    return "".join(sur).replace(".", ""), (ini[0].replace(".", "") if ini else "")


def same_player(td, espn_name):
    sur, ini = td
    e = norm(espn_name).replace(".", " ").split()
    if not sur or len(e) < 2:
        return False
    rest = "".join(e[1:])
    if (rest.endswith(sur) or sur.endswith(rest)) and (not ini or e[0].startswith(ini[0])):
        return True
    # family name first (Zhang Zhizhen), or a two-word given name
    if e[0] == sur and (not ini or e[1].startswith(ini)):
        return True
    return "".join(e[:-1]).endswith(sur) and False


def parse_date(s):
    s = s.strip()
    if "-" in s:
        return dt.date.fromisoformat(s[:10])
    m, d, y = s.split("/")
    return dt.date(int(y), int(m), int(d))


def fnum(x):
    try:
        v = float(x)
        return v if v > 1.0 else None
    except (TypeError, ValueError):
        return None


def devig(a, b):
    """Winner's probability with the margin removed in proportion (two-way market)."""
    ia, ib = 1 / a, 1 / b
    return ia / (ia + ib), ia + ib - 1


def devig_power(a, b):
    """Margin removed with the power method: implied probabilities raised to a common
    exponent k so that they sum to one. Takes more margin off the outsider."""
    ia, ib = 1 / a, 1 / b
    lo, hi = 1.0, 3.0
    for _ in range(50):
        k = (lo + hi) / 2
        if ia ** k + ib ** k > 1:
            lo = k
        else:
            hi = k
    return ia ** k


def devig_shin(a, b):
    """Shin's method for a two-way market."""
    ia, ib = 1 / a, 1 / b
    S = ia + ib
    if S <= 1:
        return ia / S
    D = ia - ib
    z = ((S - 1) * (D * D - S)) / (S * (D * D - 1))
    return (math.sqrt(z * z + 4 * (1 - z) * ia * ia / S) - z) / (2 * (1 - z))


def metrics(ps):
    n = len(ps)
    ps = np.clip(np.array(ps), 1e-9, 1 - 1e-9)
    return dict(n=n, acc=round(float(((ps > 0.5) + 0.5 * (ps == 0.5)).mean()), 4), brier=round(float(((1 - ps) ** 2).mean()), 4),
                logloss=round(float(-np.log(ps).mean()), 4))


def logit(p):
    p = np.clip(np.array(p, dtype=float), 1e-9, 1 - 1e-9)
    return np.log(p / (1 - p))


def fit_logistic(X, y, iters=40):
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ w))
        H = (X * (p * (1 - p))[:, None]).T @ X + 1e-9 * np.eye(X.shape[1])
        w += np.linalg.solve(H, X.T @ (y - p))
    p = 1 / (1 + np.exp(-X @ w))
    se = np.sqrt(np.diag(np.linalg.inv((X * (p * (1 - p))[:, None]).T @ X)))
    return w, se


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--odds", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    res = {}
    for tour, suffix in (("atp", "m"), ("wta", "f")):
        M, names = T.load(tour)
        out, _ = T.run_elo(M, len(names), PARAMS)
        pm, slopes = T.calibrated(M, out)
        by_day = collections.defaultdict(list)
        for i, m in enumerate(M):
            by_day[m["day"]].append(i)
        rows = []
        for f in sorted(glob.glob(os.path.join(a.odds, f"*{suffix}.csv"))):
            with open(f, newline="", encoding="utf-8-sig", errors="replace") as fh:
                rows += list(csv.DictReader(fh))
        stat = collections.Counter()
        J = []
        used = set()
        for r in rows:
            stat["odds rows"] += 1
            try:
                day = parse_date(r["Date"]).toordinal()
            except Exception:
                stat["bad date"] += 1
                continue
            tw, tl = split_td(r["Winner"]), split_td(r["Loser"])
            hit = None
            for dd in (0, -1, 1, -2, 2):
                for i in by_day.get(day + dd, ()):
                    if i in used:
                        continue
                    m = M[i]
                    if same_player(tw, names[m["w"]]) and same_player(tl, names[m["l"]]):
                        hit = (i, 1)
                    elif same_player(tw, names[m["l"]]) and same_player(tl, names[m["w"]]):
                        hit = (i, -1)
                    if hit:
                        break
                if hit:
                    break
            if not hit:
                stat["not joined"] += 1
                continue
            used.add(hit[0])
            stat["joined"] += 1
            if hit[1] == -1:
                stat["joined but the two sources name different winners"] += 1
                continue
            m = M[hit[0]]
            comment = (r.get("Comment") or "").strip().lower()
            if comment != "completed" or m["st"] != "F":
                stat["joined, not a completed match in both sources"] += 1
                continue
            J.append((m, pm[hit[0]], r))
        stat["joined completed matches"] = len(J)
        R = dict(join=dict(stat), slopes_used={y: slopes[y] for y in sorted(slopes) if y >= 2021})

        def book(cw, cl):
            sel = [(m, p, devig(fnum(r[cw]), fnum(r[cl]))) for m, p, r in J if fnum(r.get(cw)) and fnum(r.get(cl))]
            return sel

        table = {}
        for label, cw, cl in (("Pinnacle closing", "PSW", "PSL"), ("Bet365", "B365W", "B365L"), ("market average", "AvgW", "AvgL")):
            sel = book(cw, cl)
            if len(sel) < 200:
                continue
            table[label] = dict(market=metrics([x[2][0] for x in sel]), model_same_matches=metrics([x[1] for x in sel]),
                                mean_margin=round(float(np.mean([x[2][1] for x in sel])), 4))
        R["accuracy_table"] = table
        # which way of removing the margin gives the best probabilities?
        dv = {}
        for label, cw, cl in (("Pinnacle closing", "PSW", "PSL"), ("Bet365", "B365W", "B365L")):
            ok = [(fnum(r[cw]), fnum(r[cl])) for m, p, r in J if fnum(r.get(cw)) and fnum(r.get(cl))]
            dv[label] = dict(proportional=metrics([devig(x, y)[0] for x, y in ok]), power=metrics([devig_power(x, y) for x, y in ok]),
                             shin=metrics([devig_shin(x, y) for x, y in ok]))
        R["margin_removal_methods"] = dv

        # how much weight does the model deserve next to the market?
        sel = [(m, p, devig_power(fnum(r["PSW"]), fnum(r["PSL"]))) for m, p, r in J if fnum(r.get("PSW")) and fnum(r.get("PSL"))]
        sgn = np.array([1.0 if m["w"] < m["l"] else -1.0 for m, _, _ in sel])  # arbitrary orientation
        xm = sgn * logit([p for _, p, _ in sel])
        xk = sgn * logit([q for _, _, q in sel])
        y = (sgn > 0).astype(float)
        yr = np.array([m["yr"] for m, _, _ in sel])
        blend = {}
        for name, tr, te in (("fit 2021-2022, test 2023-2024", yr <= 2022, yr >= 2023), ("fit 2023-2024, test 2021-2022", yr >= 2023, yr <= 2022)):
            X = np.column_stack([xk, xm])
            w, se = fit_logistic(X[tr], y[tr])

            def ll(z, mask):
                p = np.clip(1 / (1 + np.exp(-z[mask])), 1e-9, 1 - 1e-9)
                return float(-(y[mask] * np.log(p) + (1 - y[mask]) * np.log(1 - p)).mean())

            grid = {}
            for al in (0.0, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5, 1.0):
                grid[al] = round(ll((1 - al) * xk + al * xm, te), 5)
            blend[name] = dict(n_fit=int(tr.sum()), n_test=int(te.sum()), coef_market=round(float(w[0]), 3), coef_model=round(float(w[1]), 3),
                               se_market=round(float(se[0]), 3), se_model=round(float(se[1]), 3),
                               test_logloss_market=round(ll(xk, te), 5), test_logloss_model=round(ll(xm, te), 5),
                               test_logloss_fitted_blend=round(ll(X @ w, te), 5), test_logloss_by_model_weight=grid)
        R["blend_with_pinnacle_power_devig"] = blend
        # paired difference model minus market, per match
        d = np.log(np.clip([q for _, _, q in sel], 1e-9, 1)) - np.log(np.clip([p for _, p, _ in sel], 1e-9, 1))
        R["model_minus_market_logloss"] = dict(n=len(d), mean=round(float(d.mean()), 5), se=round(float(d.std() / math.sqrt(len(d))), 5))

        # flat-stake betting on the model's "value" side, settled at different prices
        bets = {}
        for price, cw, cl in (("Pinnacle closing", "PSW", "PSL"), ("market average", "AvgW", "AvgL"), ("best price in the file (MaxW/MaxL)", "MaxW", "MaxL")):
            for thr in (0.0, 0.05, 0.10):
                pnl = []
                for m, p, r in J:
                    ow, ol = fnum(r.get(cw)), fnum(r.get(cl))
                    if not ow or not ol:
                        continue
                    if p * ow - 1 > thr:        # model likes the eventual winner
                        pnl.append(ow - 1)
                    elif (1 - p) * ol - 1 > thr:  # model likes the eventual loser
                        pnl.append(-1.0)
                if len(pnl) >= 100:
                    pnl = np.array(pnl)
                    bets[f"{price}, edge > {int(thr * 100)}%"] = dict(bets=len(pnl), roi=round(float(pnl.mean()), 4),
                                                                    se=round(float(pnl.std() / math.sqrt(len(pnl))), 4))
        R["flat_stake_value_bets"] = bets
        # the market's own calibration (Pinnacle), favourite side
        b = collections.defaultdict(lambda: [0, 0.0, 0])
        for m, p, q in sel:
            pf, won = (q, 1) if q >= 0.5 else (1 - q, 0)
            k = min(int(pf / 0.1), 9)
            b[k][0] += 1
            b[k][1] += pf
            b[k][2] += won
        R["pinnacle_reliability"] = [dict(bin=f"{k / 10:.1f}-{(k + 1) / 10:.1f}", n=v[0], predicted=round(v[1] / v[0], 4), actual=round(v[2] / v[0], 4))
                                     for k, v in sorted(b.items())]
        res[tour] = R
        print("=====", tour)
        print(json.dumps(R, indent=1))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
