"""Section 2: the product model against the market, and the weight the model
deserves beside the market price (log-linear and linear pools, walk-forward).
Usage: python s2_model_vs_market.py DATA.pkl"""
import sys
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, TIERS, brier_vec, gamma_fit, load, logloss_vec,
                 logpool_fit, logpool_predict, mean_ci, valid_odds)

pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_rows", 300)
df, _ = load(sys.argv[1])
df = df[df.m_h.notna()].copy()

# pre-match market average: Avg from 2019/20, BetBrain average before that (main leagues only)
for o in "hda":
    df["avgp_" + o] = df["avg_" + o].where(df["avg_" + o].notna(), df["bbav_" + o])
MARKETS = {"pinn_close": ["psc_h", "psc_d", "psc_a"], "pinn_pre": ["ps_h", "ps_d", "ps_a"],
           "avg_pre": ["avgp_h", "avgp_d", "avgp_a"], "avg_close": ["avgc_h", "avgc_d", "avgc_a"],
           "b365_pre": ["b365_h", "b365_d", "b365_a"]}
PM, PP, OK = {}, {}, {}
for k, c in MARKETS.items():
    ok = valid_odds(df, c, 1.0, 1.15)
    O = np.where(ok[:, None], df[c].to_numpy(dtype=float), 3.0)
    PM[k] = DEVIG["multiplicative"](O)
    PP[k] = DEVIG["power"](O)
    OK[k] = ok
M = df[["m_h", "m_d", "m_a"]].to_numpy()
E = df[["e_h", "e_d", "e_a"]].to_numpy()
y = df.y.to_numpy()
tier = df.tier.to_numpy()
syear = df.syear.to_numpy()
league = df.league.to_numpy()
main = tier != "extra"


def acc(p, yy):
    return float((p.argmax(1) == yy).mean())


def groups():
    yield "all", np.ones(len(df), bool)
    yield "main", main
    for t in TIERS:
        yield t, tier == t


# ---------------------------------------------------------------- A. accuracy
print("== A. accuracy of model and market on the same matches ==")
for label, win in (("RECENT (2022 onwards)", syear >= RECENT_FROM), ("2019 onwards", syear >= 2019),
                   ("2012 onwards", syear >= 2012)):
    rows = []
    for g, gm in groups():
        msk = win & gm & OK["pinn_close"]
        if msk.sum() < 500:
            continue
        yy = y[msk]
        base = np.bincount(yy, minlength=3) / len(yy)
        ll_base = -np.log(base[yy]).mean()
        r = {"group": g, "n": int(msk.sum()), "LL_base": ll_base}
        for nm, p in (("model", M), ("elo", E), ("pinnC", PP["pinn_close"])):
            r["LL_" + nm] = logloss_vec(p[msk], yy).mean()
        for nm, p in (("model", M), ("elo", E), ("pinnC", PP["pinn_close"])):
            r["Br_" + nm] = brier_vec(p[msk], yy).mean()
        for nm, p in (("model", M), ("pinnC", PP["pinn_close"])):
            r["acc_" + nm] = acc(p[msk], yy)
        d = logloss_vec(M[msk], yy) - logloss_vec(PP["pinn_close"][msk], yy)
        m_, lo, hi, _ = mean_ci(d)
        r["dLL_model_minus_mkt"] = m_
        r["lo"], r["hi"] = lo, hi
        r["skill_share"] = (ll_base - r["LL_model"]) / (ll_base - r["LL_pinnC"])
        gm_, gse = gamma_fit(M[msk], yy)
        r["gamma_model"], r["g_se"] = gm_, gse
        rows.append(r)
    print(f"-- {label}: matches with a Pinnacle closing price --")
    print(pd.DataFrame(rows).round(4).to_string(index=False))

print("\n-- main 16, pre-match prices (same matches, all five prices present) --")
for label, win in (("RECENT (2022 onwards)", syear >= RECENT_FROM), ("2019 onwards", syear >= 2019)):
    rows = []
    for g in ("main", "top5", "second", "rest_eu"):
        gm = main if g == "main" else tier == g
        msk = win & gm
        for k in MARKETS:
            msk = msk & OK[k]
        yy = y[msk]
        r = {"group": g, "n": int(msk.sum()), "LL_model": logloss_vec(M[msk], yy).mean(),
             "LL_elo": logloss_vec(E[msk], yy).mean()}
        for k in MARKETS:
            r["LL_" + k] = logloss_vec(PP[k][msk], yy).mean()
        r["Br_model"] = brier_vec(M[msk], yy).mean()
        for k in ("pinn_close", "pinn_pre", "avg_pre"):
            r["Br_" + k] = brier_vec(PP[k][msk], yy).mean()
        d = logloss_vec(PP["avg_pre"][msk], yy) - logloss_vec(PP["pinn_pre"][msk], yy)
        r["avgpre_minus_pinnpre_x1e4"] = d.mean() * 1e4
        r["se_x1e4"] = d.std(ddof=1) / np.sqrt(len(d)) * 1e4
        rows.append(r)
    print(f"-- {label} --")
    print(pd.DataFrame(rows).round(4).to_string(index=False))

