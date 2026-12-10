"""Sections 5, 6, 7: situational effects, quarterback changes, totals and weather.
Residuals against the closing line and against the walk-forward model."""
import sys, math, itertools
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = pd.read_csv(os.path.join(WORK, "pred2.csv"), parse_dates=["date"])
# long-sample model columns: fixed configuration (the one chosen on all data), ratings still walk-forward
P = d.played.values; S = d.season.values; H = d.home.values; A = d.away.values; N = d.neutral.values
res = d.result.values; HS = d.home_score.values; AS = d.away_score.values


def pts_pass_hfa(k, R, cap, kh, hfa0=2.5):
    r = {}; out = np.zeros(len(d)); last = None; hfa = hfa0
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in r: r[t] *= (1.0 - R)
            last = S[i]
        h, a = H[i], A[i]; rh = r.get(h, 0.0); ra = r.get(a, 0.0)
        pred = rh - ra + (0.0 if N[i] else hfa); out[i] = pred
        if not P[i]: continue
        err = max(-cap, min(cap, res[i])) - pred
        r[h] = rh + k * err; r[a] = ra - k * err
        if not N[i]: hfa += kh * err
    return out


def tot_pass(k, R, cap, kmu, mu0=42.0):
    """Team total-points tendency rating: expected total = mu + t_h + t_a."""
    t = {}; out = np.zeros(len(d)); last = None; mu = mu0
    tt = d.total.values
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for x in t: t[x] *= (1.0 - R)
            last = S[i]
        h, a = H[i], A[i]; th = t.get(h, 0.0); ta = t.get(a, 0.0)
        pred = mu + th + ta; out[i] = pred
        if not P[i]: continue
        err = max(-cap, min(cap, tt[i] - pred))
        t[h] = th + k * err; t[a] = ta + k * err; mu += kmu * err
    return out


d["m_fix"] = pts_pass_hfa(0.08, 0.4, 28, 0.001)
# choose the total-rating config on 2002-2014 only, then apply everywhere (reported both ways)
best = None
grid = {}
for k, R, cap, kmu in itertools.product([0.02, 0.03, 0.04, 0.05, 0.06], [0.2, 0.3, 0.4, 0.5, 0.6], [21, 28, 99], [0.002, 0.005, 0.01, 0.02]):
    grid[(k, R, cap, kmu)] = tot_pass(k, R, cap, kmu)
tr = P & (S >= 2002) & (S < 2015)
rows = sorted((np.mean((d.total.values[tr] - x[tr]) ** 2), key) for key, x in grid.items())
print("total-rating best configs on 2002-2014:", [(round(math.sqrt(a), 3), b) for a, b in rows[:4]])
tr2 = P & (S >= 2002)
rows2 = sorted((np.mean((d.total.values[tr2] - x[tr2]) ** 2), key) for key, x in grid.items())
print("total-rating best configs on 2002-2026:", [(round(math.sqrt(a), 3), b) for a, b in rows2[:4]])
# walk-forward selection
twf = np.full(len(d), np.nan)
for season in range(2015, 2027):
    trn = P & (S >= 2002) & (S < season)
    key = min(grid, key=lambda kk: np.mean((d.total.values[trn] - grid[kk][trn]) ** 2))
    twf[S == season] = grid[key][S == season]
d["t_wf"] = twf
d["t_fix"] = grid[rows[0][1]]
ev = d[d.played & (d.season >= 2015)]
for col in ("t_wf", "odt_wf", "total_line"):
    e = ev.total - ev[col]; print(f"total model {col}: n={len(ev)} MAE {e.abs().mean():.3f} RMSE {math.sqrt((e**2).mean()):.3f} bias {e.mean():+.3f}")

p = d[d.played & (d.season >= 2002)].copy()
p["r_mkt"] = p.result - p.spread_line
p["r_mod"] = p.result - np.where(p.season >= 2015, p.pth_wf, p.m_fix)
p["t_mkt"] = p.total - p.total_line
p["t_mod"] = p.total - np.where(p.season >= 2015, p.t_wf, p.t_fix)
print("check: model residual sd %.2f (2015+ %.2f) ; market %.2f" % (p.r_mod.std(), p[p.season >= 2015].r_mod.std(), p.r_mkt.std()))


