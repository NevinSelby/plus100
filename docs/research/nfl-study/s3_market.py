"""Section 2: model against the closing line. Section 8: SDs."""
import sys, math, itertools
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
from lib import *

d = pd.read_csv(os.path.join(WORK, "pred2.csv"), parse_dates=["date"])
ev = d[d.played & (d.season >= 2015)].copy()
print("eval games", len(ev), ev.season.min(), ev.season.max())


def ols(y, X, names):
    X = np.asarray(X, float); y = np.asarray(y, float)
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    r = y - X @ b
    s2 = r @ r / (len(y) - X.shape[1])
    # heteroskedasticity-robust (HC1) standard errors
    XtXi = np.linalg.inv(X.T @ X)
    meat = (X * r[:, None]).T @ (X * r[:, None])
    cov = XtXi @ meat @ XtXi * len(y) / (len(y) - X.shape[1])
    se = np.sqrt(np.diag(cov))
    return {n: (round(bi, 4), round(si, 4), round(bi / si, 2)) for n, bi, si in zip(names, b, se)}, math.sqrt(s2)


one = np.ones(len(ev))
print("\n== margin ~ model + closing spread (2015-2026, n=%d) ==" % len(ev))
for col in ("elo_wf", "pth_wf", "ridge_wf", "odm_wf", "ens_wf", "mki_wf"):
    r1, s1 = ols(ev.result, np.column_stack([one, ev[col]]), ["const", col])
    r2, s2 = ols(ev.result, np.column_stack([one, ev[col], ev.spread_line]), ["const", col, "spread"])
    r3, s3 = ols(ev.result, np.column_stack([ev[col], ev.spread_line]), [col, "spread"])
    print(col, "alone:", r1, "resid sd", round(s1, 3))
    print("   with spread:", r2, "resid sd", round(s2, 3))
    print("   no intercept:", r3)
r, s = ols(ev.result, np.column_stack([one, ev.spread_line]), ["const", "spread"])
print("spread alone:", r, "resid sd", round(s, 3))
# per-era stability of the model weight
for a, b in ((2002, 2008), (2009, 2014), (2015, 2020), (2021, 2026)):
    q = d[d.played & (d.season >= a) & (d.season <= b)]
    # elo/pts have fixed-config versions only from 2015; use ens for 2015+, otherwise skip
    if a >= 2015:
        r3, _ = ols(q.result, np.column_stack([q.ens_wf, q.spread_line]), ["ens", "spread"])
        print(a, b, "n", len(q), r3)

print("\n== total ~ model + closing total ==")
for col in ("odt_wf", "odjt_wf", "mkit_wf"):
    r2, s2 = ols(ev.total, np.column_stack([one, ev[col], ev.total_line]), ["const", col, "total_line"])
    print(col, r2, "resid sd", round(s2, 3))
r, s = ols(ev.total, np.column_stack([one, ev.total_line]), ["const", "total_line"])
print("total_line alone:", r, "resid sd", round(s, 3))

print("\n== ATS when the model disagrees with the closing spread (bet the model's side at -110) ==")
for col in ("elo_wf", "pth_wf", "ridge_wf", "ens_wf"):
    print(col)
    diff = ev[col] - ev.spread_line
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (1, 99), (2, 99), (4, 99), (5, 99), (0, 99)):
        k = (diff.abs() >= lo) & (diff.abs() < hi)
        w, l, p, roi = ats(diff[k] > 0, ev.result[k], ev.spread_line[k])
        print(f"   |diff| in [{lo},{hi}): ", fmt_ats(w, l, p, roi))
print("by season, ens, |diff|>=2")
diff = ev.ens_wf - ev.spread_line
for s_, g in ev.groupby("season"):
    k = (diff[g.index].abs() >= 2)
    w, l, p, roi = ats(diff[g.index][k] > 0, g.result[k], g.spread_line[k])
    print("  ", s_, fmt_ats(w, l, p, roi))

print("\n== Totals: O/U when model disagrees with closing total ==")
for col in ("odt_wf", "odjt_wf"):
    print(col)
    diff = ev[col] - ev.total_line
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (1, 99), (2, 99), (4, 99), (0, 99)):
        k = (diff.abs() >= lo) & (diff.abs() < hi)
        w, l, p, roi = ats(diff[k] > 0, ev.total[k], ev.total_line[k])
        print(f"   |diff| in [{lo},{hi}): ", fmt_ats(w, l, p, roi))
    for lab, k in (("model says over by 2+", diff >= 2), ("model says under by 2+", diff <= -2)):
        w, l, p, roi = ats(diff[k] > 0, ev.total[k], ev.total_line[k])
        print("   ", lab, fmt_ats(w, l, p, roi))