# ---------------------------------------------------------------- B. per league
print("\n== B. per league, RECENT window: model vs Pinnacle close ==")
rows = []
for lg in sorted(set(league)):
    msk = (league == lg) & (syear >= RECENT_FROM) & OK["pinn_close"]
    if msk.sum() < 200:
        continue
    yy = y[msk]
    d = logloss_vec(M[msk], yy) - logloss_vec(PP["pinn_close"][msk], yy)
    m_, lo, hi, _ = mean_ci(d)
    th, cov = logpool_fit([np.log(PP["pinn_close"][msk]), np.log(M[msk])], yy)
    rows.append({"league": lg, "tier": tier[msk][0], "n": int(msk.sum()),
                 "LL_model": logloss_vec(M[msk], yy).mean(), "LL_mkt": logloss_vec(PP["pinn_close"][msk], yy).mean(),
                 "dLL": m_, "lo": lo, "hi": hi, "Br_model": brier_vec(M[msk], yy).mean(),
                 "Br_mkt": brier_vec(PP["pinn_close"][msk], yy).mean(),
                 "pool_w_model": th[1], "se": np.sqrt(cov[1, 1]), "z": th[1] / np.sqrt(cov[1, 1])})
pl = pd.DataFrame(rows).sort_values(["tier", "league"])
print(pl.round(4).to_string(index=False))
print(f"leagues where the model has lower log-loss than the close: {(pl.dLL < 0).sum()} of {len(pl)}")
print(f"leagues with pooled model weight z > 1.96: {(pl.z > 1.96).sum()}, z < -1.96: {(pl.z < -1.96).sum()} "
      f"of {len(pl)} (about {0.025 * len(pl):.1f} expected each way by chance)")

# ---------------------------------------------------------------- C. log-linear pool, in-sample
print("\n== C. log-linear pool p ~ market^a * model^b (full-sample fits; b is the model's weight) ==")
for mk in ("pinn_close", "avg_close", "pinn_pre", "avg_pre", "b365_pre"):
    for label, win in (("2012 onwards", syear >= 2012), ("2019 onwards", syear >= 2019),
                       ("RECENT", syear >= RECENT_FROM)):
        rows = []
        for g, gm in groups():
            msk = win & gm & OK[mk]
            if msk.sum() < 1500:
                continue
            yy = y[msk]
            th, cov = logpool_fit([np.log(PP[mk][msk]), np.log(M[msk])], yy)
            se = np.sqrt(np.diag(cov))
            the, cove = logpool_fit([np.log(PP[mk][msk]), np.log(E[msk])], yy)
            rows.append({"group": g, "n": int(msk.sum()), "a_market": th[0], "se_a": se[0],
                         "b_model": th[1], "se_b": se[1], "z_b": th[1] / se[1],
                         "share_model": th[1] / (th[0] + th[1]),
                         "b_elo_only": the[1], "se_elo": np.sqrt(cove[1, 1])})
        if rows:
            print(f"-- market = {mk} (power de-vig), {label} --")
            print(pd.DataFrame(rows).round(4).to_string(index=False))

# ---------------------------------------------------------------- D. walk-forward pool
print("\n== D. walk-forward: weights fitted on all earlier seasons, scored on the next season ==")


