"""Section 1b: refinements. Online HFA, offence/defence ratings (margin + total from one pass),
market-implied ratings. Walk-forward config selection as in s1."""
import sys, math, itertools, time
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = pd.read_csv(os.path.join(WORK, "pred.csv"), parse_dates=["date"])
P = d.played.values; res = d.result.values; tot = d.total.values; S = d.season.values
BURN, EVAL0 = 2002, 2015
H = d.home.values; A = d.away.values; N = d.neutral.values
HS = d.home_score.values; AS = d.away_score.values


def pts_pass_hfa(k, R, cap, kh, hfa0=2.5):
    r = {}; out = np.zeros(len(d)); hf = np.zeros(len(d)); last = None; hfa = hfa0
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in r: r[t] *= (1.0 - R)
            last = S[i]
        h, a = H[i], A[i]
        rh = r.get(h, 0.0); ra = r.get(a, 0.0)
        pred = rh - ra + (0.0 if N[i] else hfa)
        out[i] = pred; hf[i] = hfa
        if not P[i]: continue
        err = max(-cap, min(cap, res[i])) - pred
        r[h] = rh + k * err; r[a] = ra - k * err
        if not N[i]: hfa += kh * err
    return out, hf


def od_pass(k, R, cap, kh, kmu, hfa0=2.5, mu0=21.0):
    """Offence/defence points ratings. Expected home points = mu + off_h - def_a + hfa/2,
    away points = mu + off_a - def_h - hfa/2. def is 'points prevented' (higher is better).
    cap limits each team's single-game points surprise used in the update."""
    off = {}; de = {}; last = None; hfa = hfa0; mu = mu0
    pm = np.zeros(len(d)); pt = np.zeros(len(d))
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in off: off[t] *= (1.0 - R); de[t] *= (1.0 - R)
            last = S[i]
        h, a = H[i], A[i]
        oh = off.get(h, 0.0); oa = off.get(a, 0.0); dh = de.get(h, 0.0); da = de.get(a, 0.0)
        hh = 0.0 if N[i] else hfa / 2.0
        eh = mu + oh - da + hh; ea = mu + oa - dh - hh
        pm[i] = eh - ea; pt[i] = eh + ea
        if not P[i]: continue
        e1 = max(-cap, min(cap, HS[i] - eh)); e2 = max(-cap, min(cap, AS[i] - ea))
        off[h] = oh + k * e1; de[a] = da - k * e1
        off[a] = oa + k * e2; de[h] = dh - k * e2
        mu += kmu * (e1 + e2) / 2.0
        if not N[i]: hfa += kh * (e1 - e2)
    return pm, pt


def select_wf(preds, y, scale_fit=False):
    out = np.full(len(d), np.nan); chosen = {}
    for season in sorted(set(S[S >= EVAL0])):
        tr = P & (S >= BURN) & (S < season)
        best = None
        for key, x in preds.items():
            mse = np.mean((y[tr] - x[tr]) ** 2)
            if best is None or mse < best[0]: best = (mse, key)
        te = S == season
        out[te] = preds[best[1]][te]; chosen[season] = best[1]
    return out, chosen


t0 = time.time()
ph = {}
for k, R, cap, kh in itertools.product([0.06, 0.07, 0.08, 0.09, 0.10], [0.3, 0.4, 0.5], [21, 28], [0.0, 0.001, 0.002, 0.004, 0.008]):
    ph[(k, R, cap, kh)] = pts_pass_hfa(k, R, cap, kh)[0]
print("pts+hfa grid", len(ph), round(time.time() - t0, 1), "s")
pth_wf, ch = select_wf(ph, res)
print("pts+online HFA chosen:", {s: v for s, v in ch.items()})
tr = P & (S >= BURN)
rows = sorted((math.sqrt(np.mean((res[tr] - x[tr]) ** 2)), key) for key, x in ph.items())
print("best on 2002-2026", rows[:6])
d["pth_wf"] = pth_wf

t0 = time.time()
odm = {}; odt = {}
for k, R, cap, kh, kmu in itertools.product([0.04, 0.05, 0.06, 0.07, 0.08, 0.10], [0.3, 0.4, 0.5, 0.6], [14, 21, 99], [0.002, 0.004], [0.002, 0.005, 0.01, 0.02]):
    m, t = od_pass(k, R, cap, kh, kmu)
    odm[(k, R, cap, kh, kmu)] = m; odt[(k, R, cap, kh, kmu)] = t
print("od grid", len(odm), round(time.time() - t0, 1), "s")
odm_wf, chm = select_wf(odm, res)
odt_wf, cht = select_wf(odt, tot)
print("OD margin chosen:", chm)
print("OD total chosen:", cht)
# a single config chosen on the sum of normalised losses
out_m = np.full(len(d), np.nan); out_t = np.full(len(d), np.nan); chj = {}
for season in sorted(set(S[S >= EVAL0])):
    trn = P & (S >= BURN) & (S < season)
    best = None
    for key in odm:
        l = np.mean((res[trn] - odm[key][trn]) ** 2) / 185.0 + np.mean((tot[trn] - odt[key][trn]) ** 2) / 185.0
        if best is None or l < best[0]: best = (l, key)
    te = S == season
    out_m[te] = odm[best[1]][te]; out_t[te] = odt[best[1]][te]; chj[season] = best[1]
