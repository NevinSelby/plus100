"""Section 1: calibration and accuracy of Pinnacle closing odds under
different de-vig methods (multiplicative, additive, power, Shin).
Usage: python s1_calibration.py DATA.pkl"""
import sys
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, TIERS, ah_profit, ah_units, brier_vec, ci_str,
                 gamma_fit, load, logloss_vec, logpool_fit, mean_ci, rps_vec, valid_odds)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 50)
pd.set_option("display.max_rows", 200)
df, _ = load(sys.argv[1])

x = df[valid_odds(df, ["psc_h", "psc_d", "psc_a"], 1.0, 1.12)].copy()
O = x[["psc_h", "psc_d", "psc_a"]].to_numpy()
x["booksum"] = (1 / O).sum(1)
y = x.y.to_numpy()
P = {k: f(O) for k, f in DEVIG.items()}
mid = x.index.to_numpy()
print(f"Pinnacle closing 1X2 rows: {len(x):,}  ({x.date.min().date()} .. {x.date.max().date()})")
print("\nmean Pinnacle closing overround by season start year, main 16 leagues:")
print(x[x.tier != "extra"].groupby("syear").booksum.agg(["mean", "size"]).round(4).T.to_string())
print("\nmean Pinnacle closing overround by tier, seasons 2022+:")
print(x[x.syear >= RECENT_FROM].groupby("tier").booksum.agg(["mean", "median", "size"]).round(4).to_string())


def table(mask, label):
    idx = np.flatnonzero(mask)
    yy = y[idx]
    rows = []
    base = logloss_vec(P["multiplicative"][idx], yy)
    for k in DEVIG:
        p = P[k][idx]
        ll = logloss_vec(p, yy)
        d, lo, hi, _ = mean_ci(ll - base)
        g, gse = gamma_fit(p, yy)
        rows.append({"method": k, "n": len(idx), "logloss": ll.mean(), "brier": brier_vec(p, yy).mean(),
                     "rps": rps_vec(p, yy).mean(), "dLL_vs_mult_x1e4": d * 1e4,
                     "lo": lo * 1e4, "hi": hi * 1e4, "gamma": g, "gamma_se": gse,
                     "draw_pred": p[:, 1].mean(), "draw_obs": (yy == 1).mean(),
                     "home_pred": p[:, 0].mean(), "home_obs": (yy == 0).mean(),
                     "away_pred": p[:, 2].mean(), "away_obs": (yy == 2).mean()})
    out = pd.DataFrame(rows).set_index("method")
    print(f"\n== {label} ==")
    print(out.round(5).to_string())
    return out


recent = (x.syear >= RECENT_FROM).to_numpy()
since19 = (x.syear >= 2019).to_numpy()
main = (x.tier != "extra").to_numpy()
allm = np.ones(len(x), bool)
table(allm, "ALL leagues, 2012 onwards")
table(since19, "ALL leagues, 2019 onwards")
table(recent, "ALL leagues, RECENT (2022 onwards)")
table(recent & main, "Main 16 leagues, RECENT")
for t in TIERS:
    tm = (x.tier == t).to_numpy()
    table(recent & tm, f"tier {t}, RECENT (2022 onwards)")
    table(tm, f"tier {t}, 2012 onwards")

# ---- per league, recent window
print("\n== per league, RECENT window: Pinnacle closing ==")
rows = []
for lg, g in x[recent].groupby("league"):
    idx = np.flatnonzero((x.league == lg).to_numpy() & recent)
    yy = y[idx]
    r = {"league": lg, "tier": g.tier.iloc[0], "n": len(idx), "overround": g.booksum.mean() - 1}
    for k in ("multiplicative", "power", "shin"):
        r[f"ll_{k[:4]}"] = logloss_vec(P[k][idx], yy).mean()
    gm, gse = gamma_fit(P["multiplicative"][idx], yy)
    gp, gpse = gamma_fit(P["power"][idx], yy)
    r.update({"gamma_mult": gm, "gamma_pow": gp, "gamma_se": gpse,
              "draw_obs": (yy == 1).mean(), "draw_pow": P["power"][idx][:, 1].mean()})
    r["draw_z"] = (r["draw_obs"] - r["draw_pow"]) / np.sqrt(r["draw_obs"] * (1 - r["draw_obs"]) / len(idx))
    rows.append(r)
