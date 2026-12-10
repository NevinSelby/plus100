"""Walk-forward evaluation of the tennis prototype on data/tennis (research script).

Every number is out of sample in time: a prediction for a match uses only matches
played before it. Parameters are chosen on seasons 2012 to 2019 ("tune") and the
headline numbers are for seasons 2020 to 2026 ("test"), completed main-draw
matches only (retirements and walkovers are not prediction targets).

Usage: python tennis_eval.py [--out tennis_eval_results.json] [--skip-tune]
Needs numpy for the two small logistic regressions; everything else is stdlib.
"""
import argparse
import collections
import json
import math
import os
import time

import numpy as np

import tennis_model as T

HERE = os.path.dirname(os.path.abspath(__file__))
TUNE, TEST = (2012, 2019), (2020, 2026)
BASE = dict(k0=250, off=5, shape=0.4, w=0.5)


def logit(p):
    p = min(max(p, 1e-9), 1 - 1e-9)
    return math.log(p / (1 - p))


def targets(M, out, y0, y1, keep=None):
    for m, o in zip(M, out):
        if m["q"] or m["st"] != "F" or not (y0 <= m["yr"] <= y1):
            continue
        if keep and not keep(m, o):
            continue
        yield m, o


def best_slope(xs):
    """c minimising the log-loss of sigmoid(c * x) when every x is the winner's logit."""
    best = None
    for i in range(61):
        c = 0.6 + 0.01 * i
        ll = sum(math.log(1 + math.exp(-c * x)) for x in xs) / len(xs)
        if best is None or ll < best[0]:
            best = (ll, c)
    return round(best[1], 2), round(best[0], 4)


def metrics_with_slope(M, out, c, y0, y1, keep=None):
    n = 0
    ll = br = acc = 0.0
    for m, o in targets(M, out, y0, y1, keep):
        p = 1 / (1 + math.exp(-c * logit(o[0])))
        n += 1
        ll -= math.log(p)
        br += (1 - p) ** 2
        acc += p > 0.5
    return dict(n=n, acc=round(acc / n, 4), brier=round(br / n, 4), logloss=round(ll / n, 4)) if n else dict(n=0)


def reliability(M, out, c, y0, y1, keep=None, width=0.05):
    b = collections.defaultdict(lambda: [0, 0.0, 0])
    for m, o in targets(M, out, y0, y1, keep):
        p = 1 / (1 + math.exp(-c * logit(o[0])))
        pf, won = (p, 1) if p >= 0.5 else (1 - p, 0)
        k = min(int(pf / width), int(1 / width) - 1)
        b[k][0] += 1
        b[k][1] += pf
        b[k][2] += won
    return [dict(bin=f"{k * width:.2f}-{(k + 1) * width:.2f}", n=v[0], predicted=round(v[1] / v[0], 4),
                 actual=round(v[2] / v[0], 4)) for k, v in sorted(b.items())]


def census(M):
    main = [m for m in M if not m["q"]]
    c = collections.Counter(m["st"] for m in main)
    played = c["F"] + c["R"] + c["D"]
    res = dict(matches=len(M), main_draw=len(main), qualifying=len(M) - len(main), status_main=dict(c),
               retirement_rate_of_started=round((c["R"] + c["D"]) / played, 4),
               walkover_rate_of_scheduled=round(c["W"] / len(main), 4))
    for per in ((2012, 2019), (2020, 2026)):
        sub = [m for m in main if per[0] <= m["yr"] <= per[1]]
        cc = collections.Counter(m["st"] for m in sub)
        res[f"retirement_rate_{per[0]}_{per[1]}"] = round((cc["R"] + cc["D"]) / max(1, cc["F"] + cc["R"] + cc["D"]), 4)
        res[f"walkover_rate_{per[0]}_{per[1]}"] = round(cc["W"] / max(1, len(sub)), 4)
    # where in the match do retirements happen (sets completed before the retirement)
    r = collections.Counter(len(m["sets"]) for m in main if m["st"] == "R" and m["yr"] >= 2012)
    res["retirements_by_sets_listed"] = dict(sorted(r.items()))
    # did the player ahead at the retirement go on record as the winner? (always, by definition)
    fs = collections.Counter()
    for m in main:
        if m["st"] == "F" and m["yr"] >= 2012 and m["sets"]:
            fs[(m["bo"], m["sets"][0][0] > m["sets"][0][1])] += 1
    for bo in (3, 5):
        tot = fs[(bo, True)] + fs[(bo, False)]
        if tot > 500:
            res[f"first_set_winner_wins_match_bo{bo}"] = round(fs[(bo, True)] / tot, 4)
    return res


