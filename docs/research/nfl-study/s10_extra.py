"""Extra measurements: home field by season, moneyline favourite/underdog returns, what the
juice says, team-total spread, which history window to fit sigma and key-number weights on,
and how to price alternate totals."""
import sys, math
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = load()
p = d[d.played].copy()
nn = p[p.neutral == 0]


def ms(x):
    x = np.asarray(x, float); n = len(x)
    m = x.mean(); se = x.std(ddof=1) / math.sqrt(n)
    return m, se, n


# ---------------------------------------------------------------- A. home field by season
print("== A. home field advantage by season (non-neutral games, regular season + playoffs) ==")
teams = sorted(set(p.home) | set(p.away)); tix = {t: i for i, t in enumerate(teams)}
rows = []
for s, g in nn.groupby("season"):
    m, se, n = ms(g.result)
    # team-strength adjusted: least squares margin = r_home - r_away + hfa within the season (all games incl. neutral)
    ga = p[p.season == s]
    X = np.zeros((len(ga), len(teams) + 1))
    X[np.arange(len(ga)), ga.home.map(tix).values] = 1.0
    X[np.arange(len(ga)), ga.away.map(tix).values] -= 1.0
    X[:, -1] = 1.0 - ga.neutral.values
    used = np.abs(X[:, :-1]).sum(0) > 0
    Xs = np.column_stack([X[:, :-1][:, used], X[:, -1]])
    lam = np.eye(Xs.shape[1]) * 1e-6
    b = np.linalg.solve(Xs.T @ Xs + lam, Xs.T @ ga.result.values)
    r_ = ga.result.values - Xs @ b
    dof = len(ga) - (used.sum() - 1) - 1
    cov = np.linalg.pinv(Xs.T @ Xs) * (r_ @ r_ / dof)
    rows.append(dict(season=s, n=n, home_win=(g.result > 0).mean(), raw_hfa=m, raw_se=se, adj_hfa=b[-1], adj_se=math.sqrt(cov[-1, -1]),
                     market_hfa=g.spread_line.mean(), resid_vs_line=(g.result - g.spread_line).mean()))
H = pd.DataFrame(rows)
print(H.round(3).to_string(index=False))
for lab, lo, hi in (("1999-2005", 1999, 2005), ("2006-2012", 2006, 2012), ("2013-2018", 2013, 2018), ("2019-2026", 2019, 2026), ("2015-2026", 2015, 2026), ("2021-2026", 2021, 2026), ("2020 only", 2020, 2020)):
    g = nn[(nn.season >= lo) & (nn.season <= hi)]
    m, se, n = ms(g.result); mk = g.spread_line.mean()
    print(f"  {lab}: n={n} mean home margin {m:+.2f} +-{se:.2f}  home win {100*(g.result>0).mean():.1f}%  mean closing spread {mk:+.2f}  residual vs line {ms(g.result-g.spread_line)[0]:+.2f} +-{ms(g.result-g.spread_line)[1]:.2f}")
x = (nn.season - 2012.5).values.astype(float); y = nn.result.values
X = np.column_stack([np.ones(len(x)), x]); b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b
se = math.sqrt(np.linalg.inv(X.T @ X)[1, 1] * r_.var(ddof=2))
print(f"  linear trend in the raw home margin: {b[1]:+.4f} +-{se:.4f} points per season (1999-2026, n={len(x)}); fitted 1999 {b[0]+b[1]*(1999-2012.5):.2f}, 2026 {b[0]+b[1]*(2026-2012.5):.2f}")
y2 = nn.spread_line.values; b2 = np.linalg.lstsq(X, y2, rcond=None)[0]
print(f"  linear trend in the mean closing spread: {b2[1]:+.4f} points per season; fitted 1999 {b2[0]+b2[1]*(1999-2012.5):.2f}, 2026 {b2[0]+b2[1]*(2026-2012.5):.2f}")


# online HFA of the production-style rating, value at the end of each season
def online_hfa(k=0.08, R=0.4, cap=28, kh=0.001, hfa0=2.5):
    r = {}; last = None; hfa = hfa0; out = {}
    for h, a, s, n, m, pl in zip(d.home.values, d.away.values, d.season.values, d.neutral.values, d.result.values, d.played.values):
        if s != last:
            if last is not None:
                out[last] = hfa
                for t in r: r[t] *= (1.0 - R)
            last = s
        if not pl: continue
        rh = r.get(h, 0.0); ra = r.get(a, 0.0)
        err = max(-cap, min(cap, m)) - (rh - ra + (0.0 if n else hfa))
        r[h] = rh + k * err; r[a] = ra - k * err
        if not n: hfa += kh * err
    out[last] = hfa
    return out