def walk_forward(mk, first_test, by_tier):
    """Returns per-match out-of-sample log-loss for market-only (power de-vig as is),
    recalibrated market (one exponent) and market+model pool; fit on seasons < test season."""
    idx_all, ll_m, ll_r, ll_p, br_m, br_p, wts = [], [], [], [], [], [], []
    last = int(syear[OK[mk]].max())
    for s in range(first_test, last + 1):
        tiers = TIERS if by_tier else ("pooled",)
        for t in tiers:
            gm = np.ones(len(df), bool) if t == "pooled" else tier == t
            tr = gm & OK[mk] & (syear < s) & (syear >= 2012)
            te = gm & OK[mk] & (syear == s)
            if tr.sum() < 1500 or te.sum() < 50:
                continue
            Ltr, Lte = np.log(PP[mk]), np.log(M)
            th, _ = logpool_fit([Ltr[tr], Lte[tr]], y[tr])
            th1, _ = logpool_fit([Ltr[tr]], y[tr])
            pp = logpool_predict([Ltr[te], Lte[te]], th)
            pr = logpool_predict([Ltr[te]], th1)
            idx_all.append(np.flatnonzero(te))
            ll_m.append(logloss_vec(PP[mk][te], y[te]))
            ll_r.append(logloss_vec(pr, y[te]))
            ll_p.append(logloss_vec(pp, y[te]))
            br_m.append(brier_vec(PP[mk][te], y[te]))
            br_p.append(brier_vec(pp, y[te]))
            wts.append({"season": s, "tier": t, "n_train": int(tr.sum()), "n_test": int(te.sum()),
                        "a_market": th[0], "b_model": th[1]})
    cat = np.concatenate
    return cat(idx_all), cat(ll_m), cat(ll_r), cat(ll_p), cat(br_m), cat(br_p), pd.DataFrame(wts)


for mk, first in (("pinn_close", 2019), ("avg_pre", 2019), ("pinn_pre", 2019), ("avg_close", 2021)):
    for by_tier in (False, True):
        idx, llm, llr, llp, brm, brp, wts = walk_forward(mk, first, by_tier)
        print(f"\n-- market = {mk}; weights fitted {'per tier' if by_tier else 'pooled over all leagues'}; "
              f"test seasons {first}+ --")
        if by_tier:
            print(wts.pivot(index="season", columns="tier", values="b_model").round(3).to_string())
        else:
            print(wts.round(3).to_string(index=False))
        rows = []
        for label, win in (("test 2019+", np.ones(len(idx), bool)), ("test RECENT", syear[idx] >= RECENT_FROM)):
            for g in ("all", "main") + TIERS:
                gm = np.ones(len(idx), bool) if g == "all" else (main[idx] if g == "main" else tier[idx] == g)
                msk = win & gm
                if msk.sum() < 500:
                    continue
                d1 = mean_ci(llp[msk] - llm[msk])
                d2 = mean_ci(llp[msk] - llr[msk])
                d3 = mean_ci(brp[msk] - brm[msk])
                rows.append({"window": label, "group": g, "n": int(msk.sum()),
                             "LL_market": llm[msk].mean(), "LL_recal_mkt": llr[msk].mean(), "LL_pool": llp[msk].mean(),
                             "pool_minus_mkt_x1e4": d1[0] * 1e4, "lo": d1[1] * 1e4, "hi": d1[2] * 1e4,
                             "pool_minus_recal_x1e4": d2[0] * 1e4, "lo2": d2[1] * 1e4, "hi2": d2[2] * 1e4,
                             "dBrier_x1e4": d3[0] * 1e4, "blo": d3[1] * 1e4, "bhi": d3[2] * 1e4})
        print(pd.DataFrame(rows).round(4).to_string(index=False))

# ---------------------------------------------------------------- E. linear pool (what the scanner does)
print("\n== E. linear pool p = w * market + (1 - w) * model (the scanner's form; it uses w = 0.75) ==")
WS = [1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7, 0.6, 0.5, 0.25, 0.0]
for mk, dv, P in (("pinn_close", "power", PP), ("avg_pre", "multiplicative", PM), ("avg_pre", "power", PP),
                  ("pinn_pre", "power", PP), ("avg_close", "multiplicative", PM)):
    for label, win in (("RECENT", syear >= RECENT_FROM), ("2019 onwards", syear >= 2019)):
        rows = []
        for g, gm in groups():
            msk = win & gm & OK[mk]
            if msk.sum() < 1500:
                continue
            yy = y[msk]
            r = {"group": g, "n": int(msk.sum())}
            lls, brs = {}, {}
            for w in WS:
                p = w * P[mk][msk] + (1 - w) * M[msk]
                lls[w] = logloss_vec(p, yy)
                brs[w] = brier_vec(p, yy)
            for w in WS:
                r[f"LL@{w:g}"] = lls[w].mean()
            best = min(WS, key=lambda w: lls[w].mean())
            fine = np.arange(0.5, 1.0001, 0.01)
            fl = [logloss_vec(w * P[mk][msk] + (1 - w) * M[msk], yy).mean() for w in fine]
            fb = [brier_vec(w * P[mk][msk] + (1 - w) * M[msk], yy).mean() for w in fine]
            r["best_w_LL"] = float(fine[int(np.argmin(fl))])
            r["best_w_Brier"] = float(fine[int(np.argmin(fb))])
            d = mean_ci(lls[0.75] - lls[1.0])
            b = mean_ci(brs[0.75] - brs[1.0])
            r["LL75_minus_LL100_x1e4"], r["lo"], r["hi"] = d[0] * 1e4, d[1] * 1e4, d[2] * 1e4
            r["Br75_minus_Br100_x1e4"], r["blo"], r["bhi"] = b[0] * 1e4, b[1] * 1e4, b[2] * 1e4
            rows.append(r)
        print(f"-- market = {mk} ({dv} de-vig), {label} --")
        print(pd.DataFrame(rows).round(4).to_string(index=False))