pl = pd.DataFrame(rows).sort_values(["tier", "league"])
print(pl.round(4).to_string(index=False))
print("leagues where power beats multiplicative on log-loss:", int((pl.ll_powe < pl.ll_mult).sum()), "of", len(pl))
print("leagues where |draw_z| > 1.96:", int((pl.draw_z.abs() > 1.96).sum()), "of", len(pl), "(1.6 expected by chance)")

# ---- favourite-longshot table
print("\n== favourite-longshot table: every outcome is one observation, by Pinnacle closing odds ==")
edges = [1.0, 1.25, 1.5, 1.8, 2.2, 2.7, 3.3, 4.0, 5.0, 7.0, 10.0, 15.0, 1000]
for label, msk in (("2012 onwards, all leagues", allm), ("2019 onwards, all leagues", since19),
                   ("RECENT, all leagues", recent), ("RECENT, main 16", recent & main)):
    idx = np.flatnonzero(msk)
    odds = O[idx].ravel()
    win = np.eye(3)[y[idx]].ravel()
    match = np.repeat(mid[idx], 3)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        b = (odds >= lo) & (odds < hi)
        if b.sum() < 50:
            continue
        roi, rlo, rhi, _ = mean_ci(win[b] * odds[b] - 1, cluster=match[b])
        r = {"odds": f"{lo:g}-{hi:g}", "n": int(b.sum()), "obs_freq": win[b].mean(),
             "roi_close_%": roi * 100, "roi_lo": rlo * 100, "roi_hi": rhi * 100}
        for k in DEVIG:
            r[k[:5]] = P[k][idx].ravel()[b].mean()
        for k in ("multiplicative", "power", "shin"):
            se = np.sqrt(win[b].mean() * (1 - win[b].mean()) / b.sum())
            r["z_" + k[:4]] = (win[b].mean() - P[k][idx].ravel()[b].mean()) / se
        rows.append(r)
    print(f"-- {label} --")
    print(pd.DataFrame(rows).round(4).to_string(index=False))

# ---- draw calibration
print("\n== draw calibration by predicted draw probability ==")
for label, msk in (("2012 onwards, all leagues", allm), ("RECENT, all leagues", recent)):
    for k in ("multiplicative", "power", "shin"):
        p = P[k][msk][:, 1]
        bins = [0, 0.15, 0.20, 0.23, 0.25, 0.27, 0.29, 0.31, 0.34, 1]
        g = pd.DataFrame({"p": p, "o": (y[msk] == 1).astype(float), "b": pd.cut(p, bins)}).groupby(
            "b", observed=True).agg(n=("p", "size"), pred=("p", "mean"), obs=("o", "mean"))
        g["z"] = (g.obs - g.pred) / np.sqrt(g.obs * (1 - g.obs) / g.n)
        print(f"-- {label} / {k} --")
        print(g.round(4).to_string())
# a free draw intercept on top of the de-vigged probabilities (0 = draws calibrated)
print("\n== draw intercept beside the de-vigged log-probabilities (0 = calibrated draws) ==")
draw_col = np.tile(np.array([0.0, 1.0, 0.0]), (len(x), 1))
for label, msk in (("2012 onwards all", allm), ("RECENT all", recent), ("RECENT main 16", recent & main),
                   ("RECENT extra", recent & ~main)):
    for k in ("multiplicative", "power", "shin"):
        th, cov = logpool_fit([np.log(P[k][msk]), draw_col[msk]], y[msk])
        se = np.sqrt(np.diag(cov))
        print(f"{label:18s} {k:15s} slope={th[0]:.4f} (se {se[0]:.4f})  draw_intercept={th[1]:+.4f} (se {se[1]:.4f})  n={msk.sum():,}")