for kh in (0.001, 0.002, 0.004):
    o = online_hfa(kh=kh)
    print(f"  online HFA (gain {kh}) at season end:", {int(s): round(v, 2) for s, v in o.items() if s in (2002, 2006, 2010, 2014, 2018, 2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026)})

# ---------------------------------------------------------------- B. moneyline returns
print("\n== B. closing moneyline: return per unit staked by side and price (2006-2026, ties refunded) ==")


def imp(ml):
    ml = np.asarray(ml, float)
    return np.where(ml < 0, -ml / (-ml + 100.0), 100.0 / (ml + 100.0))


def dec(ml):
    ml = np.asarray(ml, float)
    return np.where(ml < 0, 1.0 + 100.0 / -ml, 1.0 + ml / 100.0)


m = p[p.home_moneyline.notna() & p.away_moneyline.notna()].copy()
side = pd.concat([
    pd.DataFrame({"season": m.season, "ml": m.home_moneyline, "opp": m.away_moneyline, "win": (m.result > 0).astype(float), "tie": (m.result == 0), "home": 1}),
    pd.DataFrame({"season": m.season, "ml": m.away_moneyline, "opp": m.home_moneyline, "win": (m.result < 0).astype(float), "tie": (m.result == 0), "home": 0})])
side["dec"] = dec(side.ml); side["p_raw"] = imp(side.ml); side["p_fair"] = side.p_raw / (side.p_raw + imp(side.opp))
side["ret"] = np.where(side.tie, 0.0, side.win * (side.dec - 1.0) - (1.0 - side.win))
print("games", len(m), "mean overround %.4f" % (imp(m.home_moneyline) + imp(m.away_moneyline) - 1).mean())
for lab, q in (("2006-2026", side), ("2015-2026", side[side.season >= 2015])):
    print(" ", lab)
    for name, g in (("all favourites (price < opp)", q[q.ml < q.opp]), ("all underdogs", q[q.ml > q.opp]), ("home sides", q[q.home == 1]), ("away sides", q[q.home == 0]),
                    ("fav -110..-149", q[(q.ml <= -110) & (q.ml > -150)]), ("fav -150..-249", q[(q.ml <= -150) & (q.ml > -250)]), ("fav -250..-499", q[(q.ml <= -250) & (q.ml > -500)]), ("fav -500 or shorter", q[q.ml <= -500]),
                    ("dog +100..+149", q[(q.ml >= 100) & (q.ml < 150)]), ("dog +150..+249", q[(q.ml >= 150) & (q.ml < 250)]), ("dog +250..+499", q[(q.ml >= 250) & (q.ml < 500)]), ("dog +500 or longer", q[q.ml >= 500])):
        mm, se, n = ms(g.ret)
        print(f"    {name:28s} n={n:5d} win {100*g.win.mean():5.1f}%  de-vig implied {100*g.p_fair.mean():5.1f}%  return {100*mm:+6.2f}% +-{100*se:.2f}")

# ---------------------------------------------------------------- C. what the juice says
print("\n== C. spread juice: does the side priced more expensively cover more often? (2006-2026) ==")
so = p[p.home_spread_odds.notna() & p.away_spread_odds.notna()].copy()
so["ph"] = imp(so.home_spread_odds) / (imp(so.home_spread_odds) + imp(so.away_spread_odds))
so["e"] = so.result - so.spread_line
for lab, q in (("2006-2026", so), ("2015-2026", so[so.season >= 2015]), ("2023-2026", so[so.season >= 2023])):
    for lo, hi in ((0.5, 0.51), (0.51, 0.52), (0.52, 0.535), (0.535, 0.7)):
        hs = q[(q.ph >= lo) & (q.ph < hi) & (q.ph != 0.5)]; as_ = q[(1 - q.ph >= lo) & (1 - q.ph < hi) & (q.ph != 0.5)]
        w = (hs.e > 0).sum() + (as_.e < 0).sum(); l = (hs.e < 0).sum() + (as_.e > 0).sum()
        pf = np.concatenate([hs.ph.values, 1 - as_.ph.values])
        if w + l:
            print(f"  {lab} de-vig cover prob of the dearer side in [{lo:.3f},{hi:.3f}): record {w}-{l} = {100*w/(w+l):.1f}% +-{100*math.sqrt(.25/(w+l)):.1f} (mean implied {100*pf.mean():.1f}%)")
    k = q.e != 0
    y = (q.e[k] > 0).astype(float).values; x = q.ph[k].values - 0.5
    b = np.dot(x, y - 0.5) / np.dot(x, x); r_ = (y - 0.5) - b * x; se = math.sqrt(r_.var() / np.dot(x, x))
    print(f"  {lab} regression (cover - 0.5) on (de-vig prob - 0.5), no intercept: slope {b:.2f} +-{se:.2f} (1.0 = the juice is fully informative), n={k.sum()}")
