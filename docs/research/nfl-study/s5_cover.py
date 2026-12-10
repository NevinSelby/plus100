"""Cover probability methods compared out of sample: normal vs key-number pmf, with and without
median-matching the location to the closing spread. Alt lines and teaser legs."""
import sys, math
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = load(); p = d[d.played].copy()
p["fav_m"] = np.where(p.spread_line >= 0, p.result, -p.result); p["abs_s"] = p.spread_line.abs()
MAXM = 70; ms = np.arange(-MAXM, MAXM + 1)


def smooth(mu, sigma):
    mu = np.asarray(mu, float)[:, None]
    return ncdf_v((ms[None, :] + 0.5 - mu) / sigma) - ncdf_v((ms[None, :] - 0.5 - mu) / sigma)


def fit_w(q, sigma, pool_from=22):
    pm = smooth(q.spread_line.values, sigma)
    w = np.ones(MAXM + 1); am = q.result.abs().values
    expc = np.array([pm[:, ms == k].sum() + (pm[:, ms == -k].sum() if k else 0.0) for k in range(MAXM + 1)])
    obs = np.array([(am == k).sum() for k in range(MAXM + 1)], float)
    w[:pool_from] = obs[:pool_from] / expc[:pool_from]
    w[pool_from:] = obs[pool_from:].sum() / expc[pool_from:].sum()
    return w


def keyed(mu, sigma, w):
    pm = smooth(mu, sigma) * w[np.abs(ms)][None, :]
    return pm / pm.sum(1, keepdims=True)


def p_over(pm, line):
    """P(M > line) and P(M == line) per row."""
    line = np.asarray(line, float)[:, None]
    return (pm * (ms[None, :] > line)).sum(1), (pm * (ms[None, :] == line)).sum(1)


def match_location(s, sigma, w, target=0.5, iters=30):
    """find mu so that keyed P(M > s | not push) = target. Vectorised bisection."""
    s = np.asarray(s, float); lo = s - 4.0; hi = s + 4.0
    for _ in range(iters):
        mid = (lo + hi) / 2
        pm = keyed(mid, sigma, w); a, b = p_over(pm, s)
        val = a / (1 - b)
        lo = np.where(val < target, mid, lo); hi = np.where(val >= target, mid, hi)
    return (lo + hi) / 2


print("== ATS by closing spread bucket: does the favourite cover 50%? ==")
for lab, q in (("1999-2026", p), ("2015-2026", p[p.season >= 2015])):
    for lo, hi in ((1, 2.5), (3, 3), (3.5, 3.5), (4, 6.5), (7, 7), (7.5, 9.5), (10, 30)):
        g = q[(q.abs_s >= lo) & (q.abs_s <= hi)]
        w_ = (g.fav_m > g.abs_s).sum(); l_ = (g.fav_m < g.abs_s).sum()
        print(f"  {lab} fav -{lo} to -{hi}: fav covers {w_}-{l_} = {100*w_/(w_+l_):.1f}% +-{100*math.sqrt(.25/(w_+l_)):.1f}")

rows = []
offs = [-10, -7, -6, -3.5, -3, -2.5, -1.5, -1, -0.5, 0.5, 1, 1.5, 2.5, 3, 3.5, 6, 7, 10]
acc = {m: {o: [0.0, 0.0, 0] for o in offs} for m in ("normal", "keyed", "keyed_matched")}
calib = []
shift_report = None
for season in range(2015, 2027):
    tr = p[p.season < season]; te = p[p.season == season]
    sg = (tr.result - tr.spread_line).std(); w = fit_w(tr[tr.season >= 1999], sg)
    s = te.spread_line.values; r = te.result.values
    pn = smooth(s, sg); pk = keyed(s, sg, w)
    mu_m = match_location(s, sg, w); pkm = keyed(mu_m, sg, w)
    for o in offs:
        line = s + o
        y_win = (r > line); y_push = (r == line)
        for name, pm in (("normal", pn), ("keyed", pk), ("keyed_matched", pkm)):
            a, b = p_over(pm, line)
            if name == "normal":
                # continuous normal treats whole-number lines as no-push
                a = 1 - ncdf_v((line - s) / sg); b = np.zeros(len(a))
            pr = np.clip(a / (1 - b), 1e-6, 1 - 1e-6)
            k = ~y_push
            acc[name][o][0] += np.sum((pr[k] - y_win[k]) ** 2)
            acc[name][o][1] += -np.sum(np.where(y_win[k], np.log(pr[k]), np.log(1 - pr[k])))
            acc[name][o][2] += int(k.sum())
            if o in (-6, -3, -1, 1, 3, 6):
                calib.append(pd.DataFrame({"method": name, "off": o, "abs_s": np.abs(s)[k], "fav_home": (s > 0)[k], "pred": pr[k], "y": y_win[k].astype(float), "s": s[k]}))
print("\n== out-of-sample (2015-2026) Brier / log-loss for 'home margin > closing spread + offset' ==")
print("offset   n     Brier normal  keyed   keyed+matched | logloss normal  keyed  keyed+matched")
for o in offs:
    n = acc["normal"][o][2]
    print(f"{o:+5.1f} {n:5d}   {acc['normal'][o][0]/n:.5f}  {acc['keyed'][o][0]/n:.5f}  {acc['keyed_matched'][o][0]/n:.5f}   | {acc['normal'][o][1]/n:.5f}  {acc['keyed'][o][1]/n:.5f}  {acc['keyed_matched'][o][1]/n:.5f}")