print("\n== blanket strategies at the closing line, 2015-2026 ==")
allp = d[d.played].copy()
for lab, q in (("2015-2026", ev), ("1999-2014", allp[allp.season < 2015])):
    nn = q[q.neutral == 0]
    for name, pick, sub in (("home", np.ones(len(nn), bool), nn), ("home dogs", np.ones((nn.spread_line < 0).sum(), bool), nn[nn.spread_line < 0]),
                            ("home favs", np.ones((nn.spread_line > 0).sum(), bool), nn[nn.spread_line > 0])):
        w, l, p, roi = ats(pick, sub.result, sub.spread_line); print(lab, name, fmt_ats(w, l, p, roi))
    w, l, p, roi = ats(q.spread_line < 0, q.result, q.spread_line); print(lab, "underdog (pick'em skipped as home)", fmt_ats(w, l, p, roi))
    w, l, p, roi = ats(np.ones(len(q), bool), q.total, q.total_line); print(lab, "over", fmt_ats(w, l, p, roi))

print("\n== Section 8: SD around the closing numbers ==")
for lab, q in (("1999-2014", allp[allp.season < 2015]), ("2015-2026", ev), ("2021-2026", ev[ev.season >= 2021]), ("1999-2026", allp)):
    e = q.result - q.spread_line; t = q.total - q.total_line
    print(lab, "n", len(q), "margin: mean %.3f sd %.3f mae %.3f | total: mean %.3f sd %.3f mae %.3f | corr(e,t) %.3f" %
          (e.mean(), e.std(), e.abs().mean(), t.mean(), t.std(), t.abs().mean(), np.corrcoef(e, t)[0, 1]))
print("SD of margin error by |spread| bucket, 2015+")
ev["abs_s"] = ev.spread_line.abs()
for lo, hi in ((0, 2.5), (2.5, 3.5), (3.5, 6.5), (6.5, 9.5), (9.5, 30)):
    q = ev[(ev.abs_s >= lo) & (ev.abs_s < hi)]; e = q.result - q.spread_line
    print("  |spread| [%.1f,%.1f) n %d sd %.2f mae %.2f" % (lo, hi, len(q), e.std(), e.abs().mean()))
print("SD of margin error by closing total bucket, 2015+ (and all seasons)")
for lab, q0 in (("2015+", ev), ("all", allp)):
    for lo, hi in ((0, 40), (40, 43), (43, 46), (46, 49), (49, 52), (52, 70)):
        q = q0[(q0.total_line >= lo) & (q0.total_line < hi)]; e = q.result - q.spread_line; t = q.total - q.total_line
        print("  ", lab, "total_line [%d,%d) n %d margin sd %.2f total sd %.2f" % (lo, hi, len(q), e.std(), t.std()))
# regress squared error on total_line
e2 = (allp.result - allp.spread_line) ** 2
r, _ = ols(e2, np.column_stack([np.ones(len(allp)), allp.total_line - 44, allp.spread_line.abs()]), ["const", "total_line-44", "abs_spread"])
print("squared margin error ~ total_line, |spread| (all seasons):", r)
t2 = (allp.total - allp.total_line) ** 2
r, _ = ols(t2, np.column_stack([np.ones(len(allp)), allp.total_line - 44]), ["const", "total_line-44"])
print("squared total error ~ total_line (all seasons):", r)
# normality: kurtosis, tails
for lab, e in (("margin err", ev.result - ev.spread_line), ("total err", ev.total - ev.total_line)):
    z = (e - e.mean()) / e.std()
    print(lab, "skew %.3f excess kurtosis %.3f  P(|z|>1) %.3f (normal .317)  P(|z|>2) %.3f (normal .0455)" % ((z ** 3).mean(), (z ** 4).mean() - 3, (z.abs() > 1).mean(), (z.abs() > 2).mean()))
# calibration of the win probability from the spread via normal with sigma
sig = (ev.result - ev.spread_line).std()
ev["p_home"] = ncdf_v(ev.spread_line / sig)
ev["bucket"] = pd.cut(ev.p_home, [0, .2, .3, .4, .5, .6, .7, .8, 1.0])
nt = ev[ev.result != 0]
print(nt.groupby("bucket", observed=True).agg(n=("p_home", "size"), pred=("p_home", "mean"), actual=("result", lambda s: (s > 0).mean())).round(3))