# ---- pre-match Pinnacle and averages, for context: which price is sharper?
print("\n== sharpness of different prices on the same matches (main 16, 2019 onwards, power de-vig) ==")
cols = {"Pinnacle close": ["psc_h", "psc_d", "psc_a"], "Pinnacle pre-match": ["ps_h", "ps_d", "ps_a"],
        "Average close": ["avgc_h", "avgc_d", "avgc_a"], "Average pre-match": ["avg_h", "avg_d", "avg_a"],
        "Bet365 close": ["b365c_h", "b365c_d", "b365c_a"], "Bet365 pre-match": ["b365_h", "b365_d", "b365_a"],
        "Max close": ["maxc_h", "maxc_d", "maxc_a"], "Max pre-match": ["max_h", "max_d", "max_a"]}
ok = np.ones(len(df), bool)
for k, c in cols.items():
    ok &= valid_odds(df, c, 0.90, 1.20)
ok &= (df.syear >= 2019).to_numpy() & (df.tier != "extra").to_numpy()
z = df[ok]
yy = z.y.to_numpy()
base = None
rows = []
for k, c in cols.items():
    Oz = z[c].to_numpy()
    bs = (1 / Oz).sum(1)
    # prices whose book sum is below 1 (best-of-market) cannot be de-vigged: normalise
    pm = (1 / Oz) / bs[:, None]
    pp = np.where((bs > 1.0005)[:, None], DEVIG["power"](np.where((bs > 1.0005)[:, None], Oz, 3.0)), pm)
    ll = logloss_vec(pp, yy)
    if base is None:
        base = ll
    d, lo, hi, _ = mean_ci(ll - base)
    rows.append({"price": k, "n": len(z), "overround_%": (bs.mean() - 1) * 100, "logloss_power": ll.mean(),
                 "logloss_mult": logloss_vec(pm, yy).mean(),
                 "dLL_vs_PinnClose_x1e4": d * 1e4, "lo": lo * 1e4, "hi": hi * 1e4,
                 "brier_power": brier_vec(pp, yy).mean()})
print(pd.DataFrame(rows).round(5).to_string(index=False))
for t in ("top5", "second", "rest_eu"):
    zz = z[z.tier == t]
    print(f"  overround % in {t}: " + ", ".join(
        f"{k}: {((1 / zz[c].to_numpy()).sum(1).mean() - 1) * 100:.2f}" for k, c in cols.items()))

# ---- two-way markets: Pinnacle closing over/under 2.5
print("\n== Pinnacle closing over/under 2.5 (main 16 leagues, 2019 onwards) ==")
z = df[valid_odds(df, ["psc_o", "psc_u"], 1.0, 1.12)].copy()
O2 = z[["psc_o", "psc_u"]].to_numpy()
z["booksum"] = (1 / O2).sum(1)
y2 = 1 - z.over.to_numpy()          # column 0 = over
print(f"rows {len(z):,}, mean overround {z.booksum.mean() - 1:.4f}, over rate {z.over.mean():.4f}")
for label, msk in (("2019 onwards", np.ones(len(z), bool)), ("RECENT", (z.syear >= RECENT_FROM).to_numpy())):
    rows = []
    for k in ("multiplicative", "power", "shin"):
        p = DEVIG[k](O2[msk])
        g, gse = gamma_fit(p, y2[msk])
        rows.append({"method": k, "n": int(msk.sum()), "logloss": logloss_vec(p, y2[msk]).mean(),
                     "brier": brier_vec(p, y2[msk]).mean() / 2, "over_pred": p[:, 0].mean(),
                     "over_obs": z.over.to_numpy()[msk].mean(), "gamma": g, "gamma_se": gse})
    print(f"-- {label} --")
    print(pd.DataFrame(rows).round(5).to_string(index=False))
