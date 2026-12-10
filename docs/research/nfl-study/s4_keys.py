"""Section 3 (margin distribution / key numbers / cover probability) and Section 4 (teasers)."""
import sys, math
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = load()
p = d[d.played].copy()
p["am"] = p.result.abs()
eras = {"1999-2014": p[p.season < 2015], "2015-2026": p[p.season >= 2015], "1999-2026": p}
print("== P(final margin = k), absolute margin ==")
tab = pd.DataFrame({k: v.am.value_counts(normalize=True) for k, v in eras.items()}).fillna(0).sort_index()
tab["n_2015+"] = eras["2015-2026"].am.value_counts()
print((tab * [100, 100, 100, 1]).round(2).head(36).to_string())
print("top 12 margins 2015-2026:", [(int(k), round(v * 100, 2)) for k, v in eras["2015-2026"].am.value_counts(normalize=True).head(12).items()])
print("top 12 margins 1999-2014:", [(int(k), round(v * 100, 2)) for k, v in eras["1999-2014"].am.value_counts(normalize=True).head(12).items()])
# chi-square for era change on grouped margins
a = eras["1999-2014"].am.clip(upper=25).value_counts().sort_index(); b = eras["2015-2026"].am.clip(upper=25).value_counts().sort_index()
obs = np.vstack([a.values, b.reindex(a.index).fillna(0).values]); exp = obs.sum(0) * obs.sum(1)[:, None] / obs.sum()
chi = ((obs - exp) ** 2 / exp).sum(); print("era difference chi2 %.1f on %d df" % (chi, obs.shape[1] - 1))
for k in (1, 2, 3, 6, 7, 8):
    x1 = (eras["1999-2014"].am == k).mean(); x2 = (eras["2015-2026"].am == k).mean()
    n1 = len(eras["1999-2014"]); n2 = len(eras["2015-2026"]); pp = (x1 * n1 + x2 * n2) / (n1 + n2)
    z = (x2 - x1) / math.sqrt(pp * (1 - pp) * (1 / n1 + 1 / n2)); print("  margin %d: %.2f%% -> %.2f%%  z %.2f" % (k, x1 * 100, x2 * 100, z))

# favourite margin
p["fav_m"] = np.where(p.spread_line >= 0, p.result, -p.result)
p["abs_s"] = p.spread_line.abs()
print("\n== push rate on whole-number closing spreads ==")
for lab, q in eras.items():
    q = p.loc[q.index]
    rows = []
    for s in (1, 2, 3, 4, 6, 7, 10, 14):
        g = q[q.abs_s == s]
        rows.append((s, len(g), round((g.fav_m == s).mean() * 100, 2)))
    wh = q[(q.abs_s % 1 == 0) & (q.abs_s > 0)]
    print(lab, "spread: (n, push%)", rows, "| all whole-number spreads n", len(wh), "push %.2f%%" % ((wh.fav_m == wh.abs_s).mean() * 100),
          "| share of games on a whole number %.1f%%" % (100 * len(wh) / len(q)))
print("whole totals push rate:")
for lab, q in eras.items():
    wh = q[q.total_line % 1 == 0]
    print(" ", lab, "n", len(wh), "push %.2f%%" % ((wh.total == wh.total_line).mean() * 100), "share whole %.1f%%" % (100 * len(wh) / len(q)))
print("most common totals 2015+:", [(int(k), round(v * 100, 2)) for k, v in eras["2015-2026"].total.value_counts(normalize=True).head(10).items()])

print("\n== favourite margin landing on key numbers by closing spread bucket (all seasons / 2015+) ==")
for lo, hi in ((1, 2), (2.5, 2.5), (3, 3), (3.5, 3.5), (4, 5.5), (6, 6.5), (7, 7), (7.5, 8.5), (9, 10.5)):
    for lab in ("1999-2026", "2015-2026"):
        q = p.loc[eras[lab].index]; g = q[(q.abs_s >= lo) & (q.abs_s <= hi)]
        print(f"  spread {lo}-{hi} {lab} n={len(g)}: fav by exactly 3 {100*(g.fav_m==3).mean():.1f}%  by 7 {100*(g.fav_m==7).mean():.1f}%  by 6 {100*(g.fav_m==6).mean():.1f}%  by 10 {100*(g.fav_m==10).mean():.1f}%  dog by 3 {100*(g.fav_m==-3).mean():.1f}%  fav wins {100*(g.fav_m>0).mean():.1f}%")