tt = p[p.over_odds.notna() & p.under_odds.notna()].copy()
tt["po"] = imp(tt.over_odds) / (imp(tt.over_odds) + imp(tt.under_odds)); tt["e"] = tt.total - tt.total_line
k = tt.e != 0; y = (tt.e[k] > 0).astype(float).values; x = tt.po[k].values - 0.5
b = np.dot(x, y - 0.5) / np.dot(x, x); r_ = (y - 0.5) - b * x; se = math.sqrt(r_.var() / np.dot(x, x))
print(f"  totals 2006-2026: slope of (over - 0.5) on (de-vig over prob - 0.5): {b:.2f} +-{se:.2f}, n={k.sum()}")

# ---------------------------------------------------------------- D. team totals
print("\n== D. team points around the market-implied team total ==")
for lab, q in (("1999-2026", p), ("2015-2026", p[p.season >= 2015])):
    ih = (q.total_line + q.spread_line) / 2.0; ia = (q.total_line - q.spread_line) / 2.0
    eh = q.home_score - ih; ea = q.away_score - ia
    e = np.concatenate([eh.values, ea.values])
    print(f"  {lab}: n={len(e)} mean {e.mean():+.2f} sd {e.std():.2f} mae {np.abs(e).mean():.2f} | corr(home err, away err) {np.corrcoef(eh, ea)[0,1]:+.3f} | sd home {eh.std():.2f} away {ea.std():.2f}")

# ---------------------------------------------------------------- E. which window for sigma
print("\n== E. sigma window: walk-forward log-loss 2015-2026 of normal probabilities built from the closing numbers ==")
e_m = (p.result - p.spread_line); e_t = (p.total - p.total_line)
print("  SD of margin error by season:", {int(s): round(v, 2) for s, v in e_m.groupby(p.season).std().items()})
print("  SD of total error by season:", {int(s): round(v, 2) for s, v in e_t.groupby(p.season).std().items()})
for lab, back in (("all seasons before", 99), ("last 15", 15), ("last 10", 10), ("last 6", 6), ("last 3", 3)):
    llm = llt = 0.0; nm = nt_ = 0; sgs = []
    for s in range(2015, 2027):
        tr = p[(p.season < s) & (p.season >= s - back)]; te = p[p.season == s]
        sm = math.sqrt(np.mean((tr.result - tr.spread_line) ** 2)); st = math.sqrt(np.mean((tr.total - tr.total_line) ** 2)); sgs.append(sm)
        for off in (-10, -7, -3.5, 3.5, 7, 10):
            y = (te.result > te.spread_line + off).values; keep = (te.result != te.spread_line + off).values
            pr = np.clip(1 - ncdf_v(off / sm), 1e-6, 1 - 1e-6)
            llm += -np.sum(np.where(y[keep], math.log(pr), math.log(1 - pr))); nm += keep.sum()
            y = (te.total > te.total_line + off).values; keep = (te.total != te.total_line + off).values
            pr = np.clip(1 - ncdf_v(off / st), 1e-6, 1 - 1e-6)
            llt += -np.sum(np.where(y[keep], math.log(pr), math.log(1 - pr))); nt_ += keep.sum()
    print(f"  sigma from {lab:18s}: alt-spread log-loss {llm/nm:.5f}  alt-total log-loss {llt/nt_:.5f}  (mean margin sigma used {np.mean(sgs):.2f})")

# ---------------------------------------------------------------- F. key-number weights: which history
print("\n== F. key-number weights fitted on all earlier seasons vs only seasons from 2015 (new extra-point rule) ==")
MAXM = 70; msr = np.arange(-MAXM, MAXM + 1)


def smooth(mu, sigma):
    mu = np.asarray(mu, float)[:, None]
    return ncdf_v((msr[None, :] + 0.5 - mu) / sigma) - ncdf_v((msr[None, :] - 0.5 - mu) / sigma)


def fit_w(q, sigma, pool_from=22, shrink=0.0):
    pm = smooth(q.spread_line.values, sigma); am = q.result.abs().values
    expc = np.array([pm[:, msr == k].sum() + (pm[:, msr == -k].sum() if k else 0.0) for k in range(MAXM + 1)])
    obs = np.array([(am == k).sum() for k in range(MAXM + 1)], float)
    w = np.ones(MAXM + 1)
    w[:pool_from] = (obs[:pool_from] + shrink) / (expc[:pool_from] + shrink)
    w[pool_from:] = obs[pool_from:].sum() / expc[pool_from:].sum()
    return w


def keyed(mu, sigma, w):
    pm = smooth(mu, sigma) * w[np.abs(msr)][None, :]
    return pm / pm.sum(1, keepdims=True)


