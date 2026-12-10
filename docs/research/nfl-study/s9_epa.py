"""Does play-efficiency data (nflverse weekly team stats: passing_epa + rushing_epa) improve the
walk-forward margin model? Target blend: update ratings on (1-beta)*margin + beta*EPA margin."""
import sys, math, itertools, glob
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = pd.read_csv(os.path.join(WORK, "pred4.csv"), parse_dates=["date"])
tw = pd.concat([pd.read_csv(f, usecols=["season", "week", "team", "game_id", "opponent_team", "passing_epa", "rushing_epa", "passing_interceptions",
                                         "sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost", "special_teams_tds", "def_tds",
                                         "passing_yards", "rushing_yards", "sack_yards_lost", "attempts", "carries", "sacks_suffered"], low_memory=False)
                for f in sorted(glob.glob(os.path.join(os.environ.get("NFL_TEAMSTATS", os.path.join(WORK, "teamstats")), "tw_*.csv")))])
print("team-week rows", len(tw), "seasons", tw.season.min(), tw.season.max(), "epa missing", tw.passing_epa.isna().sum(), tw.rushing_epa.isna().sum())
tw["off_epa"] = tw.passing_epa.fillna(0) + tw.rushing_epa.fillna(0)
tw["plays"] = tw.attempts + tw.carries + tw.sacks_suffered
tw["net_yards"] = tw.passing_yards + tw.rushing_yards - tw.sack_yards_lost   # passing_yards is gross; subtract sack yards
key = tw.set_index(["game_id", "team"])
print("game_id overlap:", d.game_id.isin(tw.game_id).sum(), "of played", d.played.sum())
h = key.reindex(pd.MultiIndex.from_arrays([d.game_id, d.home_team])); a = key.reindex(pd.MultiIndex.from_arrays([d.game_id, d.away_team]))
d["epa_m"] = h.off_epa.values - a.off_epa.values
d["ypp_m"] = (h.net_yards.values / h.plays.values) - (a.net_yards.values / a.plays.values)
ok = d.played & d.epa_m.notna()
print("games with EPA margin:", ok.sum(), "| corr(EPA margin, result) %.3f | sd EPA margin %.2f sd result %.2f | slope result~epa %.3f" % (
    np.corrcoef(d.epa_m[ok], d.result[ok])[0, 1], d.epa_m[ok].std(), d.result[ok].std(), np.polyfit(d.epa_m[ok], d.result[ok], 1)[0]))
print("missing EPA by season:", d[d.played & d.epa_m.isna()].groupby("season").size().to_dict())

P = d.played.values; S = d.season.values; H = d.home.values; A = d.away.values; N = d.neutral.values; res = d.result.values
HQ = d.home_qb_id.values; AQ = d.away_qb_id.values
EM = d.epa_m.values


def qb_pass(k, R, cap, kh, kq, Rq, q0, beta, hfa0=2.5):
    r = {}; qv = {}; out = np.zeros(len(d)); last = None; hfa = hfa0
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in r: r[t] *= (1.0 - R)
                for t in qv: qv[t] *= (1.0 - Rq)
            last = S[i]
        h_, a_ = H[i], A[i]; rh = r.get(h_, 0.0); ra = r.get(a_, 0.0)
        hq, aq = HQ[i], AQ[i]
        known = isinstance(hq, str) and isinstance(aq, str)
        qh = qv.get(hq, q0) if known else 0.0; qa = qv.get(aq, q0) if known else 0.0
        pred = rh + qh - ra - qa + (0.0 if N[i] else hfa); out[i] = pred
        if not P[i]: continue
        m = max(-cap, min(cap, res[i]))
        e = EM[i]
        tgt = m if (beta == 0.0 or e != e) else (1.0 - beta) * m + beta * max(-cap, min(cap, e))
        err = tgt - pred
        r[h_] = rh + k * err; r[a_] = ra - k * err
        if known:
            qv[hq] = qh + kq * err; qv[aq] = qa - kq * err
        if not N[i]: hfa += kh * (m - pred)
    return out


grid = {}
for k, R, kq, q0, beta in itertools.product([0.05, 0.06, 0.07, 0.08], [0.4, 0.5], [0.02, 0.03, 0.04], [-1.0, -2.0], [0.0, 0.25, 0.5, 0.75, 1.0]):
    grid[(k, R, kq, q0, beta)] = qb_pass(k, R, 28, 0.001, kq, 0.1, q0, beta)
for lab, tr in (("2002-2014", P & (S >= 2002) & (S < 2015)), ("2002-2026", P & (S >= 2002))):
    rows = sorted((math.sqrt(np.mean((res[tr] - x[tr]) ** 2)), key_) for key_, x in grid.items())
    print(lab, "best:", [(round(a_, 4), b_) for a_, b_ in rows[:4]])
    for beta in (0.0, 0.25, 0.5, 0.75, 1.0):
        best = min((v, k_) for v, k_ in rows if k_[4] == beta); print("    best at beta", beta, round(best[0], 4), best[1])
wf = np.full(len(d), np.nan); wf0 = np.full(len(d), np.nan); ch = {}
for season in range(2015, 2027):
    trn = P & (S >= 2002) & (S < season)
    key_ = min(grid, key=lambda kk: np.mean((res[trn] - grid[kk][trn]) ** 2)); wf[S == season] = grid[key_][S == season]; ch[season] = key_
    key0 = min((kk for kk in grid if kk[4] == 0.0), key=lambda kk: np.mean((res[trn] - grid[kk][trn]) ** 2)); wf0[S == season] = grid[key0][S == season]
print("chosen:", ch)
ev = P & (S >= 2015)
rows = []
for x, lab in ((wf0[ev], "QB-aware points rating (scores only)"), (wf[ev], "QB-aware rating updated on scores+EPA blend"), (d.spread_line.values[ev], "Closing spread")):
    rows.append(metrics(x, res[ev], np.std(res[ev] - x), lab))
print(pd.DataFrame(rows).round(4).to_string())
X = np.column_stack([wf[ev], d.spread_line.values[ev]]); y = res[ev]
b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b
XtXi = np.linalg.inv(X.T @ X); meat = (X * r_[:, None]).T @ (X * r_[:, None]); se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
print("margin ~ a*EPA model + b*spread: a=%.3f +-%.3f, b=%.3f +-%.3f" % (b[0], se[0], b[1], se[1]))
diff = wf[ev] - d.spread_line.values[ev]
for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (2, 99), (4, 99)):
    k_ = (np.abs(diff) >= lo) & (np.abs(diff) < hi)
    print(f"   EPA model vs line |diff| in [{lo},{hi}):", fmt_ats(*ats(diff[k_] > 0, res[ev][k_], d.spread_line.values[ev][k_])))
print("mean |EPA model - line| %.2f" % np.mean(np.abs(diff)))
d["epa_wf"] = wf
d[["game_id", "epa_m"]].to_csv(os.path.join(WORK, "epa_margin.csv"), index=False)