def variants(M, n):
    rows = []

    def add(label, prm):
        out, _ = T.run_elo(M, n, prm)
        rows.append(dict(model=label, tune=T.score(M, out, *TUNE), test=T.score(M, out, *TEST)))

    add("coin flip", dict(k0=0, off=1, shape=0, w=0))
    add("overall Elo, constant K=32", dict(k0=32, off=1, shape=0, w=0))
    add("overall Elo, K=250/(n+5)^0.4", dict(BASE, w=0))
    add("surface Elo only, K=250/(n+5)^0.4", dict(BASE, w=1.0))
    for w in (0.3, 0.4, 0.5, 0.6, 0.7):
        add(f"blend w={w} (K=250/(n+5)^0.4)", dict(BASE, w=w))
    add("blend 0.5, constant K=32", dict(k0=32, off=1, shape=0, w=0.5))
    for mg in (1.1, 1.2):
        add(f"blend 0.5, Grand Slam K x{mg}", dict(BASE, mG=mg))
    add("blend 0.5, Grand Slam x1.1 and 1000-level x1.1", dict(BASE, mG=1.1, mM=1.1))
    for r in (0.0, 0.5):
        add(f"blend 0.5, retirements weighted {r}", dict(BASE, ret=r))
    for q in (0.0, 0.5):
        add(f"blend 0.5, qualifying matches weighted {q}", dict(BASE, mQ=q))
    for mv in (0.3, 0.6):
        add(f"blend 0.5, sets-margin multiplier {mv}", dict(BASE, mov=mv))
    for gap, pen, ncap in ((90, 0, 20), (180, 0, 20), (180, 50, 0), (180, 100, 0), (365, 100, 20)):
        add(f"blend 0.5, layoff > {gap}d: minus {pen} pts, K reset to n<={ncap or 'off'}", dict(BASE, gap=gap, pen=pen, ncap=ncap))
    add("blend 0.5, best-of-5 transform", dict(BASE, bo5=1))
    rec = dict(T.RECOMMENDED)
    add("RECOMMENDED: K=200/(n+20)^0.4, w=0.4, layoff rule, sets margin 0.3", rec)
    add("recommended without the layoff rule", dict(rec, gap=0, ncap=0))
    add("recommended without the sets margin", dict(rec, mov=0.0))
    add("recommended with w=0.5", dict(rec, w=0.5))
    add("recommended with w=0.3", dict(rec, w=0.3))
    for gap, pen, ncap in ((120, 30, 20), (180, 30, 20), (180, 50, 20), (60, 0, 30)):
        add(f"blend 0.5, layoff > {gap}d: minus {pen} pts, K reset to n<={ncap}", dict(BASE, gap=gap, pen=pen, ncap=ncap))
    for iq in (1450, 1400, 1350):
        add(f"blend 0.5, players first seen in qualifying start at {iq}", dict(BASE, initq=iq))
    return rows


def tune(M, n):
    grid = dict(k0=[160, 200, 250, 300, 360], off=[3, 5, 10, 20], shape=[0.3, 0.4, 0.5], w=[0.3, 0.4, 0.5, 0.6],
                ks=[0.7, 1.0, 1.3], mG=[1.0, 1.1, 1.2], ret=[0.5, 1.0], mov=[0, 0.3, 0.6])

    def f(p):
        out, _ = T.run_elo(M, n, p)
        return T.score(M, out, *TUNE)["logloss"]

    best = dict(BASE)
    cur = f(best)
    for _ in range(2):
        for key, vals in grid.items():
            for v in vals:
                p = dict(best)
                p[key] = v
                s = f(p)
                if s < cur - 2e-5:
                    cur, best = s, p
    out, _ = T.run_elo(M, n, best)
    return dict(params=best, tune=T.score(M, out, *TUNE), test=T.score(M, out, *TEST))


