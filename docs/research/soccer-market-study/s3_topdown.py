"""Section 3: the top-down strategy. Bet when the best available price (Max)
beats the fair price implied by Pinnacle's no-vig line by at least t percent.
Pairs are time-consistent: pre-match Max against pre-match Pinnacle, closing
Max against closing Pinnacle. Flat one-unit stakes.
Usage: python s3_topdown.py DATA.pkl"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, TIERS, ah_profit, ah_units, load, mean_ci, valid_odds)

pd.set_option("display.width", 260)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_rows", 400)
df, _ = load(sys.argv[1])
THRESH = [0.0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.075, 0.10]
BANDS = [(-1, 0.0), (0.0, 0.01), (0.01, 0.02), (0.02, 0.03), (0.03, 0.05), (0.05, 0.10), (0.10, 9)]


def summarise(sel, profit, won, odds, edge, clv, cluster, label):
    """One row of the results table for the bets picked by boolean array `sel`."""
    n = int(sel.sum())
    if n == 0:
        return {"rule": label, "bets": 0}
    m, lo, hi, _ = mean_ci(profit[sel], cluster[sel])
    se = (hi - lo) / 3.92
    r = {"rule": label, "bets": n, "matches": int(len(np.unique(cluster[sel]))), "win_rate": won[sel].mean(),
         "avg_odds": odds[sel].mean(), "claimed_edge_%": edge[sel].mean() * 100,
         "ROI_%": m * 100, "lo": lo * 100, "hi": hi * 100, "z": m / se if se > 0 else np.nan}
    if clv is not None:
        c = clv[sel]
        r["CLV_%"] = np.nanmean(c) * 100 if np.isfinite(c).any() else np.nan
        r["beat_close_%"] = np.nanmean(np.where(np.isfinite(c), c > 0, np.nan)) * 100
    return r


def build_1x2(d, price, fair, close_fair, devig):
    """Long arrays (one row per outcome) for a 1X2 selection."""
    ok = valid_odds(d, fair, 1.0, 1.12) & np.isfinite(d[price].to_numpy(dtype=float)).all(1) \
        & (d[price].to_numpy(dtype=float) > 1).all(1)
    x = d[ok]
    P = DEVIG[devig](x[fair].to_numpy(dtype=float))
    O = x[price].to_numpy(dtype=float)
    W = np.eye(3)[x.y.to_numpy()]
    out = {"profit": (W * O - 1).ravel(), "won": W.ravel(), "odds": O.ravel(), "edge": (O * P - 1).ravel(),
           "cluster": np.repeat(x.index.to_numpy(), 3), "side": np.tile(np.array(["home", "draw", "away"]), len(x)),
           "tier": np.repeat(x.tier.to_numpy(), 3), "syear": np.repeat(x.syear.to_numpy(), 3),
           "league": np.repeat(x.league.to_numpy(), 3), "pfair": P.ravel(), "n_matches": len(x)}
    if close_fair is not None:
        okc = valid_odds(x, close_fair, 1.0, 1.12)
        Pc = DEVIG["power"](np.where(okc[:, None], x[close_fair].to_numpy(dtype=float), 3.0))
        clv = np.where(okc[:, None], O * Pc - 1, np.nan)
        out["clv"] = clv.ravel()
    else:
        out["clv"] = None
    return out, x


def build_two_way(d, price, fair, close_fair, devig, kind, line=None, close_line=None):
    """Over/under (kind='ou') or Asian handicap (kind='ah'): one row per side."""
    ok = valid_odds(d, fair, 1.0, 1.12) & np.isfinite(d[price].to_numpy(dtype=float)).all(1) \
        & (d[price].to_numpy(dtype=float) > 1).all(1)
    if kind == "ah":
        ok &= d[line].notna().to_numpy()
    x = d[ok]
    P = DEVIG[devig](x[fair].to_numpy(dtype=float))
    O = x[price].to_numpy(dtype=float)
    if kind == "ou":
        W = np.column_stack([x.over.to_numpy(), 1 - x.over.to_numpy()]).astype(float)
        prof = W * O - 1
        won = W
        sides = np.array(["over", "under"])
    else:
        u = ah_units(x.gd.to_numpy(), x[line].to_numpy())
        prof = np.column_stack([ah_profit(u, O[:, 0]), ah_profit(-u, O[:, 1])])
        won = np.column_stack([(u + 1) / 2, (1 - u) / 2])       # half win = 0.75, push = 0.5, half loss = 0.25
        sides = np.array(["home", "away"])
    out = {"profit": prof.ravel(), "won": won.ravel(), "odds": O.ravel(), "edge": (O * P - 1).ravel(),
           "cluster": np.repeat(x.index.to_numpy(), 2), "side": np.tile(sides, len(x)),
           "tier": np.repeat(x.tier.to_numpy(), 2), "syear": np.repeat(x.syear.to_numpy(), 2),
           "league": np.repeat(x.league.to_numpy(), 2), "pfair": P.ravel(), "n_matches": len(x)}
    if close_fair is not None:
        okc = valid_odds(x, close_fair, 1.0, 1.12)
        if kind == "ah":                                   # CLV only where the line did not move
            okc &= (x[line].to_numpy() == x[close_line].to_numpy())
        Pc = DEVIG["power"](np.where(okc[:, None], x[close_fair].to_numpy(dtype=float), 2.0))
        out["clv"] = np.where(okc[:, None], O * Pc - 1, np.nan).ravel()
    else:
        out["clv"] = None
    return out, x


def report(B, title, windows, by_tier=True, thresholds=THRESH, bands=True):
    for wl, wmask in windows:
        groups = [("all", np.ones(len(B["profit"]), bool))]
        if by_tier:
            groups += [(t, B["tier"] == t) for t in TIERS if (B["tier"] == t).any()]
        for g, gm in groups:
            base = wmask(B) & gm
            if base.sum() < 300:
                continue
            rows = [summarise(base, B["profit"], B["won"], B["odds"], B["edge"], B["clv"], B["cluster"], "every outcome")]
            for t in thresholds:
                rows.append(summarise(base & (B["edge"] >= t), B["profit"], B["won"], B["odds"], B["edge"], B["clv"],
                                      B["cluster"], f"edge >= {t*100:g}%"))
            print(f"\n-- {title} | {wl} | {g} | matches with both prices: {len(np.unique(B['cluster'][base])):,} --")
            print(pd.DataFrame(rows).round(3).to_string(index=False))
            if bands and g == "all":
                rows = [summarise(base & (B["edge"] >= a) & (B["edge"] < b), B["profit"], B["won"], B["odds"], B["edge"],
                                  B["clv"], B["cluster"], f"{a*100:g}% to {b*100:g}%") for a, b in BANDS]
                print("   by band of claimed edge (is the claimed edge honest?):")
                print(pd.DataFrame(rows).round(3).to_string(index=False))


W_ALL = [("2019 onwards", lambda B: B["syear"] >= 2019), ("RECENT (2022 onwards)", lambda B: B["syear"] >= RECENT_FROM)]

# =================================================================== 1X2
print("=" * 30, "1X2, PRE-MATCH: Max against Pinnacle pre-match no-vig (power)", "=" * 30)
B, X = build_1x2(df, ["max_h", "max_d", "max_a"], ["ps_h", "ps_d", "ps_a"], ["psc_h", "psc_d", "psc_a"], "power")
report(B, "1X2 pre-match, power de-vig", W_ALL)
B1 = B

print("\n-- 1X2 pre-match, by side and by odds range, edge >= 2%, 2019 onwards --")
rows = []
for s in ("home", "draw", "away"):
    rows.append(summarise((B["edge"] >= 0.02) & (B["side"] == s), B["profit"], B["won"], B["odds"], B["edge"], B["clv"], B["cluster"], s))
for lo, hi in ((1, 2), (2, 3.5), (3.5, 6), (6, 1000)):
    rows.append(summarise((B["edge"] >= 0.02) & (B["odds"] >= lo) & (B["odds"] < hi), B["profit"], B["won"], B["odds"],
                          B["edge"], B["clv"], B["cluster"], f"odds {lo:g}-{hi:g}"))
print(pd.DataFrame(rows).round(3).to_string(index=False))

print("\n-- 1X2 pre-match, edge >= 2%, by season --")
rows = [summarise((B["edge"] >= 0.02) & (B["syear"] == s), B["profit"], B["won"], B["odds"], B["edge"], B["clv"], B["cluster"], str(s))
        for s in sorted(set(B["syear"]))]
print(pd.DataFrame(rows).round(3).to_string(index=False))
print("\n-- 1X2 pre-match, edge >= 2%, by league, 2019 onwards --")
rows = [dict(summarise((B["edge"] >= 0.02) & (B["league"] == lg), B["profit"], B["won"], B["odds"], B["edge"], B["clv"], B["cluster"], lg))
        for lg in sorted(set(B["league"]))]
pl = pd.DataFrame(rows)
print(pl.round(3).to_string(index=False))
print(f"leagues with positive ROI: {(pl['ROI_%'] > 0).sum()} of {len(pl)}; with z > 1.96: {(pl.z > 1.96).sum()}")

print("\n-- which de-vig method gives the most honest edge? same rule under each method, 2019 onwards, all main leagues --")
for dv in ("multiplicative", "shin", "power", "additive"):
    Bd, _ = build_1x2(df, ["max_h", "max_d", "max_a"], ["ps_h", "ps_d", "ps_a"], ["psc_h", "psc_d", "psc_a"], dv)
    rows = [summarise(Bd["edge"] >= t, Bd["profit"], Bd["won"], Bd["odds"], Bd["edge"], Bd["clv"], Bd["cluster"],
                      f"{dv}: edge >= {t*100:g}%") for t in (0.0, 0.02, 0.05)]
    # slope of profit on claimed edge among bets with a claimed edge between -5% and +15%
    m = (Bd["edge"] > -0.05) & (Bd["edge"] < 0.15)
    Xc = Bd["edge"][m] - Bd["edge"][m].mean()
    slope = (Xc * Bd["profit"][m]).sum() / (Xc * Xc).sum()
    e = (Bd["profit"][m] - Bd["profit"][m].mean() - slope * Xc) * Xc
    codes, _ = pd.factorize(Bd["cluster"][m])
    se = np.sqrt((np.bincount(codes, weights=e) ** 2).sum()) / (Xc * Xc).sum()
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    print(f"   {dv}: realised ROI minus claimed edge, all outcomes with edge in (-5%, 15%): "
          f"{(Bd['profit'][m] - Bd['edge'][m]).mean()*100:+.2f} pp; slope of profit on claimed edge {slope:.2f} (se {se:.2f})")
    for lo_, hi_ in ((1, 2.5), (2.5, 5), (5, 1000)):
        mm = (Bd["edge"] >= 0.02) & (Bd["odds"] >= lo_) & (Bd["odds"] < hi_)
        r = summarise(mm, Bd["profit"], Bd["won"], Bd["odds"], Bd["edge"], Bd["clv"], Bd["cluster"], "")
        print(f"      edge >= 2%, odds {lo_:g}-{hi_:g}: bets {r['bets']}, claimed {r.get('claimed_edge_%', float('nan')):.2f}%, "
              f"ROI {r.get('ROI_%', float('nan')):+.2f}% [{r.get('lo', float('nan')):+.2f}, {r.get('hi', float('nan')):+.2f}]")

print("\n" + "=" * 30, "1X2, CLOSING: closing Max against Pinnacle closing no-vig (power)", "=" * 30)
Bc, Xc_ = build_1x2(df, ["maxc_h", "maxc_d", "maxc_a"], ["psc_h", "psc_d", "psc_a"], None, "power")
report(Bc, "1X2 closing, power de-vig", W_ALL)
print("\n-- 1X2 closing, edge >= 2%, by season (all leagues) --")
rows = [summarise((Bc["edge"] >= 0.02) & (Bc["syear"] == s), Bc["profit"], Bc["won"], Bc["odds"], Bc["edge"], None, Bc["cluster"], str(s))
        for s in sorted(set(Bc["syear"])) if s >= 2012]
print(pd.DataFrame(rows).round(3).to_string(index=False))
print("\n-- 1X2 closing, edge >= 2%, by league, RECENT --")
rows = [summarise((Bc["edge"] >= 0.02) & (Bc["league"] == lg) & (Bc["syear"] >= RECENT_FROM), Bc["profit"], Bc["won"], Bc["odds"],
                  Bc["edge"], None, Bc["cluster"], lg) for lg in sorted(set(Bc["league"]))]
pl = pd.DataFrame(rows)
print(pl.round(3).to_string(index=False))
print(f"leagues with positive ROI: {(pl['ROI_%'] > 0).sum()} of {len(pl)}; with z > 1.96: {(pl.z > 1.96).sum()}")

# =================================================================== over/under 2.5
print("\n" + "=" * 30, "OVER/UNDER 2.5", "=" * 30)
Bo, _ = build_two_way(df, ["max_o", "max_u"], ["ps_o", "ps_u"], ["psc_o", "psc_u"], "power", "ou")
report(Bo, "O/U 2.5 pre-match: Max against Pinnacle pre-match no-vig (power)", W_ALL)
Boc, _ = build_two_way(df, ["maxc_o", "maxc_u"], ["psc_o", "psc_u"], None, "power", "ou")
report(Boc, "O/U 2.5 closing: closing Max against Pinnacle closing no-vig (power)", W_ALL, bands=False)
print("\n-- O/U pre-match, edge >= 2%, by side and season --")
rows = [summarise((Bo["edge"] >= 0.02) & (Bo["side"] == s), Bo["profit"], Bo["won"], Bo["odds"], Bo["edge"], Bo["clv"], Bo["cluster"], s)
        for s in ("over", "under")]
rows += [summarise((Bo["edge"] >= 0.02) & (Bo["syear"] == s), Bo["profit"], Bo["won"], Bo["odds"], Bo["edge"], Bo["clv"], Bo["cluster"], str(s))
         for s in sorted(set(Bo["syear"]))]
print(pd.DataFrame(rows).round(3).to_string(index=False))

# =================================================================== Asian handicap
print("\n" + "=" * 30, "ASIAN HANDICAP", "=" * 30)
Ba, _ = build_two_way(df, ["max_ahh", "max_aha"], ["ps_ahh", "ps_aha"], ["psc_ahh", "psc_aha"], "power", "ah",
                      line="ah_line", close_line="ahc_line")
report(Ba, "AH pre-match: Max against Pinnacle pre-match no-vig (power)", W_ALL)
Bac, _ = build_two_way(df, ["maxc_ahh", "maxc_aha"], ["psc_ahh", "psc_aha"], None, "power", "ah", line="ahc_line")
report(Bac, "AH closing: closing Max against Pinnacle closing no-vig (power)", W_ALL, bands=False)
print("\n-- AH pre-match, edge >= 2%, by side and season --")
rows = [summarise((Ba["edge"] >= 0.02) & (Ba["side"] == s), Ba["profit"], Ba["won"], Ba["odds"], Ba["edge"], Ba["clv"], Ba["cluster"], s)
        for s in ("home", "away")]
rows += [summarise((Ba["edge"] >= 0.02) & (Ba["syear"] == s), Ba["profit"], Ba["won"], Ba["odds"], Ba["edge"], Ba["clv"], Ba["cluster"], str(s))
         for s in sorted(set(Ba["syear"]))]
print(pd.DataFrame(rows).round(3).to_string(index=False))
print("\n-- AH: every home side and every away side at each price, 2019 onwards, by season (the home/away asymmetry) --")
rows = []
for s in sorted(set(Ba["syear"])):
    for side in ("home", "away"):
        m = (Ba["syear"] == s) & (Ba["side"] == side)
        mm, lo, hi, n = mean_ci(Ba["profit"][m])
        rows.append({"season": s, "side": side, "n": n, "ROI_at_Max_%": mm * 100, "lo": lo * 100, "hi": hi * 100})
print(pd.DataFrame(rows).round(2).to_string(index=False))

# =================================================================== were the Max prices obtainable?
print("\n" + "=" * 30, "OBTAINABILITY OF THE MAX PRICE (1X2 pre-match)", "=" * 30)
B = B1
x = X
for s in (0.0, 0.005, 0.01, 0.02, 0.03):
    rows = []
    for t in (0.0, 0.02, 0.05):
        sel = B["edge"] >= t
        prof = B["won"] * B["odds"] * (1 - s) - 1
        m, lo, hi, n = mean_ci(prof[sel], B["cluster"][sel])
        rows.append(f"edge >= {t*100:g}%: ROI {m*100:+.2f}% [{lo*100:+.2f}, {hi*100:+.2f}] (n={n:,})")
    print(f"price haircut {s*100:g}% (you get Max x {1-s:g}): " + " | ".join(rows))

# the same flagged bets settled at other prices
alt = {"Average (pre-match)": ["avg_h", "avg_d", "avg_a"], "Bet365 (pre-match)": ["b365_h", "b365_d", "b365_a"],
       "Pinnacle (pre-match)": ["ps_h", "ps_d", "ps_a"], "Betfair Exchange (pre-match, before commission)": ["bfe_h", "bfe_d", "bfe_a"]}
print("\nthe bets flagged at Max (edge >= 2%, 2019 onwards) settled at other prices:")
for name, cols in alt.items():
    O2 = x[cols].to_numpy(dtype=float).ravel()
    sel = (B["edge"] >= 0.02) & np.isfinite(O2) & (O2 > 1)
    prof = B["won"] * O2 - 1
    m, lo, hi, n = mean_ci(prof[sel], B["cluster"][sel])
    m0, lo0, hi0, _ = mean_ci(B["profit"][sel], B["cluster"][sel])
    print(f"  {name:50s} n={n:6,d}  ROI {m*100:+.2f}% [{lo*100:+.2f}, {hi*100:+.2f}]   (same bets at Max: {m0*100:+.2f}%)"
          f"   mean price shortfall vs Max {np.mean(1 - O2[sel] / B['odds'][sel])*100:.2f}%")

# a rule that needs only one soft book: Bet365 against Pinnacle no-vig
print("\nsingle-book version: bet at Bet365 when its pre-match price beats Pinnacle pre-match no-vig (power):")
Bb, _ = build_1x2(df, ["b365_h", "b365_d", "b365_a"], ["ps_h", "ps_d", "ps_a"], ["psc_h", "psc_d", "psc_a"], "power")
for wl, wm in W_ALL:
    rows = [summarise(wm(Bb), Bb["profit"], Bb["won"], Bb["odds"], Bb["edge"], Bb["clv"], Bb["cluster"], "every outcome")]
    rows += [summarise(wm(Bb) & (Bb["edge"] >= t), Bb["profit"], Bb["won"], Bb["odds"], Bb["edge"], Bb["clv"], Bb["cluster"],
                       f"edge >= {t*100:g}%") for t in (0.0, 0.01, 0.02, 0.03, 0.05)]
    print(f"-- {wl} --")
    print(pd.DataFrame(rows).round(3).to_string(index=False))
print("single-book version at the close: Bet365 closing price against Pinnacle closing no-vig:")
Bbc, _ = build_1x2(df, ["b365c_h", "b365c_d", "b365c_a"], ["psc_h", "psc_d", "psc_a"], None, "power")
rows = [summarise((Bbc["syear"] >= 2019) & (Bbc["edge"] >= t), Bbc["profit"], Bbc["won"], Bbc["odds"], Bbc["edge"], None, Bbc["cluster"],
                  f"edge >= {t*100:g}%") for t in (0.0, 0.01, 0.02, 0.03, 0.05)]
print(pd.DataFrame(rows).round(3).to_string(index=False))

# who quotes the Max? raw files of 2024/25 (full Pinnacle season with the exchange column)
print("\nwho quotes the Max price? raw 1X2 columns, main 16 leagues")
ROOT = Path(__file__).resolve().parents[3]
for season, books in (("2425", ["B365", "BW", "BF", "PS", "WH", "1XB", "BFE"]),
                      ("2526", ["B365", "BFD", "BMGM", "BV", "BW", "CL", "LB", "PS", "BFE"])):
    frames = []
    for f in sorted((ROOT / "data" / "club").glob(f"*_{season}.csv")):
        r = pd.read_csv(f, encoding="utf-8-sig", on_bad_lines="skip", engine="python")
        r.columns = [c.strip() for c in r.columns]
        frames.append(r)
    r = pd.concat(frames, ignore_index=True)
    r = r[r["PSH"].notna() & r["MaxH"].notna()]
    tot = 0
    eq = {b: 0 for b in books}
    none = 0
    flagged = 0
    eq_f = {b: 0 for b in books}
    none_f = 0
    Ops = r[["PSH", "PSD", "PSA"]].apply(pd.to_numeric, errors="coerce").to_numpy()
    okp = np.isfinite(Ops).all(1) & (Ops > 1).all(1)
    Pf = DEVIG["power"](np.where(okp[:, None], Ops, 3.0))
    for j, o in enumerate("HDA"):
        mx = pd.to_numeric(r["Max" + o], errors="coerce").to_numpy()
        edge = np.where(okp, mx * Pf[:, j] - 1, np.nan)
        fl = edge >= 0.02
        anyb = np.zeros(len(r), bool)
        for b in books:
            if b + o not in r.columns:
                continue
            v = pd.to_numeric(r[b + o], errors="coerce").to_numpy()
            e = np.isfinite(v) & (v >= mx - 0.0051)
            eq[b] += int(e.sum())
            eq_f[b] += int((e & fl).sum())
            anyb |= e
        tot += len(r)
        none += int((~anyb).sum())
        flagged += int(fl.sum())
        none_f += int((~anyb & fl).sum())
    print(f"season {season}: {tot:,} prices, {flagged:,} flagged at edge >= 2%")
    print("   share of ALL Max prices matched by each listed book: " + ", ".join(f"{b} {eq[b]/tot*100:.1f}%" for b in books)
          + f"; by none of the listed books {none/tot*100:.1f}%")
    print("   share of FLAGGED Max prices matched by each listed book: " + ", ".join(f"{b} {eq_f[b]/max(flagged,1)*100:.1f}%" for b in books)
          + f"; by none of the listed books {none_f/max(flagged,1)*100:.1f}%")
