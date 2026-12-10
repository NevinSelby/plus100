"""Section 1: candidate team-strength models, walk-forward. Produces a parquet-free
CSV of per-game predictions for later sections."""
import sys, math, itertools, time
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = load()
P = d.played.values
res = d.result.values
S = d.season.values
BURN = 2002          # seasons before this are warm-up only, never scored
EVAL0 = 2015
print("games", len(d), "played", P.sum())

# ---------------- Elo-MOV grid ----------------
t0 = time.time()
Ks = [12, 16, 20, 24, 28, 32]
Rs = [0.0, 0.2, 0.3, 0.4, 0.5, 0.6]
Hs = [0, 20, 30, 40, 50, 60, 70]
elo = {}
for K, R, H in itertools.product(Ks, Rs, Hs):
    elo[(K, R, H)] = elo_pass(d, K, R, H)[0]
print("elo grid", len(elo), "passes in", round(time.time() - t0, 1), "s")

# ---------------- points rating grid ----------------
t0 = time.time()
ks = [0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10]
Rp = [0.2, 0.3, 0.4, 0.5, 0.6]
Hp = [1.0, 1.5, 2.0, 2.5, 3.0]
caps = [14, 21, 28, 99]
pts = {}
for k, R, H, c in itertools.product(ks, Rp, Hp, caps):
    pts[(k, R, H, c)] = pts_pass(d, k, R, H, c)[0]
print("pts grid", len(pts), "passes in", round(time.time() - t0, 1), "s")


SIG = {}
FULL = {}


def select_walkforward(preds, scale_fit=False):
    """For each season >= EVAL0 choose the config with the lowest margin MSE on
    seasons BURN..season-1 (played games only), then use that config for the season.
    scale_fit: fit slope through origin (Elo points -> margin points) on the same past data."""
    out = np.full(len(d), np.nan)
    sig = np.full(len(d), np.nan)      # walk-forward sigma: training RMSE of the chosen config
    full = {}                          # season -> the chosen config's predictions for every game
    chosen = {}
    for season in sorted(set(S[S >= EVAL0])):
        tr = P & (S >= BURN) & (S < season)
        best = None
        for key, x in preds.items():
            if scale_fit:
                b = np.dot(x[tr], res[tr]) / np.dot(x[tr], x[tr])
            else:
                b = 1.0
            mse = np.mean((res[tr] - b * x[tr]) ** 2)
            if best is None or mse < best[0]:
                best = (mse, key, b)
        te = S == season
        out[te] = best[2] * preds[best[1]][te]
        sig[te] = math.sqrt(best[0])
        full[season] = best[2] * preds[best[1]]
        chosen[season] = (best[1], round(best[2], 5), round(best[0], 3))
    SIG[id(out)] = sig
    FULL[id(out)] = full
    return out, chosen


elo_wf, elo_ch = select_walkforward(elo, scale_fit=True)
pts_wf, pts_ch = select_walkforward(pts)
print("Elo chosen per season (K, regress, HFA elo), slope pts per elo, train MSE")
for s, v in elo_ch.items():
    print(" ", s, v, " => Elo per point", round(1 / v[1], 1), " HFA pts", round(v[0][2] * v[1], 2))
print("Pts chosen per season (k, regress, hfa pts, cap)")
for s, v in pts_ch.items():
    print(" ", s, v)

# sensitivity surface for Elo on 2002-2014 and full
for lab, tr in (("2002-2014", P & (S >= BURN) & (S < 2015)), ("2002-2026", P & (S >= BURN))):
    rows = []
    for key, x in elo.items():
        b = np.dot(x[tr], res[tr]) / np.dot(x[tr], x[tr])
        rows.append((math.sqrt(np.mean((res[tr] - b * x[tr]) ** 2)), key, round(1 / b, 1)))
    rows.sort()
    print("Elo best by RMSE on", lab, rows[:5], " worst", rows[-1])
    rows = []
    for key, x in pts.items():
        rows.append((math.sqrt(np.mean((res[tr] - x[tr]) ** 2)), key))
    rows.sort()
    print("Pts best by RMSE on", lab, rows[:5], " worst", rows[-1])

# ---------------- ridge margin rating (weekly refit, time-decayed) ----------------
teams = sorted(set(d.home) | set(d.away))
tix = {t: i for i, t in enumerate(teams)}
nT = len(teams)
hi = d.home.map(tix).values; ai = d.away.map(tix).values
dates = d.date.values.astype("datetime64[D]").astype(int)
neu = d.neutral.values
wk = d.season.values * 100 + d.week.values
weeks = sorted(set(wk))


def ridge_pass(lam, half_life, cap, window_days=1500):
    out = np.full(len(d), np.nan)
    rat = None
    for w in weeks:
        te = np.where(wk == w)[0]
        t_now = dates[te].min()
        tr = np.where(P & (dates < t_now) & (dates > t_now - window_days))[0]
        if len(tr) < 60:
            out[te] = np.where(neu[te] == 1, 0.0, 2.5)
            continue
        wgt = 0.5 ** ((t_now - dates[tr]) / half_life)
        X = np.zeros((len(tr), nT + 1))
        X[np.arange(len(tr)), hi[tr]] = 1.0
        X[np.arange(len(tr)), ai[tr]] -= 1.0
        X[:, nT] = 1.0 - neu[tr]
        y = np.clip(res[tr], -cap, cap)
        XtW = X.T * wgt
        Apen = XtW @ X
        pen = np.eye(nT + 1) * lam; pen[nT, nT] = 0.0
        b = np.linalg.solve(Apen + pen, XtW @ y)
        out[te] = b[hi[te]] - b[ai[te]] + b[nT] * (1.0 - neu[te])
    return out


