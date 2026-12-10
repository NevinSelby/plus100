"""Do the measured adjustments improve the walk-forward model? Rest, division, roof, wind.
Everything refitted on seasons before the season being predicted."""
import sys, math, itertools
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = pd.read_csv(os.path.join(WORK, "pred3.csv"), parse_dates=["date"])
P = d.played.values; S = d.season.values; H = d.home.values; A = d.away.values; N = d.neutral.values; res = d.result.values
HQ = d.home_qb_id.values; AQ = d.away_qb_id.values; tot = d.total.values


def qb_pass(k, R, cap, kh, kq, Rq, q0, hfa0=2.5):
    r = {}; qv = {}; out = np.zeros(len(d)); last = None; hfa = hfa0
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in r: r[t] *= (1.0 - R)
                for t in qv: qv[t] *= (1.0 - Rq)
            last = S[i]
        h, a = H[i], A[i]; rh = r.get(h, 0.0); ra = r.get(a, 0.0)
        hq, aq = HQ[i], AQ[i]
        known = isinstance(hq, str) and isinstance(aq, str)
        qh = qv.get(hq, q0) if known else 0.0; qa = qv.get(aq, q0) if known else 0.0
        pred = rh + qh - ra - qa + (0.0 if N[i] else hfa); out[i] = pred
        if not P[i]: continue
        err = max(-cap, min(cap, res[i])) - pred
        r[h] = rh + k * err; r[a] = ra - k * err
        if known:
            qv[hq] = qh + kq * err; qv[aq] = qa - kq * err
        if not N[i]: hfa += kh * err
    return out


def tot_pass(k, R, cap, kmu, mu0=42.0):
    t = {}; out = np.zeros(len(d)); last = None; mu = mu0
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for x in t: t[x] *= (1.0 - R)
            last = S[i]
        h, a = H[i], A[i]; th = t.get(h, 0.0); ta = t.get(a, 0.0)
        pred = mu + th + ta; out[i] = pred
        if not P[i]: continue
        err = max(-cap, min(cap, tot[i] - pred))
        t[h] = th + k * err; t[a] = ta + k * err; mu += kmu * err
    return out


mg = {}
for k, R, kq, Rq, q0 in itertools.product([0.04, 0.05, 0.06], [0.4, 0.5], [0.02, 0.03, 0.04], [0.0, 0.1], [0.0, -1.0, -2.0, -3.0]):
    mg[(k, R, kq, Rq, q0)] = qb_pass(k, R, 28, 0.001, kq, Rq, q0)
tg = {}
for k, R, kmu in itertools.product([0.03, 0.04, 0.05], [0.3, 0.4, 0.5], [0.001, 0.002, 0.005]):
    tg[(k, R, kmu)] = tot_pass(k, R, 99, kmu)

rest = np.clip((d.home_rest - d.away_rest).values.astype(float), -7, 7)
rest = np.where(d.game_type.values == "REG", rest, np.clip((d.home_rest - d.away_rest).values.astype(float), -7, 7))
div = (d.div_game.values * (1 - N)).astype(float)
indoor = d.roof.isin(["dome", "closed"]).values.astype(float)
wind_known = d.wind.notna().values & ~d.roof.isin(["dome", "closed"]).values
windx = np.where(wind_known, np.maximum(d.wind.fillna(0).values - 10.0, 0.0), 0.0)
late = ((d.week.values >= 15) & (d.game_type.values == "REG")).astype(float)

out = {c: np.full(len(d), np.nan) for c in ("m_base", "m_rest", "m_rest_div", "t_base", "t_roof", "t_roof_wind")}
coefs = []
for season in range(2015, 2027):
    trn = P & (S >= 2002) & (S < season); te = S == season
    key = min(mg, key=lambda kk: np.mean((res[trn] - mg[kk][trn]) ** 2)); base = mg[key]
    r_ = res - base
    b1 = np.dot(rest[trn], r_[trn]) / np.dot(rest[trn], rest[trn])
    X = np.column_stack([rest, div]); b2 = np.linalg.lstsq(X[trn], r_[trn], rcond=None)[0]
    out["m_base"][te] = base[te]; out["m_rest"][te] = base[te] + b1 * rest[te]; out["m_rest_div"][te] = base[te] + X[te] @ b2
    tkey = min(tg, key=lambda kk: np.mean((tot[trn] - tg[kk][trn]) ** 2)); tb = tg[tkey]
    tr_ = tot - tb
    Xr = np.column_stack([np.ones(len(d)), indoor]); c1 = np.linalg.lstsq(Xr[trn], tr_[trn], rcond=None)[0]
    trw = trn & (wind_known | (indoor == 1))    # fit wind only where weather is known or irrelevant
    Xw = np.column_stack([np.ones(len(d)), indoor, windx]); c2 = np.linalg.lstsq(Xw[trw], tr_[trw], rcond=None)[0]
    out["t_base"][te] = tb[te]; out["t_roof"][te] = tb[te] + Xr[te] @ c1; out["t_roof_wind"][te] = tb[te] + Xw[te] @ c2
    coefs.append(dict(season=season, m_cfg=key, rest_per_day=round(b1, 3), rest2=round(b2[0], 3), div=round(b2[1], 3), t_cfg=tkey,
                      roof_const=round(c1[0], 2), roof_indoor=round(c1[1], 2), w_const=round(c2[0], 2), w_indoor=round(c2[1], 2), w_wind=round(c2[2], 3)))
print(pd.DataFrame(coefs).to_string())
ev = P & (S >= 2015)
for c in ("m_base", "m_rest", "m_rest_div"):
    x = out[c][ev]; m = metrics(x, res[ev], np.std(res[ev] - x), c)
    print({k: (round(v, 4) if not isinstance(v, str) else v) for k, v in m.items()})
