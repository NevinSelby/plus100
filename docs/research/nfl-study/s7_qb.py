"""Section 6: quarterback changes. Team-perspective residuals when someone other than the
primary starter plays, against the model and against the closing line. Then a QB-aware rating."""
import sys, math, itertools
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

p = pd.read_csv(os.path.join(WORK, "resid.csv"), parse_dates=["date"])
p = p.sort_values(["date", "gametime", "game_id"]).reset_index(drop=True)
print("QB id missing among played 2002+:", p.home_qb_id.isna().sum(), p.away_qb_id.isna().sum())

# team-perspective long table
hl = pd.DataFrame({"game_id": p.game_id, "season": p.season, "week": p.week, "date": p.date, "game_type": p.game_type, "team": p.home, "opp": p.away,
                   "qb": p.home_qb_id, "qb_name": p.home_qb_name, "r_mkt": p.r_mkt, "r_mod": p.r_mod, "is_home": 1, "line": p.spread_line, "idx": p.index})
al = pd.DataFrame({"game_id": p.game_id, "season": p.season, "week": p.week, "date": p.date, "game_type": p.game_type, "team": p.away, "opp": p.home,
                   "qb": p.away_qb_id, "qb_name": p.away_qb_name, "r_mkt": -p.r_mkt, "r_mod": -p.r_mod, "is_home": 0, "line": -p.spread_line, "idx": p.index})
L = pd.concat([hl, al]).sort_values(["team", "date"]).reset_index(drop=True)
# ex-post primary: most starts in the team-season (regular season + playoffs)
cnt = L.groupby(["team", "season", "qb"]).size().rename("starts").reset_index()
prim = cnt.sort_values("starts", ascending=False).drop_duplicates(["team", "season"]).rename(columns={"qb": "primary", "starts": "primary_starts"})
L = L.merge(prim[["team", "season", "primary", "primary_starts"]], on=["team", "season"], how="left")
L["backup_expost"] = (L.qb != L.primary).astype(int)
# walk-forward 'usual starter': most starts over the team's previous 10 games this season or last (ties -> most recent)
usual = []; streak = []; prev_qb = []
for team, g in L.groupby("team", sort=False):
    hist = []
    for qb, season in zip(g.qb.values, g.season.values):
        recent = [q for q, s in hist[-10:] if s >= season - 1]
        if recent:
            c = pd.Series(recent).value_counts()
            top = c[c == c.max()].index.tolist()
            u = next(q for q in reversed(recent) if q in top)
        else:
            u = None
        usual.append(u); prev_qb.append(hist[-1][0] if hist else None)
        k = 0
        for q, s in reversed(hist):
            if q == qb: k += 1
            else: break
        streak.append(k)
        hist.append((qb, season))
L["usual"] = usual; L["prev_qb"] = prev_qb; L["consec_before"] = streak
L["backup_wf"] = ((L.qb != L.usual) & L.usual.notna()).astype(int)
L["switch"] = ((L.qb != L.prev_qb) & L.prev_qb.notna()).astype(int)
# opponent flags
key = L.set_index(["game_id", "team"])
L["opp_backup_expost"] = key.backup_expost.reindex(pd.MultiIndex.from_arrays([L.game_id, L.opp])).values
L["opp_backup_wf"] = key.backup_wf.reindex(pd.MultiIndex.from_arrays([L.game_id, L.opp])).values


def ms(x):
    x = np.asarray(x, float); n = len(x)
    if n < 2: return f"n={n}"
    m = x.mean(); se = x.std(ddof=1) / math.sqrt(n)
    return f"{m:+.2f} +-{se:.2f} (n={n}, t={m/se:+.1f})"