res = {}
for name, lo_fn, shrink in (("all earlier seasons", lambda s: 1999, 0.0), ("2015 onward only", lambda s: 2015, 0.0), ("last 10 seasons", lambda s: s - 10, 0.0),
                            ("2015 onward, shrunk (+20 pseudo-games per margin)", lambda s: 2015, 20.0), ("plain normal", None, 0.0)):
    ll = 0.0; n = 0
    for s in range(2019, 2027):
        te = p[p.season == s]
        if lo_fn is None:
            tr = p[p.season < s]; sg = math.sqrt(np.mean((tr.result - tr.spread_line) ** 2)); pk = smooth(te.spread_line.values, sg)
        else:
            tr = p[(p.season < s) & (p.season >= lo_fn(s))]; sg = math.sqrt(np.mean((tr.result - tr.spread_line) ** 2))
            pk = keyed(te.spread_line.values, sg, fit_w(tr, sg, shrink=shrink))
        ll += np.log(pk[np.arange(len(te)), te.result.values.astype(int) + MAXM]).sum(); n += len(te)
    res[name] = ll / n
    print(f"  {name:52s} exact-margin log-likelihood per game, seasons 2019-2026 (n={n}): {ll/n:.4f}")

# ---------------------------------------------------------------- G. alternate totals: normal vs empirical
print("\n== G. totals: normal vs empirical-residual probabilities for alternate totals, walk-forward 2015-2026 ==")
offs = (-10, -7, -3.5, -0.5, 0.5, 3.5, 7, 10)
acc = {"normal": [0.0, 0], "empirical residuals (last 10 seasons)": [0.0, 0], "normal on sqrt scale": [0.0, 0]}
cal = []
for s in range(2015, 2027):
    tr = p[(p.season < s) & (p.season >= s - 10)]; te = p[p.season == s]
    et = (tr.total - tr.total_line).values; st = math.sqrt(np.mean(et ** 2))
    # sqrt-scale: sqrt(total) - sqrt(line) is closer to symmetric
    zt = np.sqrt(tr.total.values) - np.sqrt(tr.total_line.values); sz = zt.std(); mz = zt.mean()
    for off in offs:
        line = te.total_line.values + off
        y = (te.total.values > line); keep = te.total.values != line
        pn = np.clip(1 - ncdf_v(off / st), 1e-6, 1 - 1e-6) * np.ones(len(te))
        pe = np.clip(((et > off).sum() + 0.5 * (et == off).sum() + 1.0) / (len(et) + 2.0), 1e-6, 1 - 1e-6) * np.ones(len(te))
        ps = np.clip(1 - ncdf_v((np.sqrt(np.maximum(line, 1.0)) - np.sqrt(te.total_line.values) - mz) / sz), 1e-6, 1 - 1e-6)
        for nm_, pr in (("normal", pn), ("empirical residuals (last 10 seasons)", pe), ("normal on sqrt scale", ps)):
            acc[nm_][0] += -np.sum(np.where(y[keep], np.log(pr[keep]), np.log(1 - pr[keep]))); acc[nm_][1] += keep.sum()
        cal.append(dict(off=off, n=int(keep.sum()), actual=y[keep].mean(), normal=pn[keep].mean(), empirical=pe[keep].mean(), sqrt_scale=ps[keep].mean()))
for k_, v in acc.items():
    print(f"  {k_:40s} log-loss {v[0]/v[1]:.5f} (n={v[1]})")
C = pd.DataFrame(cal).groupby("off").apply(lambda g: pd.Series({"n": g.n.sum(), "actual": np.average(g.actual, weights=g.n), "normal": np.average(g.normal, weights=g.n),
                                                              "empirical": np.average(g.empirical, weights=g.n), "sqrt_scale": np.average(g.sqrt_scale, weights=g.n)}))
print(C.round(4).to_string())
ev = p[p.season >= 2015]
print("  over rate at the closing total 2015-2026: %.4f (n=%d, pushes excluded); 1999-2014: %.4f" % (
    (ev.total > ev.total_line).sum() / (ev.total != ev.total_line).sum(), (ev.total != ev.total_line).sum(),
    (p[p.season < 2015].total > p[p.season < 2015].total_line).sum() / (p[p.season < 2015].total != p[p.season < 2015].total_line).sum()))
print("  median of (total - closing total): 2015-2026 %.1f ; mean %.2f" % ((ev.total - ev.total_line).median(), (ev.total - ev.total_line).mean()))

# ---------------------------------------------------------------- H. scoring environment
print("\n== H. scoring by season ==")
print(p.groupby("season").agg(n=("total", "size"), mean_total=("total", "mean"), mean_total_line=("total_line", "mean"), sd_total=("total", "std"), sd_margin=("result", "std")).round(2).T.to_string())