x = d.spread_line.values[ev]; print({k: (round(v, 4) if not isinstance(v, str) else v) for k, v in metrics(x, res[ev], np.std(res[ev] - x), "closing").items()})
for c in ("t_base", "t_roof", "t_roof_wind"):
    e = tot[ev] - out[c][ev]; print(c, "n", ev.sum(), "MAE %.3f RMSE %.3f bias %+.3f" % (np.mean(np.abs(e)), math.sqrt(np.mean(e ** 2)), e.mean()))
    k = ev & wind_known
    e = tot[k] - out[c][k]; print("    outdoor games with wind recorded: n", k.sum(), "MAE %.3f RMSE %.3f" % (np.mean(np.abs(e)), math.sqrt(np.mean(e ** 2))))
e = tot[ev] - d.total_line.values[ev]; print("closing total MAE %.3f RMSE %.3f" % (np.mean(np.abs(e)), math.sqrt(np.mean(e ** 2))))
k = ev & wind_known; e = tot[k] - d.total_line.values[k]; print("    closing total on outdoor wind-known: MAE %.3f RMSE %.3f" % (np.mean(np.abs(e)), math.sqrt(np.mean(e ** 2))))


def ols(y, X, names):
    b = np.linalg.lstsq(X, y, rcond=None)[0]; r = y - X @ b
    XtXi = np.linalg.inv(X.T @ X); meat = (X * r[:, None]).T @ (X * r[:, None]); se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
    return {n: f"{bi:+.3f} +-{si:.3f}" for n, bi, si in zip(names, b, se)}


one = np.ones(ev.sum())
print("margin ~ model + spread:", ols(res[ev], np.column_stack([out["m_rest"][ev], d.spread_line.values[ev]]), ["model(QB+rest)", "spread"]))
print("total ~ const + model + total_line:", ols(tot[ev], np.column_stack([one, out["t_roof_wind"][ev], d.total_line.values[ev]]), ["const", "model(roof+wind)", "total_line"]))
print("total ~ const + base model + total_line:", ols(tot[ev], np.column_stack([one, out["t_base"][ev], d.total_line.values[ev]]), ["const", "base", "total_line"]))
# is the negative weight stable by era? use fixed config for 2002-2014
tb = tg[(0.04, 0.4, 0.002)]
for a, b in ((2002, 2008), (2009, 2014), (2015, 2020), (2021, 2026)):
    k = P & (S >= a) & (S <= b)
    print("  ", a, b, "n", k.sum(), ols(tot[k], np.column_stack([np.ones(k.sum()), tb[k], d.total_line.values[k]]), ["const", "base", "total_line"]))
# total disagreements with the adjusted model
diff = out["t_roof_wind"][ev] - d.total_line.values[ev]
for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (2, 99)):
    kk = (np.abs(diff) >= lo) & (np.abs(diff) < hi)
    print(f"  adjusted total model vs total line |diff| in [{lo},{hi}):", fmt_ats(*ats(diff[kk] > 0, tot[ev][kk], d.total_line.values[ev][kk])))
print("  fade the model (bet against it) when it is 3+ away:", fmt_ats(*ats(diff[np.abs(diff) >= 3] < 0, tot[ev][np.abs(diff) >= 3], d.total_line.values[ev][np.abs(diff) >= 3])))
diff = out["m_rest"][ev] - d.spread_line.values[ev]
for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (2, 99), (4, 99)):
    kk = (np.abs(diff) >= lo) & (np.abs(diff) < hi)
    print(f"  QB+rest model vs spread |diff| in [{lo},{hi}):", fmt_ats(*ats(diff[kk] > 0, res[ev][kk], d.spread_line.values[ev][kk])))

# O/U records by roof and wind (all at closing total)
p = d[P & (S >= 2002)]
print("\n== over/under records at the closing total ==")
for lab, q in (("2002-2026", p), ("2015-2026", p[p.season >= 2015]), ("2002-2014", p[p.season < 2015]), ("2021-2026", p[p.season >= 2021])):
    ind = q[q.roof.isin(["dome", "closed"])]; outd = q[~q.roof.isin(["dome", "closed"])]
    print(lab, "indoor OVER:", fmt_ats(*ats(np.ones(len(ind), bool), ind.total, ind.total_line)))
    print(lab, "outdoor OVER:", fmt_ats(*ats(np.ones(len(outd), bool), outd.total, outd.total_line)))
    w = outd[outd.wind >= 15]; print(lab, "outdoor wind>=15 UNDER:", fmt_ats(*ats(np.zeros(len(w), bool), w.total, w.total_line)))
    w = outd[outd.wind.between(10, 14)]; print(lab, "outdoor wind 10-14 UNDER:", fmt_ats(*ats(np.zeros(len(w), bool), w.total, w.total_line)))
    w = outd[outd.wind < 10]; print(lab, "outdoor wind <10 OVER:", fmt_ats(*ats(np.ones(len(w), bool), w.total, w.total_line)))
# sd of model residuals (for the product's sigma when no market line)
print("\nresidual SD 2015+: QB+rest margin model %.2f ; total model %.2f ; corr(margin resid, total resid) %.3f" % (
    np.std(res[ev] - out["m_rest"][ev]), np.std(tot[ev] - out["t_roof_wind"][ev]), np.corrcoef(res[ev] - out["m_rest"][ev], tot[ev] - out["t_roof_wind"][ev])[0, 1]))
for c in out: d[c] = out[c]
d.to_csv(os.path.join(WORK, "pred4.csv"), index=False)