for era, q in (("2002-2026", L), ("2015-2026", L[L.season >= 2015]), ("2002-2014", L[L.season < 2015])):
    print(f"\n===== {era}: team margin residual when the QB is not the primary starter =====")
    print("share of team-games started by a non-primary QB (ex post): %.1f%% ; by walk-forward definition: %.1f%%" % (100 * q.backup_expost.mean(), 100 * q.backup_wf.mean()))
    for lab, g in (("ex-post backup starts, opp has primary", q[(q.backup_expost == 1) & (q.opp_backup_expost == 0)]),
                   ("ex-post primary starts, opp has primary", q[(q.backup_expost == 0) & (q.opp_backup_expost == 0)]),
                   ("ex-post backup, all", q[q.backup_expost == 1]),
                   ("walk-forward: starter is not the usual starter, opp usual", q[(q.backup_wf == 1) & (q.opp_backup_wf == 0)]),
                   ("   ... first game of that change (switch)", q[(q.backup_wf == 1) & (q.opp_backup_wf == 0) & (q.switch == 1)]),
                   ("   ... 2nd-3rd consecutive start", q[(q.backup_wf == 1) & (q.opp_backup_wf == 0) & (q.consec_before.between(1, 2))]),
                   ("   ... 4th+ consecutive start", q[(q.backup_wf == 1) & (q.opp_backup_wf == 0) & (q.consec_before >= 3)]),
                   ("usual starter returns after missing >=1 game", q[(q.backup_wf == 0) & (q.switch == 1) & (q.opp_backup_wf == 0)]),
                   ("week 1 new starter (differs from last season's usual)", q[(q.week == 1) & (q.backup_wf == 1)])):
        print(f"  {lab:60s} vs model {ms(g.r_mod):34s} | vs line {ms(g.r_mkt)}")
    # ATS of fading / backing backup QBs at the closing line
    g = q[(q.backup_wf == 1) & (q.opp_backup_wf == 0)]
    w = (g.r_mkt > 0).sum(); l = (g.r_mkt < 0).sum()
    print(f"  ATS record of teams starting a non-usual QB: {w}-{l} ({100*w/(w+l):.1f}%)")

# --- value by quality of the absent QB: primary's team rating context is not available; use primary's starts share
print("\n== game-level regression of model home residual on (home backup - away backup), walk-forward flags ==")
G = p.copy()
hb = L[L.is_home == 1].set_index("idx").backup_wf.reindex(G.index).values; ab = L[L.is_home == 0].set_index("idx").backup_wf.reindex(G.index).values
hsw = L[L.is_home == 1].set_index("idx"); asw = L[L.is_home == 0].set_index("idx")
G["dq"] = hb - ab
G["dq_first"] = (hb * hsw.switch.reindex(G.index).values) - (ab * asw.switch.reindex(G.index).values)
for era, q in (("2002-2026", G), ("2015-2026", G[G.season >= 2015]), ("2002-2014", G[G.season < 2015])):
    for nm, y in (("model", q.r_mod.values), ("line", q.r_mkt.values)):
        X = np.column_stack([np.ones(len(q)), q.dq.values]); b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b
        se = math.sqrt(np.linalg.inv(X.T @ X)[1, 1] * r_.var(ddof=2))
        print(f"  {era} vs {nm}: effect per non-usual QB {b[1]:+.2f} +-{se:.2f}  (games with dq!=0: {(q.dq!=0).sum()})")

# --- how much does the market move for a QB change? line minus model when a backup starts
g = L[(L.backup_wf == 1) & (L.opp_backup_wf == 0) & (L.season >= 2015)]
print("\n2015+: mean (closing line - model margin) from the backup team's side: %s" % ms((g.r_mod - g.r_mkt).values * 1.0))
print("  i.e. the market rates the team that many points below what the results-only model does")
g1 = g[g.switch == 1]; print("  first game of the change: %s" % ms((g1.r_mod - g1.r_mkt).values))

# ----------- QB-aware points rating -----------
d = pd.read_csv(os.path.join(WORK, "pred2.csv"), parse_dates=["date"])
P = d.played.values; S = d.season.values; H = d.home.values; A = d.away.values; N = d.neutral.values; res = d.result.values
HQ = d.home_qb_id.values; AQ = d.away_qb_id.values


def qb_pass(k, R, cap, kh, kq, Rq, q0, hfa0=2.5):
    """team rating r plus quarterback rating q, both in points. Prediction uses the QB actually
    starting (known before kickoff). New QBs enter at q0 (fitted, usually negative)."""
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
    return out, r, qv


grid = {}
for k, R, kq, Rq, q0 in itertools.product([0.04, 0.05, 0.06, 0.08], [0.4, 0.5, 0.6], [0.0, 0.02, 0.03, 0.04, 0.06], [0.0, 0.1, 0.25], [0.0, -1.0, -2.0, -3.0]):
    if kq == 0.0 and (Rq != 0.0 or q0 != 0.0): continue
    grid[(k, R, kq, Rq, q0)] = qb_pass(k, R, 28, 0.001, kq, Rq, q0)[0]