# walk-forward choice of w (fit on earlier seasons, apply to the next), per tier
print("\n-- walk-forward linear weight: w chosen on earlier seasons (min log-loss), per tier --")
fine = np.arange(0.5, 1.0001, 0.025)
for mk, P in (("pinn_close", PP), ("avg_pre", PM)):
    rows = []
    for s in range(2019, int(syear[OK[mk]].max()) + 1):
        r = {"season": s}
        for t in TIERS:
            tr = (tier == t) & OK[mk] & (syear < s) & (syear >= 2012)
            if tr.sum() < 1500:
                continue
            fl = [logloss_vec(w * P[mk][tr] + (1 - w) * M[tr], y[tr]).mean() for w in fine]
            r[t] = float(fine[int(np.argmin(fl))])
        rows.append(r)
    print(f"market = {mk}:")
    print(pd.DataFrame(rows).to_string(index=False))

# ---------------------------------------------------------------- F. over/under 2.5
print("\n== F. over/under 2.5: model vs market (main 16) ==")
ou = {"pinn_close": ["psc_o", "psc_u"], "pinn_pre": ["ps_o", "ps_u"], "avg_pre": ["avg_o", "avg_u"]}
yo = 1 - df.over.to_numpy()
mo = np.column_stack([df.m_o25.to_numpy(), 1 - df.m_o25.to_numpy()])
for mk, c in ou.items():
    ok = valid_odds(df, c, 1.0, 1.15)
    O = np.where(ok[:, None], df[c].to_numpy(dtype=float), 2.0)
    pp = DEVIG["power"](O)
    pm = DEVIG["multiplicative"](O)
    for label, win in (("2019 onwards", syear >= 2019), ("RECENT", syear >= RECENT_FROM)):
        rows = []
        for g in ("main", "top5", "second", "rest_eu"):
            gm = main if g == "main" else tier == g
            msk = win & gm & ok
            yy = yo[msk]
            base = np.bincount(yy, minlength=2) / len(yy)
            th, cov = logpool_fit([np.log(pp[msk]), np.log(mo[msk])], yy)
            se = np.sqrt(np.diag(cov))
            l75 = logloss_vec(0.75 * pm[msk] + 0.25 * mo[msk], yy)
            l100 = logloss_vec(pm[msk], yy)
            d = mean_ci(l75 - l100)
            rows.append({"group": g, "n": int(msk.sum()), "LL_base": -np.log(base[yy]).mean(),
                         "LL_model": logloss_vec(mo[msk], yy).mean(), "LL_market": logloss_vec(pp[msk], yy).mean(),
                         "Br_model": brier_vec(mo[msk], yy).mean() / 2, "Br_market": brier_vec(pp[msk], yy).mean() / 2,
                         "a_market": th[0], "b_model": th[1], "se_b": se[1], "z_b": th[1] / se[1],
                         "LL75_minus_LL100_x1e4": d[0] * 1e4, "lo": d[1] * 1e4, "hi": d[2] * 1e4,
                         "model_over_mean": mo[msk][:, 0].mean(), "mkt_over_mean": pp[msk][:, 0].mean(),
                         "over_obs": (yy == 0).mean()})
        print(f"-- market = {mk}, {label} --")
        print(pd.DataFrame(rows).round(4).to_string(index=False))