# ---------- key-number-aware discrete distribution ----------
MAXM = 60
ms = np.arange(-MAXM, MAXM + 1)


def smooth_pmf(mu, sigma):
    """discretised normal on integers, rows = games."""
    mu = np.asarray(mu, float)[:, None]
    hi = ncdf_v((ms[None, :] + 0.5 - mu) / sigma); lo = ncdf_v((ms[None, :] - 0.5 - mu) / sigma)
    return hi - lo


def fit_weights(q, sigma, pool_from=22):
    pm = smooth_pmf(q.spread_line.values, sigma)
    expc = np.zeros(MAXM + 1); obs = np.zeros(MAXM + 1)
    for k in range(MAXM + 1):
        expc[k] = pm[:, ms == k].sum() + (pm[:, ms == -k].sum() if k else 0.0)
        obs[k] = (q.result.abs() == k).sum()
    w = np.ones(MAXM + 1)
    w[:pool_from] = obs[:pool_from] / expc[:pool_from]
    w[pool_from:] = obs[pool_from:].sum() / expc[pool_from:].sum()
    return w, obs, expc


def keyed_pmf(mu, sigma, w):
    pm = smooth_pmf(mu, sigma) * w[np.abs(ms)][None, :]
    return pm / pm.sum(1, keepdims=True)


ev = p[p.season >= 2015]
sig_all = (p.result - p.spread_line).std(); sig_ev = (ev.result - ev.spread_line).std()
w_all, obs, expc = fit_weights(p, sig_all)
w_ev, obs2, expc2 = fit_weights(ev, sig_ev)
print("\n== key-number multipliers (observed / expected under a discretised normal centred on the closing spread) ==")
print(pd.DataFrame({"w_1999_2026": w_all[:25], "w_2015_2026": w_ev[:25], "obs_2015+": obs2[:25], "exp_2015+": expc2[:25]}).round(3).to_string())

# out-of-sample test: weights fitted on seasons < S, scored on season S (2015..2026)
ll_n = ll_k = ll_k15 = 0.0; n = 0
push_rows = []
for season in range(2015, 2027):
    tr = p[p.season < season]; te = p[p.season == season]
    sg = (tr.result - tr.spread_line).std()
    w, _, _ = fit_weights(tr, sg)
    pn = smooth_pmf(te.spread_line.values, sg); pk = keyed_pmf(te.spread_line.values, sg, w)
    idx = (te.result.values.astype(int) + MAXM)
    ll_n += np.log(pn[np.arange(len(te)), idx]).sum(); ll_k += np.log(pk[np.arange(len(te)), idx]).sum(); n += len(te)
    # predicted push prob at the actual closing spread when whole
    whole = (te.spread_line.values % 1 == 0)
    sidx = (te.spread_line.values[whole]).astype(int) + MAXM
    rows = np.arange(len(te))[whole]
    push_rows.append(pd.DataFrame({"abs_s": te.abs_s.values[whole], "push": (te.result.values[whole] == te.spread_line.values[whole]).astype(float),
                                   "p_norm": pn[rows, sidx], "p_key": pk[rows, sidx]}))
    # cover probability (home covers) for Brier vs outcome on non-push games
print("out-of-sample exact-margin log-likelihood per game 2015-2026 (n=%d): normal %.4f  key-number %.4f  (diff %.4f, total %.1f)" % (n, ll_n / n, ll_k / n, (ll_k - ll_n) / n, ll_k - ll_n))
pr = pd.concat(push_rows)
print("push calibration on whole-number closing spreads, out of sample:")
for s in (3, 7, 6, 10, 1, 2, 4, 14):
    g = pr[pr.abs_s == s]
    print(f"   spread {s}: n={len(g)} actual push {100*g.push.mean():.2f}%  normal {100*g.p_norm.mean():.2f}%  key-number {100*g.p_key.mean():.2f}%")
g = pr[pr.abs_s > 0]; print(f"   all whole: n={len(g)} actual {100*g.push.mean():.2f}%  normal {100*g.p_norm.mean():.2f}%  key-number {100*g.p_key.mean():.2f}%")