def paired_gain(M, n, a, b):
    """Mean and standard error of the per-match log-loss difference b minus a on the test seasons."""
    oa, _ = T.run_elo(M, n, a)
    ob, _ = T.run_elo(M, n, b)
    d = [(-math.log(y[0])) - (-math.log(x[0])) for (m, x), (_, y) in zip(targets(M, oa, *TEST), targets(M, ob, *TEST))]
    return dict(n=len(d), mean=round(float(np.mean(d)), 5), se=round(float(np.std(d) / math.sqrt(len(d))), 5))


def logistic(X, y, iters=30):
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ w))
        H = (X * (p * (1 - p))[:, None]).T @ X + 1e-9 * np.eye(X.shape[1])
        w += np.linalg.solve(H, X.T @ (y - p))
    p = 1 / (1 + np.exp(-X @ w))
    H = (X * (p * (1 - p))[:, None]).T @ X
    return w, np.sqrt(np.diag(np.linalg.inv(H)))


def fatigue(M, out):
    """Does recent workload add information to Elo? Features are differences (player A minus
    player B) of games played in the last 2 and 7 days and a flag for a match the day before
    that went to a deciding set. A is the player with the smaller model id (arbitrary)."""
    hist = collections.defaultdict(list)  # player -> [(day, games, decider)]
    rows = []
    for m, o in zip(M, out):
        feats = {}
        for side in ("w", "l"):
            g2 = g7 = dec = 0
            for day, games, d in reversed(hist[m[side]]):
                age = m["day"] - day
                if age > 7:
                    break
                if age >= 1:
                    g7 += games
                    if age <= 2:
                        g2 += games
                    if age == 1 and d:
                        dec = 1
            feats[side] = (g2, g7, dec)
        if not m["q"] and m["st"] == "F" and m["yr"] >= TUNE[0]:
            sgn = 1 if m["w"] < m["l"] else -1
            x = sgn * logit(o[0])
            f = [sgn * (feats["w"][i] - feats["l"][i]) for i in range(3)]
            rows.append((m["yr"], x, f[0] / 10.0, f[1] / 10.0, f[2], 1 if sgn == 1 else 0))
        if m["st"] != "W":
            games = sum(a + b for a, b in m["sets"])
            dec = len(m["sets"]) == m["bo"]
            hist[m["w"]].append((m["day"], games, dec))
            hist[m["l"]].append((m["day"], games, dec))
    A = np.array(rows, dtype=float)
    tr, te = A[A[:, 0] <= TUNE[1]], A[A[:, 0] >= TEST[0]]
    res = {}

    def ll(w, X, y):
        p = np.clip(1 / (1 + np.exp(-X @ w)), 1e-9, 1 - 1e-9)
        return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())

    w0, _ = logistic(tr[:, 1:2], tr[:, 5])
    res["elo_only_test_logloss"] = round(ll(w0, te[:, 1:2], te[:, 5]), 5)
    for name, cols in (("games in last 2 days (per 10 games)", [1, 2]), ("games in last 7 days (per 10 games)", [1, 3]),
                       ("deciding-set match the day before", [1, 4]), ("all three", [1, 2, 3, 4])):
        w, se = logistic(tr[:, cols], tr[:, 5])
        res[name] = dict(coefficients=[round(float(v), 4) for v in w[1:]], std_errors=[round(float(v), 4) for v in se[1:]],
                         test_logloss=round(ll(w, te[:, cols], te[:, 5]), 5),
                         test_logloss_change=round(ll(w, te[:, cols], te[:, 5]) - ll(w0, te[:, 1:2], te[:, 5]), 5))
    res["n_tune"], res["n_test"] = int(len(tr)), int(len(te))
    return res


# ---------------------------------------------------------------- Markov evaluation
MU_GRID = {"atp": [0.58, 0.60, 0.62, 0.64, 0.66, 0.68], "wta": [0.50, 0.52, 0.54, 0.56, 0.58, 0.60]}
SIG_GRID = [0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06]
_tab = {}


def look(bo, mu, sigma, p):
    k = (bo, mu, sigma, round(min(max(p, 0.5), 0.99), 2))
    if k not in _tab:
        _tab[k] = T.summary_mix(k[3], mu, sigma, bo)
    return _tab[k]


def regular(sets):
    return all(max(a, b) in (6, 7) and (max(a, b) == 6 and min(a, b) <= 4 or max(a, b) == 7 and min(a, b) in (5, 6))
               for a, b in sets)