t0 = time.time()
ridge = {}
for lam, hl, cap in itertools.product([1, 2, 4, 6, 9, 13], [120, 200, 300, 450, 700], [21, 28, 99]):
    ridge[(lam, hl, cap)] = ridge_pass(lam, hl, cap)
print("ridge grid", len(ridge), "in", round(time.time() - t0, 1), "s")
ridge_wf, ridge_ch = select_walkforward(ridge)
print("Ridge chosen per season (lambda, half-life days, cap)")
for s, v in ridge_ch.items():
    print(" ", s, v)
for lab, tr in (("2002-2014", P & (S >= BURN) & (S < 2015)), ("2002-2026", P & (S >= BURN))):
    rows = sorted((math.sqrt(np.mean((res[tr] - x[tr]) ** 2)), key) for key, x in ridge.items())
    print("Ridge best by RMSE on", lab, rows[:5], " worst", rows[-1])

# ---------------- evaluate on 2015+ ----------------
ev = P & (S >= EVAL0)
d["elo_wf"] = elo_wf; d["pts_wf"] = pts_wf; d["ridge_wf"] = ridge_wf
d["ens_wf"] = (d.elo_wf + d.pts_wf + d.ridge_wf) / 3.0


def sigma_prior(pred_col):
    """Walk-forward sigma: residual SD on seasons BURN..season-1 using a fixed mid config is
    not available for the wf column before 2015, so use the residual SD of the closing line era
    as documented; here simply compute per season from prior evaluated seasons, falling back to 13.5."""
    return None


# walk-forward sigma for every row: only seasons before the one being predicted are used
wf_sig = {"elo_wf": SIG[id(elo_wf)], "pts_wf": SIG[id(pts_wf)], "ridge_wf": SIG[id(ridge_wf)]}
ens_sig = np.full(len(d), np.nan); line_sig = np.full(len(d), np.nan); home_sig = np.full(len(d), np.nan)
for season in sorted(set(S[S >= EVAL0])):
    tr = P & (S >= BURN) & (S < season); te = S == season
    e = (FULL[id(elo_wf)][season] + FULL[id(pts_wf)][season] + FULL[id(ridge_wf)][season]) / 3.0
    ens_sig[te] = math.sqrt(np.mean((res[tr] - e[tr]) ** 2))
    line_sig[te] = math.sqrt(np.mean((res[tr] - d.spread_line.values[tr]) ** 2))
    home_sig[te] = np.std(res[tr])
wf_sig["ens_wf"] = ens_sig; wf_sig["spread_line"] = line_sig
rows = []
for col, lab in (("elo_wf", "Elo with MOV multiplier"), ("pts_wf", "Points rating (margin Elo)"),
                 ("ridge_wf", "Ridge margin rating"), ("ens_wf", "Mean of the three"),
                 ("spread_line", "Closing spread")):
    x = d[col].values[ev]
    m = metrics(x, res[ev], wf_sig[col][ev], lab)
    m["sigma_wf_mean"] = float(np.mean(wf_sig[col][ev])); m["sd_resid_eval"] = float(np.std(res[ev] - x))
    m["brier_insample_sigma"] = metrics(x, res[ev], np.std(res[ev] - x))["brier"]
    rows.append(m)
# constant baseline
m = metrics(np.where(d.neutral.values[ev] == 1, 0.0, 2.0), res[ev], home_sig[ev], "Home by 2 always"); rows.append(m)
# straight-up accuracy standard error and paired comparison with the closing line
nt = ev & (res != 0)
for col in ("elo_wf", "pts_wf", "ridge_wf", "ens_wf"):
    a = (np.sign(d[col].values[nt]) == np.sign(res[nt])).astype(float); b = (np.sign(d.spread_line.values[nt]) == np.sign(res[nt])).astype(float)
    b = np.where(d.spread_line.values[nt] == 0, 0.5, b)
    df_ = a - b
    print(f"paired accuracy difference {col} minus closing line: {df_.mean():+.4f} +-{df_.std(ddof=1)/math.sqrt(len(df_)):.4f} (n={len(df_)})")
    ae = np.abs(res[ev] - d[col].values[ev]) - np.abs(res[ev] - d.spread_line.values[ev])
    print(f"paired MAE difference {col} minus closing line: {ae.mean():+.3f} +-{ae.std(ddof=1)/math.sqrt(len(ae)):.3f}")
print(pd.DataFrame(rows).round(4).to_string())

# moneyline-implied Brier for the market (de-vig, proportional)
def imp(ml):
    ml = np.asarray(ml, float)
    return np.where(ml < 0, -ml / (-ml + 100.0), 100.0 / (ml + 100.0))
mm = ev & d.home_moneyline.notna().values & (res != 0)
ph = imp(d.home_moneyline.values[mm]); pa = imp(d.away_moneyline.values[mm])
pn = ph / (ph + pa)
win = (res[mm] > 0).astype(float)
print("Market moneyline de-vig: n", mm.sum(), "Brier", round(np.mean((pn - win) ** 2), 4),
      "logloss", round(-np.mean(win * np.log(pn) + (1 - win) * np.log(1 - pn)), 4),
      "mean overround", round(np.mean(ph + pa) - 1, 4))

# by-season table
bs = []
for season in sorted(set(S[ev])):
    k = ev & (S == season)
    row = {"season": season, "n": int(k.sum())}
    for col in ("elo_wf", "pts_wf", "ridge_wf", "ens_wf", "spread_line"):
        row[col + "_mae"] = np.mean(np.abs(res[k] - d[col].values[k]))
    bs.append(row)
print(pd.DataFrame(bs).round(2).to_string())

d.to_csv(os.path.join(WORK, "pred.csv"), index=False)
print("saved")