# value of a half point: P(cover) change crossing each number, for a favourite with mean = line
print("\n== value of each half point: probability that the favourite's margin lands exactly on k when the closing spread is within 1 point of k ==")
for k in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 13, 14):
    for lab in ("1999-2026", "2015-2026"):
        q = p.loc[eras[lab].index]; g = q[(q.abs_s >= k - 1) & (q.abs_s <= k + 1)]
        e_n = (ncdf((k + .5 - k) / sig_ev) - ncdf((k - .5 - k) / sig_ev))
        print(f"   k={k} {lab}: n={len(g)} P(fav by exactly {k}) {100*(g.fav_m==k).mean():.2f}%  (normal says {100*e_n:.2f}%)", end="")
    print()

# balance check: with mu = closing spread, does the keyed pmf give 50/50 cover?
pk = keyed_pmf(ev.spread_line.values, sig_ev, w_ev); pn = smooth_pmf(ev.spread_line.values, sig_ev)
s = ev.spread_line.values[:, None]
print("\nmean model P(home covers | no push) at the closing spread: keyed %.4f, normal %.4f; actual %.4f" % (
    np.mean((pk * (ms[None, :] > s)).sum(1) / (pk * (ms[None, :] != s)).sum(1)), np.mean((pn * (ms[None, :] > s)).sum(1) / (pn * (ms[None, :] != s)).sum(1)),
    (ev.result > ev.spread_line).sum() / (ev.result != ev.spread_line).sum()))
ev = ev.copy(); ev["pk_cover"] = (pk * (ms[None, :] > s)).sum(1) / (pk * (ms[None, :] != s)).sum(1)
print(ev.groupby(pd.cut(ev.spread_line, [-30, -7.5, -3.5, -2.75, 0, 2.75, 3.25, 6.75, 7.25, 30])).agg(n=("pk_cover", "size"), keyed=("pk_cover", "mean"), actual=("result", lambda r: np.nan)).round(3))
np.save(os.path.join(WORK, "w_ev.npy"), w_ev)

# ---------- moneyline vs spread: empirical favourite win rate by spread ----------
print("\n== favourite straight-up win rate by closing spread (2015-2026), vs Phi(s/sigma) and keyed pmf ==")
for lo, hi in ((1, 1.5), (2, 2.5), (3, 3), (3.5, 3.5), (4, 5.5), (6, 6.5), (7, 7), (7.5, 9.5), (10, 13.5), (14, 30)):
    g = ev[(ev.abs_s >= lo) & (ev.abs_s <= hi)]
    gg = g[g.fav_m != 0]
    mu = g.abs_s.values
    pkk = keyed_pmf(mu, sig_ev, w_ev); pkw = ((pkk * (ms[None, :] > 0)).sum(1) / (pkk * (ms[None, :] != 0)).sum(1)).mean()
    print(f"   spread {lo}-{hi}: n={len(gg)} fav wins {100*(gg.fav_m>0).mean():.1f}%  normal {100*np.mean(ncdf_v(mu/sig_ev)):.1f}%  keyed {100*pkw:.1f}%")

# ---------------- teasers ----------------
print("\n\n== 6-point teaser legs ==")
BE = {"-110": math.sqrt(110 / 210), "-120": math.sqrt(120 / 220), "-130": math.sqrt(130 / 230), "-135": math.sqrt(135 / 235), "-140": math.sqrt(140 / 240)}
print("two-leg break-even per leg:", {k: round(v, 4) for k, v in BE.items()})
print("median closing total: 1999-2014 %.1f, 2015-2026 %.1f" % (eras["1999-2014"].total_line.median(), eras["2015-2026"].total_line.median()))


def legs(q):
    q = q[q.abs_s > 0]
    fav = pd.DataFrame({"season": q.season, "side": "fav", "line": -q.abs_s, "m": q.fav_m, "total_line": q.total_line,
                        "home": np.where(q.neutral == 1, "N", np.where(q.spread_line > 0, "H", "A")), "game_id": q.game_id})
    dog = pd.DataFrame({"season": q.season, "side": "dog", "line": q.abs_s, "m": -q.fav_m, "total_line": q.total_line,
                        "home": np.where(q.neutral == 1, "N", np.where(q.spread_line > 0, "A", "H")), "game_id": q.game_id})
    L = pd.concat([fav, dog])
    L["cover"] = L.m + L.line          # >0 covers the original line
    L["t6"] = L.m + L.line + 6         # >0 wins the 6-point teaser leg
    return L