def ms(x):
    x = np.asarray(x, float); n = len(x)
    if n < 2: return "n=%d" % n
    m = x.mean(); se = x.std(ddof=1) / math.sqrt(n)
    return f"{m:+.2f} +-{se:.2f} (n={n}, t={m/se:+.1f})"


def show(lab, q):
    print(f"  {lab:46s} vs line {ms(q.r_mkt):32s} | vs model {ms(q.r_mod)}")


def show_t(lab, q):
    print(f"  {lab:46s} vs total line {ms(q.t_mkt):32s} | vs model total {ms(q.t_mod)}")


for era, q in (("2002-2026", p), ("2015-2026", p[p.season >= 2015]), ("2002-2014", p[p.season < 2015])):
    print(f"\n===== HOME-MARGIN residuals, {era} (positive = home did better than expected) =====")
    reg = q[(q.game_type == "REG")]
    rd = reg.home_rest - reg.away_rest
    show("all games", q)
    show("home rest advantage >= 6 days (bye vs normal)", reg[rd >= 6])
    show("away rest advantage >= 6 days", reg[rd <= -6])
    show("home off bye (rest>=13), away not", reg[(reg.home_rest >= 13) & (reg.away_rest < 13)])
    show("away off bye (rest>=13), home not", reg[(reg.away_rest >= 13) & (reg.home_rest < 13)])
    show("both off bye", reg[(reg.away_rest >= 13) & (reg.home_rest >= 13)])
    show("home rest adv 1-3 days", reg[(rd >= 1) & (rd <= 3)])
    show("away rest adv 1-3 days", reg[(rd <= -1) & (rd >= -3)])
    show("short week both (rest<=4 each, Thursday)", reg[(reg.home_rest <= 4) & (reg.away_rest <= 4)])
    show("home short (<=5) vs away normal (>=6)", reg[(reg.home_rest <= 5) & (reg.away_rest >= 6)])
    show("away short (<=5) vs home normal (>=6)", reg[(reg.away_rest <= 5) & (reg.home_rest >= 6)])
    show("home long rest 9-11 (mini-bye) vs away <=8", reg[(reg.home_rest.between(9, 11)) & (reg.away_rest <= 8)])
    show("away long rest 9-11 (mini-bye) vs home <=8", reg[(reg.away_rest.between(9, 11)) & (reg.home_rest <= 8)])
    show("division game", q[q.div_game == 1]); show("non-division game", q[q.div_game == 0])
    show("neutral site", q[q.neutral == 1]); show("playoffs (non-neutral)", q[(q.game_type != "REG") & (q.neutral == 0)])
    show("roof dome/closed", q[q.roof.isin(["dome", "closed"])]); show("roof outdoors/open", q[q.roof.isin(["outdoors", "open"])])
    show("week 1", q[q.week == 1]); show("weeks 2-4", q[q.week.between(2, 4)]); show("weeks 15+ regular season", reg[reg.week >= 15])
    show("Thursday", q[q.weekday == "Thursday"]); show("Monday", q[q.weekday == "Monday"])
    # per-day slope
    x = rd.values.astype(float)
    for nm, y in (("line", reg.r_mkt.values), ("model", reg.r_mod.values)):
        X = np.column_stack([np.ones(len(x)), np.clip(x, -7, 7)]); b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b
        se = math.sqrt(np.linalg.inv(X.T @ X)[1, 1] * r_.var(ddof=2))
        print(f"  slope per day of rest advantage (clipped +-7) vs {nm}: {b[1]:+.3f} +-{se:.3f}")
    # favourite-side effects in division games
    fav = np.where(q.spread_line >= 0, 1, -1)
    q2 = q.assign(fav_r=fav * q.r_mkt)
    print("  favourite margin vs line: division %s | non-division %s" % (ms(q2[q2.div_game == 1].fav_r), ms(q2[q2.div_game == 0].fav_r)))
    print("  model |error|: division %.2f, non-division %.2f ; market |error|: division %.2f, non-division %.2f" % (
        q[q.div_game == 1].r_mod.abs().mean(), q[q.div_game == 0].r_mod.abs().mean(), q[q.div_game == 1].r_mkt.abs().mean(), q[q.div_game == 0].r_mkt.abs().mean()))
    print(f"\n===== TOTALS residuals, {era} (positive = more points than expected) =====")
    show_t("all games", q)
    show_t("division game", q[q.div_game == 1]); show_t("non-division", q[q.div_game == 0])
    show_t("roof dome/closed", q[q.roof.isin(["dome", "closed"])]); show_t("roof outdoors/open", q[q.roof.isin(["outdoors", "open"])])
    show_t("Thursday", q[q.weekday == "Thursday"]); show_t("short week both", reg[(reg.home_rest <= 4) & (reg.away_rest <= 4)])
    show_t("playoffs", q[q.game_type != "REG"]); show_t("week 1", q[q.week == 1]); show_t("weeks 15+ reg", reg[reg.week >= 15])
    o = q[q.roof.isin(["outdoors", "open"]) & q.wind.notna() & q.temp.notna()]
    print("   outdoor games with weather recorded:", len(o), "of", len(q[q.roof.isin(["outdoors", "open"])]))
    for lo, hi in ((0, 4), (5, 9), (10, 14), (15, 19), (20, 60)):
        show_t(f"wind {lo}-{hi} mph", o[o.wind.between(lo, hi)])
    show_t("wind >= 15 mph", o[o.wind >= 15]); show_t("wind >= 13 mph", o[o.wind >= 13])
    for lo, hi in ((-20, 24), (25, 32), (33, 45), (46, 60), (61, 75), (76, 120)):
        show_t(f"temp {lo}..{hi} F", o[o.temp.between(lo, hi)])
    for nm, y in (("total line", o.t_mkt.values), ("model total", o.t_mod.values)):
        X = np.column_stack([np.ones(len(o)), np.maximum(o.wind.values - 10, 0), np.maximum(32 - o.temp.values, 0)])
        b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b; cov = np.linalg.inv(X.T @ X) * r_.var(ddof=3)
        print(f"   OLS {nm} residual ~ const {b[0]:+.2f} + {b[1]:+.3f}(+-{math.sqrt(cov[1,1]):.3f}) per mph over 10 + {b[2]:+.3f}(+-{math.sqrt(cov[2,2]):.3f}) per F below 32")
        X = np.column_stack([np.ones(len(o)), o.wind.values, o.temp.values])
        b = np.linalg.lstsq(X, y, rcond=None)[0]; r_ = y - X @ b; cov = np.linalg.inv(X.T @ X) * r_.var(ddof=3)
        print(f"   OLS {nm} residual ~ const {b[0]:+.2f} + {b[1]:+.3f}(+-{math.sqrt(cov[1,1]):.3f}) per mph + {b[2]:+.3f}(+-{math.sqrt(cov[2,2]):.3f}) per F")
    w15 = o[o.wind >= 15]
    wu, lu, pu, roi = ats(np.zeros(len(w15), bool), w15.total, w15.total_line)
    print("   under when wind >= 15 mph (actual game-time wind, not a forecast):", fmt_ats(wu, lu, pu, roi))

# model accuracy by week of season (2015+)
print("\n== model vs market MAE by week bucket, 2015-2026 ==")
ev = p[p.season >= 2015]
for lab, q in (("week 1", ev[ev.week == 1]), ("weeks 2-4", ev[ev.week.between(2, 4)]), ("weeks 5-9", ev[ev.week.between(5, 9)]), ("weeks 10-14", ev[ev.week.between(10, 14)]),
               ("weeks 15-18", ev[(ev.week >= 15) & (ev.game_type == "REG")]), ("playoffs", ev[ev.game_type != "REG"])):
    print(f"  {lab:12s} n={len(q)} model MAE {q.r_mod.abs().mean():.2f}  line MAE {q.r_mkt.abs().mean():.2f}  gap {q.r_mod.abs().mean()-q.r_mkt.abs().mean():+.2f}  mean |model-line| {(q.pth_wf-q.spread_line).abs().mean():.2f}")

p.to_csv(os.path.join(WORK, "resid.csv"), index=False)