print("OD joint chosen:", chj)
d["odm_wf"] = odm_wf; d["odt_wf"] = odt_wf; d["odjm_wf"] = out_m; d["odjt_wf"] = out_t
rows = sorted((math.sqrt(np.mean((res[tr] - x[tr]) ** 2)), key) for key, x in odm.items())
print("OD margin best 2002-2026", rows[:4])
rows = sorted((math.sqrt(np.mean((tot[tr] - x[tr]) ** 2)), key) for key, x in odt.items())
print("OD total best 2002-2026", rows[:4], "worst", rows[-1])

# ---------- market-implied ratings: ridge on past closing lines ----------
teams = sorted(set(d.home) | set(d.away)); tix = {t: i for i, t in enumerate(teams)}; nT = len(teams)
hi = d.home.map(tix).values; ai = d.away.map(tix).values
dates = d.date.values.astype("datetime64[D]").astype(int)
wk = S * 100 + d.week.values; weeks = sorted(set(wk))
spr = d.spread_line.values; tl = d.total_line.values


def ridge_target(y, lam, half_life, total=False, window_days=800):
    out = np.full(len(d), np.nan)
    for w in weeks:
        te = np.where(wk == w)[0]
        t_now = dates[te].min()
        trn = np.where(P & (dates < t_now) & (dates > t_now - window_days) & ~np.isnan(y))[0]
        if len(trn) < 60:
            continue
        wgt = 0.5 ** ((t_now - dates[trn]) / half_life)
        X = np.zeros((len(trn), nT + 1))
        if total:
            X[np.arange(len(trn)), hi[trn]] = 1.0; X[np.arange(len(trn)), ai[trn]] += 1.0; X[:, nT] = 1.0
        else:
            X[np.arange(len(trn)), hi[trn]] = 1.0; X[np.arange(len(trn)), ai[trn]] -= 1.0; X[:, nT] = 1.0 - N[trn]
        XtW = X.T * wgt
        pen = np.eye(nT + 1) * lam; pen[nT, nT] = 0.0
        b = np.linalg.solve(XtW @ X + pen, XtW @ y[trn])
        if total:
            out[te] = b[hi[te]] + b[ai[te]] + b[nT]
        else:
            out[te] = b[hi[te]] - b[ai[te]] + b[nT] * (1.0 - N[te])
    return out


t0 = time.time()
mk = {}
for lam, hl in itertools.product([0.1, 0.3, 1.0, 2.0], [20, 30, 45, 70, 120]):
    mk[(lam, hl)] = ridge_target(spr, lam, hl)
print("market-implied grid", round(time.time() - t0, 1), "s")
for key, x in sorted(mk.items(), key=lambda kv: np.nanmean((res[tr & ~np.isnan(kv[1])] - kv[1][tr & ~np.isnan(kv[1])]) ** 2))[:5]:
    ok = tr & ~np.isnan(x)
    print("  mkt-implied", key, "RMSE vs result", round(math.sqrt(np.mean((res[ok] - x[ok]) ** 2)), 3),
          "MAE vs closing spread", round(np.mean(np.abs(spr[ok] - x[ok])), 3))
mki_wf, chk = select_wf(mk, res)
print("market-implied chosen:", chk)
d["mki_wf"] = mki_wf
mkt = {}
for lam, hl in itertools.product([0.1, 0.3, 1.0, 2.0], [20, 30, 45, 70, 120]):
    mkt[(lam, hl)] = ridge_target(tl, lam, hl, total=True)
mkt_wf, chkt = select_wf(mkt, tot)
print("market-implied total chosen:", chkt)
d["mkit_wf"] = mkt_wf

ev = P & (S >= EVAL0)
rows = []
for col, lab in (("elo_wf", "Elo MOV"), ("pts_wf", "Points rating, fixed HFA"), ("pth_wf", "Points rating, online HFA"),
                 ("ridge_wf", "Ridge margin"), ("odm_wf", "Off/def rating (margin-tuned)"), ("odjm_wf", "Off/def rating (joint-tuned)"),
                 ("ens_wf", "Mean of Elo, points, ridge"), ("mki_wf", "Market-implied rating (past closing lines)"), ("spread_line", "Closing spread")):
    x = d[col].values[ev]
    m = metrics(x, res[ev], np.std(res[ev] - x), lab); rows.append(m)
print(pd.DataFrame(rows).round(4).to_string())
rows = []
for col, lab in (("odt_wf", "Off/def total (total-tuned)"), ("odjt_wf", "Off/def total (joint-tuned)"), ("mkit_wf", "Market-implied total"), ("total_line", "Closing total")):
    x = d[col].values[ev]; e = tot[ev] - x
    rows.append(dict(label=lab, n=len(x), mae=np.mean(np.abs(e)), rmse=math.sqrt(np.mean(e ** 2)), bias=np.mean(e)))
lm = np.array([np.mean(tot[P & (S == s - 1)]) for s in S])  # last season's league mean
e = tot[ev] - lm[ev]; rows.append(dict(label="Last season league mean total", n=int(ev.sum()), mae=np.mean(np.abs(e)), rmse=math.sqrt(np.mean(e ** 2)), bias=np.mean(e)))
print(pd.DataFrame(rows).round(4).to_string())
d.to_csv(os.path.join(WORK, "pred2.csv"), index=False)