p = DEVIG["multiplicative"](O2)[:, 0]
g = pd.DataFrame({"p": p, "o": z.over.to_numpy().astype(float),
                  "b": pd.cut(p, [0, 0.35, 0.42, 0.47, 0.51, 0.55, 0.60, 0.67, 1])}).groupby(
    "b", observed=True).agg(n=("p", "size"), pred=("p", "mean"), obs=("o", "mean"))
g["z"] = (g.obs - g.pred) / np.sqrt(g.obs * (1 - g.obs) / g.n)
print(g.round(4).to_string())
for side, col, won in (("over", "psc_o", z.over.to_numpy() == 1), ("under", "psc_u", z.over.to_numpy() == 0)):
    print(f"blind ROI backing every {side} at the Pinnacle close: {ci_str(won * z[col].to_numpy() - 1)} %  n={len(z):,}")
print(z.groupby("tier").apply(lambda g: pd.Series({
    "n": len(g), "overround": g.booksum.mean() - 1, "over_obs": g.over.mean(),
    "over_pred_mult": (1 / g.psc_o / g.booksum).mean()}), include_groups=False).round(4).to_string())

# ---- Pinnacle closing Asian handicap
print("\n== Pinnacle closing Asian handicap (main 16 leagues, 2019 onwards) ==")
a = df[valid_odds(df, ["psc_ahh", "psc_aha"], 1.0, 1.12) & df.ahc_line.notna().to_numpy()].copy()
a["booksum"] = 1 / a.psc_ahh + 1 / a.psc_aha
u = ah_units(a.gd.to_numpy(), a.ahc_line.to_numpy())
ph = ah_profit(u, a.psc_ahh.to_numpy())
pa = ah_profit(-u, a.psc_aha.to_numpy())
fair_h = a.psc_ahh.to_numpy() * a.booksum.to_numpy()
fair_a = a.psc_aha.to_numpy() * a.booksum.to_numpy()
print(f"rows {len(a):,}, mean overround {a.booksum.mean() - 1:.4f}; settlement mix (home side): "
      + ", ".join(f"{k:+g}: {v:.3f}" for k, v in pd.Series(u).value_counts(normalize=True).sort_index().items()))
print("line mix: " + ", ".join(f"{k:+g}: {v:.3f}" for k, v in
                                a.ahc_line.value_counts(normalize=True).sort_index().items() if v > 0.02))
print(f"blind ROI home side at the Pinnacle close: {ci_str(ph)} %")
print(f"blind ROI away side at the Pinnacle close: {ci_str(pa)} %")
print(f"ROI home side at multiplicative fair odds: {ci_str(ah_profit(u, fair_h))} %")
print(f"ROI away side at multiplicative fair odds: {ci_str(ah_profit(-u, fair_a))} %")
ln = a.ahc_line.to_numpy()
for lab, msk in (("home is favourite (line<0)", ln < 0), ("level (line=0)", ln == 0), ("away is favourite (line>0)", ln > 0)):
    print(f"  {lab:28s} n={msk.sum():6d} home side at close {ci_str(ph[msk])} %   away side {ci_str(pa[msk])} %")
odds_all = np.concatenate([a.psc_ahh.to_numpy(), a.psc_aha.to_numpy()])
prof_all = np.concatenate([ph, pa])
fair_all = np.concatenate([ah_profit(u, fair_h), ah_profit(-u, fair_a)])
for lo, hi in ((1.0, 1.8), (1.8, 1.9), (1.9, 2.0), (2.0, 2.1), (2.1, 2.3), (2.3, 9)):
    b = (odds_all >= lo) & (odds_all < hi)
    print(f"  AH price {lo:g}-{hi:g}: n={b.sum():6d} ROI at close {ci_str(prof_all[b])} %   "
          f"ROI at multiplicative fair odds {ci_str(fair_all[b])} %")