def rec(g, col="t6"):
    w = (g[col] > 0).sum(); l = (g[col] < 0).sum(); pu = (g[col] == 0).sum()
    n = w + l
    if n == 0: return "n=0"
    pct = w / n; se = math.sqrt(pct * (1 - pct) / n)
    return f"{w}-{l}-{pu}  {100*pct:.1f}% +-{100*se:.1f} (n={n})"


L = legs(p)
buckets = [("fav -1 to -2.5 (teased through zero)", "fav", 1, 2.5), ("fav -3 to -3.5", "fav", 3, 3.5), ("fav -4 to -5.5", "fav", 4, 5.5), ("fav -6 to -7", "fav", 6, 7),
           ("fav -7.5 to -8.5 (Wong)", "fav", 7.5, 8.5), ("fav -9 to -9.5", "fav", 9, 9.5), ("fav -10 or more", "fav", 10, 99),
           ("dog +1 to +1 (pick-ish)", "dog", 1, 1), ("dog +1.5 to +2.5 (Wong)", "dog", 1.5, 2.5), ("dog +3", "dog", 3, 3), ("dog +3.5 to +5.5", "dog", 3.5, 5.5),
           ("dog +6 to +8.5", "dog", 6, 8.5), ("dog +9 or more", "dog", 9, 99)]
for lab, lo_s, hi_s in (("2015-2026", 2015, 2026), ("1999-2014", 1999, 2014), ("1999-2026", 1999, 2026)):
    Ls = L[(L.season >= lo_s) & (L.season <= hi_s)]
    print("\n---", lab, "--- all legs:", rec(Ls))
    for name, side, lo, hi in buckets:
        g = Ls[(Ls.side == side) & (Ls.line.abs() >= lo) & (Ls.line.abs() <= hi)]
        print(f"  {name:38s} all: {rec(g):34s} | total<=44: {rec(g[g.total_line <= 44]):32s} | total<49: {rec(g[g.total_line < 49]):32s} | total>=49: {rec(g[g.total_line >= 49])}")
    wong = Ls[((Ls.side == "fav") & (Ls.line <= -7.5) & (Ls.line >= -8.5)) | ((Ls.side == "dog") & (Ls.line >= 1.5) & (Ls.line <= 2.5))]
    other = Ls.drop(wong.index.unique()) if False else Ls[~(((Ls.side == "fav") & (Ls.line <= -7.5) & (Ls.line >= -8.5)) | ((Ls.side == "dog") & (Ls.line >= 1.5) & (Ls.line <= 2.5)))]
    print("  WONG legs combined:", rec(wong), "| total<=44:", rec(wong[wong.total_line <= 44]), "| total<49:", rec(wong[wong.total_line < 49]), "| total>=49:", rec(wong[wong.total_line >= 49]))
    print("  WONG by venue:", {h: rec(wong[wong.home == h]) for h in ("H", "A")})
    print("  WONG fav home/away:", {h: rec(wong[(wong.home == h) & (wong.side == 'fav')]) for h in ("H", "A")}, " dog home/away:", {h: rec(wong[(wong.home == h) & (wong.side == 'dog')]) for h in ("H", "A")})
    print("  all other legs:", rec(other), "| total<=44:", rec(other[other.total_line <= 44]))
    w = wong[wong.t6 != 0]
    pw = (w.t6 > 0).mean()
    for price, be in BE.items():
        pay = 100 / abs(int(price))
        print(f"    two Wong legs at {price}: leg win {pw:.4f} vs break-even {be:.4f} -> EV per unit {pw*pw*(1+pay)-1:+.4f}")
print("\nWong legs by season (2015+):")
wong = L[((L.side == "fav") & (L.line <= -7.5) & (L.line >= -8.5)) | ((L.side == "dog") & (L.line >= 1.5) & (L.line <= 2.5))]
for s_, g in wong[wong.season >= 2015].groupby("season"):
    print("  ", s_, rec(g))
# same-game pairs excluded? independence check: two Wong legs in the same week
# 7-point and 6.5 variants
for pts_, prices in ((6.5, ("-130", "-140")), (7, ("-140", "-150"))):
    w = wong[wong.season >= 2015]; t = w.m + w.line + pts_
    print(f"Wong legs teased {pts_}: win {(t>0).sum()}-{(t<0).sum()}-{(t==0).sum()} = {(t>0).sum()/((t!=0).sum()):.4f}")