# ---------------------------------------------------------------- G. what does model-minus-market disagreement mean?
print("\n== G. when the model disagrees with the market, who is right? ==")
print("Every outcome (home, draw, away) is one observation. diff = model probability minus market fair probability.")
print("resid = observed frequency minus market fair probability (positive: the outcome happens MORE often than the market says).")
bins = [-1, -0.10, -0.06, -0.03, -0.01, 0.01, 0.03, 0.06, 0.10, 1]
for mk in ("pinn_close", "avg_pre"):
    for label, win in (("2012 onwards", syear >= 2012), ("RECENT", syear >= RECENT_FROM)):
        msk = win & OK[mk]
        pm_ = PP[mk][msk]
        diff = (M[msk] - pm_).ravel()
        won = np.eye(3)[y[msk]].ravel()
        mkt = pm_.ravel()
        cl = np.repeat(np.flatnonzero(msk), 3)
        g = pd.DataFrame({"diff": diff, "won": won, "mkt": mkt, "cl": cl, "b": pd.cut(diff, bins)})
        rows = []
        for b, gg in g.groupby("b", observed=True):
            m_, lo, hi, n = mean_ci((gg.won - gg.mkt).to_numpy(), cluster=gg.cl.to_numpy())
            rows.append({"model_minus_market": str(b), "n": n, "mean_diff": gg["diff"].mean(), "market_prob": gg.mkt.mean(),
                         "observed": gg.won.mean(), "resid_pp": m_ * 100, "lo": lo * 100, "hi": hi * 100})
        print(f"-- market = {mk} (power), {label}, n matches = {int(msk.sum()):,} --")
        print(pd.DataFrame(rows).round(4).to_string(index=False))
        # one-number summary: slope of (won - mkt) on diff, clustered by match
        X = diff - diff.mean()
        r = won - mkt
        slope = (X * r).sum() / (X * X).sum()
        e = (r - r.mean() - slope * X) * X
        codes, _ = pd.factorize(cl)
        se = np.sqrt((np.bincount(codes, weights=e) ** 2).sum()) / (X * X).sum()
        print(f"   slope of residual on disagreement: {slope:+.4f} (se {se:.4f}); +1 would mean the model is right, 0 the market, <0 the market did not move far enough")

# is the negative pool weight just curvature in the market's own calibration?
print("\n-- robustness: pool with a quadratic market term (curvature) beside the model --")
for mk in ("pinn_close", "avg_pre"):
    for label, win in (("2012 onwards", syear >= 2012), ("RECENT", syear >= RECENT_FROM)):
        msk = win & OK[mk]
        L = np.log(PP[mk][msk])
        th, cov = logpool_fit([L, L * L, np.log(M[msk])], y[msk])
        se = np.sqrt(np.diag(cov))
        print(f"market = {mk}, {label}: a={th[0]:.4f} (se {se[0]:.4f}), quad={th[1]:+.4f} (se {se[1]:.4f}), "
              f"b_model={th[2]:+.4f} (se {se[2]:.4f}), z={th[2] / se[2]:+.2f}, n={int(msk.sum()):,}")

# ---------------------------------------------------------------- H. sharp book or consensus as the anchor?
print("\n== H. Pinnacle against the market average as the anchor (log-linear pool of the two) ==")
for a_, b_, label0 in (("pinn_pre", "avg_pre", "pre-match"), ("pinn_close", "avg_close", "closing")):
    for label, win in (("2019 onwards", syear >= 2019), ("RECENT", syear >= RECENT_FROM)):
        rows = []
        for g, gm in groups():
            msk = win & gm & OK[a_] & OK[b_]
            if msk.sum() < 1500:
                continue
            yy = y[msk]
            th, cov = logpool_fit([np.log(PP[a_][msk]), np.log(PP[b_][msk])], yy)
            se = np.sqrt(np.diag(cov))
            d = mean_ci(logloss_vec(PP[b_][msk], yy) - logloss_vec(PP[a_][msk], yy))
            rows.append({"group": g, "n": int(msk.sum()), "w_pinnacle": th[0], "se_p": se[0], "w_average": th[1], "se_a": se[1],
                         "LL_pinn": logloss_vec(PP[a_][msk], yy).mean(), "LL_avg": logloss_vec(PP[b_][msk], yy).mean(),
                         "avg_minus_pinn_x1e4": d[0] * 1e4, "lo": d[1] * 1e4, "hi": d[2] * 1e4})
        print(f"-- {label0}, {label} --")
        print(pd.DataFrame(rows).round(4).to_string(index=False))

# does the pre-match price add anything once the close is known? (it should not)
msk = OK["pinn_close"] & OK["pinn_pre"] & (syear >= 2019)
th, cov = logpool_fit([np.log(PP["pinn_close"][msk]), np.log(PP["pinn_pre"][msk])], y[msk])
se = np.sqrt(np.diag(cov))
print(f"\nclose vs pre-match Pinnacle pool, main 16, 2019 onwards: close {th[0]:.3f} (se {se[0]:.3f}), "
      f"pre-match {th[1]:+.3f} (se {se[1]:.3f}), n={int(msk.sum()):,}")