def markov_rows(M, p3):
    """Completed main-draw matches with ordinary tiebreak sets, seen from the model's favourite."""
    rows = []
    for m, p in zip(M, p3):
        if m["st"] != "F" or m["q"] or m["surf"] < 0 or "Next Gen" in m["ename"] or not regular(m["sets"]):
            continue
        fav_won = p >= 0.5
        sets = m["sets"] if fav_won else [(b, a) for a, b in m["sets"]]
        rows.append(dict(yr=m["yr"], surf=m["surf"], bo=m["bo"], pf=max(p, 1 - p), sets=sets, fav_won=fav_won))
    return rows


def seq_loglik(rows, bo, mu, sigma):
    ll = 0.0
    for r in rows:
        tot = 0.0
        for wt, ss in look(bo, mu, sigma, r["pf"])["components"]:
            v = wt
            for sc in r["sets"]:
                v *= ss.get(sc, 0.0)
            tot += v
        ll -= math.log(max(tot, 1e-300))
    return ll


def markov_eval(rows, tour):
    res = dict(fitted={}, groups={})
    fit, fit_iid = {}, {}
    for bo in (3, 5):
        for surf in (0, 1, 2):
            tr = [r for r in rows if r["bo"] == bo and r["surf"] == surf and 2010 <= r["yr"] <= 2019]
            if len(tr) < 300:
                continue
            best = best0 = None
            for mu in MU_GRID[tour]:
                for sg in SIG_GRID:
                    ll = seq_loglik(tr, bo, mu, sg)
                    if best is None or ll < best[0]:
                        best = (ll, mu, sg)
                    if sg == 0.0 and (best0 is None or ll < best0[0]):
                        best0 = (ll, mu, sg)
            fit[(bo, surf)] = best[1:]
            fit_iid[(bo, surf)] = best0[1:]
            res["fitted"][f"bo{bo} {T.SURF_NAME[surf]}"] = dict(
                n_matches=len(tr), mu=best[1], sigma=best[2], loglik_per_match=round(best[0] / len(tr), 4),
                independent_sets_mu=best0[1], independent_sets_loglik_per_match=round(best0[0] / len(tr), 4))
    lines_t = {3: [19.5, 20.5, 21.5, 22.5, 23.5, 24.5], 5: [34.5, 36.5, 38.5, 40.5]}
    lines_h = [1.5, 2.5, 3.5, 4.5, 5.5]

    def ev(label, sel, params, bo_params=None):
        te = [r for r in rows if sel(r) and ((bo_params or r["bo"]), r["surf"]) in params]
        if len(te) < 300:
            return
        n = len(te)
        acc = collections.defaultdict(float)
        fbin = collections.defaultdict(lambda: [0, 0.0, 0])
        obin = collections.defaultdict(lambda: [0, 0.0, 0])
        hbin = collections.defaultdict(lambda: [0, 0.0, 0])
        sbin = collections.defaultdict(lambda: [0, 0.0, 0])
        for r in te:
            mu, sg = params[((bo_params or r["bo"]), r["surf"])]
            S = look(r["bo"], mu, sg, r["pf"])
            sa = sum(1 for a, b in r["sets"] if a > b)
            sb = len(r["sets"]) - sa
            tot = sum(a + b for a, b in r["sets"])
            mar = sum(a - b for a, b in r["sets"])
            f1 = 1.0 if r["sets"][0][0] > r["sets"][0][1] else 0.0
            acc["match_pred"] += S["p"]
            acc["match_act"] += r["fav_won"]
            acc["match_logloss"] -= math.log(S["p"] if r["fav_won"] else 1 - S["p"])
            acc["first_pred"] += S["first_set"]
            acc["first_act"] += f1
            acc["first_brier"] += (S["first_set"] - f1) ** 2
            acc["first_brier_match_prob"] += (r["pf"] - f1) ** 2
            k = min(int(S["first_set"] * 20), 19)
            fbin[k][0] += 1
            fbin[k][1] += S["first_set"]
            fbin[k][2] += f1
            for key, v in S["sets"].items():
                acc[f"sets_pred {key[0]}-{key[1]}"] += v
            acc[f"sets_act {sa}-{sb}"] += 1
            acc["sets_logloss"] -= math.log(max(S["sets"].get((sa, sb), 0), 1e-12))
            straight = min(sa, sb) == 0 and sa > sb
            ps = S["sets"].get((r["bo"] // 2 + 1, 0), 0.0)
            kb = min(int(ps * 10), 9)
            sbin[kb][0] += 1
            sbin[kb][1] += ps
            sbin[kb][2] += straight
            acc["tot_pred"] += sum(kk * v for kk, v in S["total"].items())
            acc["tot_act"] += tot
            acc["mar_pred"] += sum(kk * v for kk, v in S["margin"].items())
            acc["mar_act"] += mar
            for L in lines_t[r["bo"]]:
                po = sum(v for kk, v in S["total"].items() if kk > L)
                acc[f"over {L} pred"] += po
                acc[f"over {L} act"] += tot > L
                if L in (21.5, 22.5, 38.5):
                    kb = min(int(po * 10), 9)
                    obin[(L, kb)][0] += 1
                    obin[(L, kb)][1] += po
                    obin[(L, kb)][2] += tot > L
            for L in lines_h:
                ph = sum(v for kk, v in S["margin"].items() if kk > L)
                acc[f"fav -{L} pred"] += ph
                acc[f"fav -{L} act"] += mar > L
                if L == 3.5:
                    kb = min(int(ph * 10), 9)
                    hbin[kb][0] += 1
                    hbin[kb][1] += ph
                    hbin[kb][2] += mar > L
            acc["tb_sets_pred"] += S["tb_set"]
            acc["tb_sets_act"] += sum(1 for a, b in r["sets"] if a + b == 13) / len(r["sets"])
        o = {k: round(v / n, 4) for k, v in acc.items()}

        def rel(bins, scale, keyed=False):
            if keyed:
                return [dict(line=L, bin=f"{kb / scale:.1f}", n=v[0], predicted=round(v[1] / v[0], 3), actual=round(v[2] / v[0], 3))
                        for (L, kb), v in sorted(bins.items()) if v[0] >= 100]
            return [dict(bin=f"{k / scale:.2f}", n=v[0], predicted=round(v[1] / v[0], 3), actual=round(v[2] / v[0], 3))
                    for k, v in sorted(bins.items()) if v[0] >= 100]

        res["groups"][label] = dict(
            n=n, match=dict(predicted=o["match_pred"], actual=o["match_act"], logloss=o["match_logloss"]),
            first_set=dict(predicted=o["first_pred"], actual=o["first_act"], brier=o["first_brier"],
                           brier_using_match_prob=o["first_brier_match_prob"], reliability=rel(fbin, 20)),
            set_score={k[10:]: dict(predicted=o[k], actual=o.get("sets_act " + k[10:], 0.0)) for k in sorted(o) if k.startswith("sets_pred")},
            set_score_logloss=o["sets_logloss"], straight_sets_win_reliability=rel(sbin, 10),
            total_games=dict(predicted_mean=o["tot_pred"], actual_mean=o["tot_act"]),
            games_margin=dict(predicted_mean=o["mar_pred"], actual_mean=o["mar_act"]),
            over={k[5:-5]: dict(predicted=o[k], actual=o[k[:-5] + " act"]) for k in o if k.startswith("over") and k.endswith("pred")},
            over_reliability=rel(obin, 10, keyed=True),
            favourite_handicap={k[4:-5]: dict(predicted=o[k], actual=o[k[:-5] + " act"]) for k in o if k.startswith("fav") and k.endswith("pred")},
            favourite_minus_3_5_reliability=rel(hbin, 10),
            tiebreak_share_of_sets=dict(predicted=o["tb_sets_pred"], actual=o["tb_sets_act"]))

    is3 = lambda r: r["bo"] == 3 and r["yr"] >= TEST[0]
    is5 = lambda r: r["bo"] == 5 and r["yr"] >= TEST[0]
    ev("best of 3, 2020-2026, independent sets", is3, fit_iid)
    ev("best of 3, 2020-2026, day-form model", is3, fit)
    for sf in (0, 1, 2):
        ev(f"best of 3, {T.SURF_NAME[sf]}, 2020-2026, day-form model", lambda r, sf=sf: is3(r) and r["surf"] == sf, fit)
    ev("best of 5, 2020-2026, independent sets", is5, fit_iid)
    ev("best of 5, 2020-2026, day-form model, own parameters", is5, fit)
    ev("best of 5, 2020-2026, day-form model, best-of-3 parameters", is5, fit, bo_params=3)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "tennis_eval_results.json"))
    ap.add_argument("--skip-tune", action="store_true")
    a = ap.parse_args()
    res = dict(generated=time.strftime("%Y-%m-%d"), tune_seasons=TUNE, test_seasons=TEST, tours={})
    for tour in ("atp", "wta"):
        t0 = time.time()
        M, names = T.load(tour)
        n = len(names)
        R = dict(census=census(M))
        R["variants"] = variants(M, n)
        if not a.skip_tune:
            R["tuned"] = tune(M, n)
            R["tuned_vs_base_test_logloss"] = paired_gain(M, n, BASE, R["tuned"]["params"])
        R["surface_blend_gain_test_logloss"] = paired_gain(M, n, dict(BASE, w=0), BASE)
        R["recommended_vs_base_test_logloss"] = paired_gain(M, n, BASE, T.RECOMMENDED)
        R["recommended_params"] = T.RECOMMENDED
        out, state = T.run_elo(M, n, T.RECOMMENDED)
        c, _ = best_slope([logit(o[0]) for m, o in targets(M, out, *TUNE)])
        R["calibration"] = dict(
            slope_fitted_on_tune=c, test_raw=metrics_with_slope(M, out, 1.0, *TEST), test_with_slope=metrics_with_slope(M, out, c, *TEST),
            best_slope_on_test=best_slope([logit(o[0]) for m, o in targets(M, out, *TEST)])[0],
            reliability_test_raw=reliability(M, out, 1.0, *TEST), reliability_test_with_slope=reliability(M, out, c, *TEST),
            by_year={y: metrics_with_slope(M, out, c, y, y) for y in range(2015, 2027)},
            by_surface={T.SURF_NAME[s]: metrics_with_slope(M, out, c, *TEST, keep=lambda m, o, s=s: m["surf"] == s) for s in (0, 1, 2)},
            by_level={L: metrics_with_slope(M, out, c, *TEST, keep=lambda m, o, L=L: m["level"] == L) for L in ("G", "M", "500", "250", "125")},
            by_round={r: metrics_with_slope(M, out, c, *TEST, keep=lambda m, o, r=r: m["rnd"] == r) for r in ("R1", "R2", "R3", "R4", "QF", "SF", "F")})
        # production-style calibration: slope fitted on the three seasons before each test season,
        # on best-of-3 matches; best-of-5 matches go through the independent-sets identity
        roll = dict(n=0, ll=0.0, br=0.0, acc=0.0, slopes={})
        roll5 = dict(n=0, ll=0.0, br=0.0, acc=0.0, ll_raw=0.0)
        for y in range(TEST[0], TEST[1] + 1):
            cy, _ = best_slope([logit(o[0]) for m, o in targets(M, out, y - 3, y - 1, keep=lambda m, o: m["bo"] == 3)])
            roll["slopes"][y] = cy
            for m, o in targets(M, out, y, y):
                p = 1 / (1 + math.exp(-cy * logit(o[0])))
                if m["bo"] == 5:
                    p = T.bo5_from_bo3(p)
                    roll5["n"] += 1
                    roll5["ll"] -= math.log(p)
                    roll5["br"] += (1 - p) ** 2
                    roll5["acc"] += p > 0.5
                    roll5["ll_raw"] -= math.log(o[0])
                roll["n"] += 1
                roll["ll"] -= math.log(p)
                roll["br"] += (1 - p) ** 2
                roll["acc"] += p > 0.5
        R["calibration"]["rolling_3_season_slope"] = dict(
            slopes=roll["slopes"], test=dict(n=roll["n"], acc=round(roll["acc"] / roll["n"], 4), brier=round(roll["br"] / roll["n"], 4),
                                             logloss=round(roll["ll"] / roll["n"], 4)))
        if roll5["n"]:
            R["calibration"]["rolling_3_season_slope"]["best_of_5_matches"] = dict(
                n=roll5["n"], acc=round(roll5["acc"] / roll5["n"], 4), brier=round(roll5["br"] / roll5["n"], 4),
                logloss=round(roll5["ll"] / roll5["n"], 4), logloss_raw_elo=round(roll5["ll_raw"] / roll5["n"], 4))

        def final_p(m, o, slopes=roll["slopes"]):
            cy = slopes.get(m["yr"], c)
            p = 1 / (1 + math.exp(-cy * logit(o[0])))
            return T.bo5_from_bo3(p) if m["bo"] == 5 else p

        rb = collections.defaultdict(lambda: [0, 0.0, 0])
        for m, o in targets(M, out, *TEST):
            p = final_p(m, o)
            pf, won = (p, 1) if p >= 0.5 else (1 - p, 0)
            kk = min(int(pf / 0.05), 19)
            rb[kk][0] += 1
            rb[kk][1] += pf
            rb[kk][2] += won
        R["calibration"]["rolling_3_season_slope"]["reliability"] = [
            dict(bin=f"{kk * 0.05:.2f}-{(kk + 1) * 0.05:.2f}", n=v[0], predicted=round(v[1] / v[0], 4), actual=round(v[2] / v[0], 4))
            for kk, v in sorted(rb.items())]
        buckets = ((0, 5), (5, 10), (10, 20), (20, 50), (50, 150), (150, 99999))
        R["by_min_matches_played"] = {
            f"{lo}-{hi if hi < 99999 else 'up'}": dict(
                metrics_with_slope(M, out, c, *TEST, keep=lambda m, o, lo=lo, hi=hi: lo <= min(o[1], o[2]) < hi),
                best_slope=best_slope([logit(o[0]) for m, o in targets(M, out, *TEST, keep=lambda m, o, lo=lo, hi=hi: lo <= min(o[1], o[2]) < hi)] or [0.0])[0])
            for lo, hi in buckets}
        lay = {}
        for lo, hi in ((0, 22), (22, 45), (45, 90), (90, 180), (180, 365), (365, 99999)):
            # one player comes back after lo..hi days (in this data), the opponent played within 21 days
            pr = ac = 0.0
            k = 0
            for m, o in targets(M, out, *TEST):
                if min(o[1], o[2]) < 20 or o[3] < 0 or o[4] < 0:
                    continue
                long_is_winner = o[3] > o[4]
                g_long, g_short = max(o[3], o[4]), min(o[3], o[4])
                if not (lo <= g_long < hi) or g_short > 21 or o[3] == o[4]:
                    continue
                p = 1 / (1 + math.exp(-c * logit(o[0])))
                k += 1
                pr += p if long_is_winner else 1 - p
                ac += 1 if long_is_winner else 0
            if k >= 100:
                lay[f"{lo}-{hi if hi < 99999 else 'up'} days"] = dict(n=k, predicted_win_rate_of_returning_player=round(pr / k, 4),
                                                                    actual=round(ac / k, 4))
        R["layoff_returning_player_vs_opponent_in_rhythm"] = lay
        if tour == "atp":
            o5, _ = T.run_elo(M, n, dict(T.RECOMMENDED, bo5=1))
            k5 = lambda m, o: m["bo"] == 5 and m["major"]
            R["best_of_five"] = dict(
                raw=metrics_with_slope(M, out, 1.0, *TEST, keep=k5), raw_best_slope=best_slope([logit(o[0]) for m, o in targets(M, out, *TEST, keep=k5)])[0],
                transformed=metrics_with_slope(M, o5, 1.0, *TEST, keep=k5), transformed_best_slope=best_slope([logit(o[0]) for m, o in targets(M, o5, *TEST, keep=k5)])[0],
                raw_tune=metrics_with_slope(M, out, 1.0, *TUNE, keep=k5), transformed_tune=metrics_with_slope(M, o5, 1.0, *TUNE, keep=k5),
                reliability_raw=reliability(M, out, 1.0, *TEST, keep=k5, width=0.1), reliability_transformed=reliability(M, o5, 1.0, *TEST, keep=k5, width=0.1))
            b3 = lambda m, o: m["bo"] == 3
            R["best_of_three_only"] = dict(raw=metrics_with_slope(M, out, 1.0, *TEST, keep=b3),
                                           best_slope=best_slope([logit(o[0]) for m, o in targets(M, out, *TEST, keep=b3)])[0])
        R["fatigue"] = fatigue(M, out)
        p3, _ = T.calibrated(M, out, convert=False)
        R["markov"] = markov_eval(markov_rows(M, p3), tour)
        active = sum(1 for i in range(n) if state["last"][i] and M[-1]["day"] - state["last"][i] <= 365)
        R["state"] = dict(players=n, active_last_365_days=active, last_match=M[-1]["date"], seconds=round(time.time() - t0, 1))
        res["tours"][tour] = R
        print(tour, "done in", R["state"]["seconds"], "s", flush=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