tot = {m: sum(acc[m][o][1] for o in offs) / sum(acc[m][o][2] for o in offs) for m in acc}
print("mean logloss over all offsets:", {k: round(v, 5) for k, v in tot.items()})
tot = {m: sum(acc[m][o][0] for o in offs) / sum(acc[m][o][2] for o in offs) for m in acc}
print("mean Brier over all offsets:", {k: round(v, 5) for k, v in tot.items()})

C = pd.concat(calib)
print("\n== teaser-leg style calibration, out of sample 2015-2026 ==")
# home team teased +6 (offset -6 on the line the home margin must beat)
for name in ("normal", "keyed", "keyed_matched"):
    g = C[(C.method == name)]
    # Wong dog legs where home is the dog +1.5..+2.5: spread_line in [-2.5,-1.5], home margin > s-6
    a = g[(g.off == -6) & (g.s >= -2.5) & (g.s <= -1.5)]
    b = g[(g.off == -6) & (g.s >= 7.5) & (g.s <= 8.5)]       # home fav -7.5..-8.5 teased to -1.5..-2.5
    c = g[(g.off == 6) & (g.s <= -7.5) & (g.s >= -8.5)]      # away fav: home margin > s+6 must FAIL -> away leg wins = 1-y
    e = g[(g.off == 6) & (g.s >= 1.5) & (g.s <= 2.5)]        # away dog +1.5..2.5: away leg wins if home margin < s+6
    pred = np.concatenate([a.pred, b.pred, 1 - c.pred, 1 - e.pred]); y = np.concatenate([a.y, b.y, 1 - c.y, 1 - e.y])
    print(f"  {name:14s} Wong legs: n={len(y)} predicted {pred.mean():.4f} actual {y.mean():.4f}")
    o_ = g[(g.off == -6) & ~(((g.s >= -2.5) & (g.s <= -1.5)) | ((g.s >= 7.5) & (g.s <= 8.5)))]
    print(f"  {name:14s} other home +6 legs: n={len(o_)} predicted {o_.pred.mean():.4f} actual {o_.y.mean():.4f}")
    for lo, hi in ((-30, -9), (-8.5, -7.5), (-7, -6), (-5.5, -4), (-3.5, -3), (-2.5, -1.5), (-1, 1), (1.5, 2.5), (3, 3.5), (4, 5.5), (6, 7), (7.5, 8.5), (9, 30)):
        q = g[(g.off == -6) & (g.s >= lo) & (g.s <= hi)]
        if name != "normal" or True:
            print(f"      home line {(-lo):+.1f}..{(-hi):+.1f} -> teased 6: n={len(q)} pred {q.pred.mean():.3f} actual {q.y.mean():.3f}")

# how big is the matched shift, and does the keyed pmf mean differ from its location?
sg = (p[p.season >= 2015].result - p[p.season >= 2015].spread_line).std(); w = fit_w(p[p.season >= 2015], sg)
grid = np.arange(-14, 14.5, 0.5)
mu = match_location(grid, sg, w)
pm = keyed(mu, sg, w); mean = (pm * ms[None, :]).sum(1)
print("\nclosing spread -> matched location -> mean of keyed pmf (2015+ weights, sigma %.2f)" % sg)
print(pd.DataFrame({"spread": grid, "location": mu.round(2), "pmf_mean": mean.round(2), "P(home win)": ((pm * (ms[None, :] > 0)).sum(1) / (1 - pm[:, ms == 0].sum(1))).round(3),
                    "normal P(win)": ncdf_v(grid / sg).round(3)}).iloc[28:].to_string())
pm0 = keyed(grid, sg, w)
print("without matching: mean of keyed pmf at location = spread:", dict(zip(grid[28:40], (pm0 * ms[None, :]).sum(1).round(2)[28:40])))

# moneyline calibration out-of-sample: P(home win) from closing spread via each method vs de-vig moneyline
ev = p[(p.season >= 2015) & (p.result != 0)].copy()
res_rows = []
out = []
for season in range(2015, 2027):
    tr = p[p.season < season]; te = ev[ev.season == season]
    sg_ = (tr.result - tr.spread_line).std(); w_ = fit_w(tr, sg_)
    s = te.spread_line.values
    pn = ncdf_v(s / sg_)
    pk_ = keyed(match_location(s, sg_, w_), sg_, w_); a, b = p_over(pk_, np.zeros(len(s))); pkw = a / (1 - b)
    out.append(pd.DataFrame({"y": (te.result.values > 0).astype(float), "normal": pn, "keyed": pkw, "hml": te.home_moneyline.values, "aml": te.away_moneyline.values, "s": s}))
O = pd.concat(out)
def imp(ml): return np.where(ml < 0, -ml / (-ml + 100.0), 100.0 / (ml + 100.0))
O["ml"] = imp(O.hml) / (imp(O.hml) + imp(O.aml))
for c in ("normal", "keyed", "ml"):
    k = O[c].notna()
    print(f"P(home win) from {c}: n={k.sum()} Brier {np.mean((O[c][k]-O.y[k])**2):.5f} logloss {-np.mean(O.y[k]*np.log(O[c][k])+(1-O.y[k])*np.log(1-O[c][k])):.5f}")
O["b"] = pd.cut(O.s.abs(), [0, 1.75, 2.75, 3.25, 5.75, 7.25, 10.25, 40])
O["favwin"] = np.where(O.s > 0, O.y, 1 - O.y)
for c in ("normal", "keyed", "ml"):
    O["f_" + c] = np.where(O.s > 0, O[c], 1 - O[c])
print(O[O.s != 0].groupby("b", observed=True).agg(n=("y", "size"), actual=("favwin", "mean"), normal=("f_normal", "mean"), keyed=("f_keyed", "mean"), moneyline=("f_ml", "mean")).round(3))