print("\nQB-aware grid size", len(grid))
for lab, tr in (("2002-2014", P & (S >= 2002) & (S < 2015)), ("2002-2026", P & (S >= 2002))):
    rows = sorted((math.sqrt(np.mean((res[tr] - x[tr]) ** 2)), key) for key, x in grid.items())
    base = min((v, k_) for v, k_ in rows if k_[2] == 0.0)
    print(lab, "best:", [(round(a, 4), b) for a, b in rows[:5]], "| best without QB term:", (round(base[0], 4), base[1]))
wf = np.full(len(d), np.nan); chosen = {}
for season in range(2015, 2027):
    trn = P & (S >= 2002) & (S < season)
    key = min(grid, key=lambda kk: np.mean((res[trn] - grid[kk][trn]) ** 2))
    wf[S == season] = grid[key][S == season]; chosen[season] = key
print("chosen per season:", chosen)
d["qb_wf"] = wf
ev = P & (S >= 2015)
rows = []
for col, lab in (("pth_wf", "Points rating, online HFA"), ("qb_wf", "Points rating + QB rating"), ("ens_wf", "Mean of Elo/points/ridge"), ("spread_line", "Closing spread")):
    x = d[col].values[ev]; rows.append(metrics(x, res[ev], np.std(res[ev] - x), lab))
print(pd.DataFrame(rows).round(4).to_string())
# weight beside the line
X = np.column_stack([d.qb_wf.values[ev], d.spread_line.values[ev]]); y = res[ev]
b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b
XtXi = np.linalg.inv(X.T @ X); meat = (X * r_[:, None]).T @ (X * r_[:, None]); se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
print("margin ~ a*qb_model + b*spread (no intercept): a=%.3f +-%.3f, b=%.3f +-%.3f" % (b[0], se[0], b[1], se[1]))
diff = d.qb_wf.values[ev] - d.spread_line.values[ev]
for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (2, 99), (4, 99)):
    k = (np.abs(diff) >= lo) & (np.abs(diff) < hi)
    print(f"   QB model vs line |diff| in [{lo},{hi}):", fmt_ats(*ats(diff[k] > 0, res[ev][k], d.spread_line.values[ev][k])))
print("mean |qb model - line| %.2f vs |points model - line| %.2f" % (np.mean(np.abs(diff)), np.mean(np.abs(d.pth_wf.values[ev] - d.spread_line.values[ev]))))
# by week bucket
dd = d[ev]
for lab, q in (("weeks 1-4", dd[dd.week <= 4]), ("weeks 5-14", dd[dd.week.between(5, 14)]), ("weeks 15-18 REG", dd[(dd.week >= 15) & (dd.game_type == "REG")])):
    print(f"  {lab}: n={len(q)} MAE points {np.mean(np.abs(q.result-q.pth_wf)):.2f}  QB-aware {np.mean(np.abs(q.result-q.qb_wf)):.2f}  line {np.mean(np.abs(q.result-q.spread_line)):.2f}")
d.to_csv(os.path.join(WORK, "pred3.csv"), index=False)
# final QB values (config chosen on all data) for a sanity look
key = min(grid, key=lambda kk: np.mean((res[P & (S >= 2002)] - grid[kk][P & (S >= 2002)]) ** 2))
_, r, qv = qb_pass(key[0], key[1], 28, 0.001, key[2], key[3], key[4])
names = pd.concat([d[["home_qb_id", "home_qb_name"]].rename(columns={"home_qb_id": "id", "home_qb_name": "name"}), d[["away_qb_id", "away_qb_name"]].rename(columns={"away_qb_id": "id", "away_qb_name": "name"})]).drop_duplicates("id").set_index("id").name
cur = set(d[(d.season == 2026) & d.played].home_qb_id) | set(d[(d.season == 2026) & d.played].away_qb_id)
top = sorted(((v, names.get(k_, k_)) for k_, v in qv.items() if k_ in cur), reverse=True)
print("config", key, "top current QB values:", [(n, round(v, 2)) for v, n in top[:8]], "bottom:", [(n, round(v, 2)) for v, n in top[-5:]])
print("top team ratings:", sorted(((round(v, 2), t) for t, v in r.items()), reverse=True)[:6])
