"""Section 4: closing line value. A bet taken at pre-match price O has
CLV = O * p_close - 1, where p_close is the Pinnacle closing no-vig
probability (power de-vig). What return followed, as a function of CLV?

Also: how noisy results are next to CLV (how many bets each needs), how
much of a pre-match edge survives to the close, and blind returns by side.
Usage: python s4_clv.py DATA.pkl SOFT.pkl"""
import sys
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, ah_profit, ah_units, attach_soft, bet_row, load, mean_ci,
                 suspect_2way, suspect_3way, valid_odds, wls_slope)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
df, _ = load(sys.argv[1])
df = attach_soft(df, sys.argv[2])
main = df[(df.tier != "extra") & (df.syear >= 2019)].reset_index(drop=True)
PSC = ["psc_h", "psc_d", "psc_a"]
CLV_BINS = [(-9, -0.10), (-0.10, -0.06), (-0.06, -0.04), (-0.04, -0.02), (-0.02, 0.0), (0.0, 0.02), (0.02, 0.04),
            (0.04, 0.06), (0.06, 0.10), (0.10, 9)]


def long3(d, price, avg=None):
    """Every outcome of every match with this pre-match price and a Pinnacle close."""
    O = d[price].to_numpy(dtype=float)
    ok = valid_odds(d, PSC, 1.0, 1.12) & np.isfinite(O).all(1) & (O > 1).all(1)
    x = d[ok]
    O = O[ok]
    Pc = DEVIG["power"](x[PSC].to_numpy(dtype=float))
    W = np.eye(3)[x.y.to_numpy()]
    keep = np.ones(O.shape, bool)
    if avg is not None:
        keep = ~suspect_3way(O, x[avg].to_numpy(dtype=float))
    k = keep.ravel()
    rep = lambda a: np.repeat(a, 3)[k]
    return {"profit": (W * O - 1).ravel()[k], "won": W.ravel()[k], "odds": O.ravel()[k], "clv": (O * Pc - 1).ravel()[k],
            "pc": Pc.ravel()[k], "cluster": rep(x.index.to_numpy()), "tier": rep(x.tier.to_numpy()),
            "syear": rep(x.syear.to_numpy()), "side": np.tile(np.array(["home", "draw", "away"]), len(x))[k], "n": len(x)}


def clv_table(B, base):
    rows = []
    for a, b in CLV_BINS:
        m = base & (B["clv"] >= a) & (B["clv"] < b)
        rows.append(bet_row(f"CLV {a*100:g}% to {b*100:g}%" if a > -9 and b < 9 else (f"CLV below {b*100:g}%" if a <= -9 else f"CLV above {a*100:g}%"),
                            m, B["profit"], B["won"], B["odds"], B["cluster"], {"mean_CLV_%": B["clv"] * 100}))
    rows.append(bet_row("all CLV > 0", base & (B["clv"] > 0), B["profit"], B["won"], B["odds"], B["cluster"], {"mean_CLV_%": B["clv"] * 100}))
    rows.append(bet_row("all CLV <= 0", base & (B["clv"] <= 0), B["profit"], B["won"], B["odds"], B["cluster"], {"mean_CLV_%": B["clv"] * 100}))
    return pd.DataFrame(rows).round(3).to_string(index=False)


PRICES = {"Pinnacle pre-match": (["ps_h", "ps_d", "ps_a"], None),
          "market average pre-match": (["avg_h", "avg_d", "avg_a"], None),
          "Bet365 pre-match": (["b365_h", "b365_d", "b365_a"], None),
          "best named sportsbook pre-match": (["soft_h", "soft_d", "soft_a"], None),
          "market maximum pre-match (cleaned)": (["max_h", "max_d", "max_a"], ["avg_h", "avg_d", "avg_a"])}
print("=" * 20, "A. 1X2: return by closing line value, main 16 leagues, 2019/20 to 2024/25", "=" * 20)
summary = []
for name, (cols, avg) in PRICES.items():
    B = long3(main, cols, avg)
    allm = np.ones(len(B["profit"]), bool)
    print(f"\n-- price taken: {name}; {B['n']:,} matches, {len(B['profit']):,} outcomes --")
    print(clv_table(B, allm))
    m = (B["clv"] > -0.15) & (B["clv"] < 0.15)
    b, se, a = wls_slope(B["clv"][m], B["profit"][m], B["cluster"][m])
    rec = B["syear"] >= RECENT_FROM
    b2, se2, a2 = wls_slope(B["clv"][m & rec], B["profit"][m & rec], B["cluster"][m & rec])
    print(f"   slope of profit on CLV (|CLV| < 15%): {b:.2f} (se {se:.2f}), intercept {a*100:+.2f}%   "
          f"| RECENT only: {b2:.2f} (se {se2:.2f}), intercept {a2*100:+.2f}%")
    summary.append({"price": name, "outcomes": len(B["profit"]), "mean_CLV_%": B["clv"].mean() * 100, "sd_CLV_%": B["clv"].std() * 100,
                    "share_CLV>0_%": (B["clv"] > 0).mean() * 100, "ROI_all_%": B["profit"].mean() * 100,
                    "sd_profit": B["profit"].std(), "slope": b, "se": se, "intercept_%": a * 100})
print("\n-- summary: every outcome at each pre-match price --")
print(pd.DataFrame(summary).round(3).to_string(index=False))

# ---------------------------------------------------------------- by tier, side
B = long3(main, PRICES["best named sportsbook pre-match"][0])
print("\n-- best named sportsbook pre-match: bets with CLV > 0 and CLV > 2%, by tier, side and season --")
rows = []
for lab, m in ([(t, B["tier"] == t) for t in ("top5", "second", "rest_eu")] + [(s, B["side"] == s) for s in ("home", "draw", "away")]
               + [(str(s), B["syear"] == s) for s in sorted(set(B["syear"]))]):
    r1 = bet_row(f"{lab}: CLV > 0", m & (B["clv"] > 0), B["profit"], B["won"], B["odds"], B["cluster"], {"mean_CLV_%": B["clv"] * 100})
    r2 = bet_row(f"{lab}: CLV > 2%", m & (B["clv"] > 0.02), B["profit"], B["won"], B["odds"], B["cluster"], {"mean_CLV_%": B["clv"] * 100})
    rows += [r1, r2]
print(pd.DataFrame(rows).round(3).to_string(index=False))

# ---------------------------------------------------------------- B. noise
print("\n" + "=" * 20, "B. how many bets does it take? results against CLV as evidence", "=" * 20)
B = long3(main, PRICES["best named sportsbook pre-match"][0])
for lab, m in (("all outcomes", np.ones(len(B["profit"]), bool)), ("odds below 2.5", B["odds"] < 2.5), ("odds 2.5 to 5", (B["odds"] >= 2.5) & (B["odds"] < 5)),
               ("odds 5 and above", B["odds"] >= 5)):
    sd_p, sd_c = B["profit"][m].std(), B["clv"][m].std()
    need = lambda sd, edge: int(np.ceil((1.96 * sd / edge) ** 2))
    print(f"{lab:18s} mean odds {B['odds'][m].mean():5.2f}  sd of one bet's return {sd_p:.2f} units  sd of one bet's CLV {sd_c*100:.1f}%  "
          f"bets for a 95% interval of +/-2% on ROI from results: {need(sd_p, 0.02):,}; +/-1% on mean CLV: {need(sd_c, 0.01):,}")

# ---------------------------------------------------------------- C. what the line move means
print("\n" + "=" * 20, "C. the pre-match to close move at Pinnacle", "=" * 20)
ok = valid_odds(main, PSC, 1.0, 1.12) & valid_odds(main, ["ps_h", "ps_d", "ps_a"], 1.0, 1.12)
x = main[ok]
Pp = DEVIG["power"](x[["ps_h", "ps_d", "ps_a"]].to_numpy(dtype=float))
Pc = DEVIG["power"](x[PSC].to_numpy(dtype=float))
mv = (Pc - Pp).ravel()
won = np.eye(3)[x.y.to_numpy()].ravel()
cl = np.repeat(x.index.to_numpy(), 3)
print(f"matches {len(x):,}; mean absolute move in fair probability {np.abs(mv).mean()*100:.2f} points; "
      f"90th percentile {np.quantile(np.abs(mv), 0.9)*100:.2f}; share of outcomes that moved more than 2 points {np.mean(np.abs(mv) > 0.02)*100:.1f}%")
b, se, a = wls_slope(mv, won - Pp.ravel(), cl)
print(f"slope of (result - pre-match fair probability) on the move: {b:.2f} (se {se:.2f}); 1 = the whole move is information, 0 = noise")
rows = []
for a_, b_ in ((-1, -0.04), (-0.04, -0.02), (-0.02, -0.01), (-0.01, 0.01), (0.01, 0.02), (0.02, 0.04), (0.04, 1)):
    m = (mv >= a_) & (mv < b_)
    r, lo, hi, n = mean_ci((won - Pp.ravel())[m], cl[m])
    rows.append({"move_in_fair_prob": f"{a_*100:g} to {b_*100:g} pts", "n": n, "mean_move_pts": mv[m].mean() * 100,
                 "result_minus_prematch_fair_pts": r * 100, "lo": lo * 100, "hi": hi * 100})
print(pd.DataFrame(rows).round(3).to_string(index=False))

# ---------------------------------------------------------------- D. two-way markets
print("\n" + "=" * 20, "D. over/under 2.5 and Asian handicap: return by CLV (Pinnacle pre-match price taken)", "=" * 20)


def long2(d, price, close, kind, line=None, close_line=None):
    O = d[price].to_numpy(dtype=float)
    ok = valid_odds(d, close, 1.0, 1.12) & np.isfinite(O).all(1) & (O > 1).all(1)
    if kind == "ah":
        ok &= d[line].notna().to_numpy() & (d[line].to_numpy() == d[close_line].to_numpy())
    x = d[ok]
    O = O[ok]
    Pc = DEVIG["power"](x[close].to_numpy(dtype=float))
    if kind == "ou":
        W = np.column_stack([x.over.to_numpy(), 1 - x.over.to_numpy()]).astype(float)
        prof, won_ = W * O - 1, W
    else:
        u = ah_units(x.gd.to_numpy(), x[line].to_numpy())
        prof = np.column_stack([ah_profit(u, O[:, 0]), ah_profit(-u, O[:, 1])])
        won_ = np.column_stack([(u + 1) / 2, (1 - u) / 2])
    return {"profit": prof.ravel(), "won": won_.ravel(), "odds": O.ravel(), "clv": (O * Pc - 1).ravel(),
            "cluster": np.repeat(x.index.to_numpy(), 2), "syear": np.repeat(x.syear.to_numpy(), 2), "n": len(x)}


for title, kw in (("O/U 2.5 at the Pinnacle pre-match price", dict(price=["ps_o", "ps_u"], close=["psc_o", "psc_u"], kind="ou")),
                  ("O/U 2.5 at the Bet365 pre-match price", dict(price=["b365_o", "b365_u"], close=["psc_o", "psc_u"], kind="ou")),
                  ("Asian handicap at the Pinnacle pre-match price (matches where the line did not move)",
                   dict(price=["ps_ahh", "ps_aha"], close=["psc_ahh", "psc_aha"], kind="ah", line="ah_line", close_line="ahc_line")),
                  ("Asian handicap at the Bet365 pre-match price (line did not move)",
                   dict(price=["b365_ahh", "b365_aha"], close=["psc_ahh", "psc_aha"], kind="ah", line="ah_line", close_line="ahc_line"))):
    B2 = long2(main, **kw)
    print(f"\n-- {title}: {B2['n']:,} matches --")
    print(clv_table(B2, np.ones(len(B2["profit"]), bool)))
    m = np.abs(B2["clv"]) < 0.15
    b, se, a = wls_slope(B2["clv"][m], B2["profit"][m], B2["cluster"][m])
    print(f"   slope of profit on CLV: {b:.2f} (se {se:.2f}), intercept {a*100:+.2f}%; sd of CLV {B2['clv'].std()*100:.1f}%, sd of one bet's return {B2['profit'].std():.2f}")
mvd = main[main.ah_line.notna() & main.ahc_line.notna()]
print(f"\nAsian handicap line moved between the pre-match snapshot and the close in {np.mean(mvd.ah_line != mvd.ahc_line)*100:.1f}% of {len(mvd):,} matches")

# ---------------------------------------------------------------- E. blind returns by side
print("\n" + "=" * 20, "E. blind returns by side (no selection), main 16, 2019 onwards and RECENT", "=" * 20)
rows = []
for name, cols in (("Pinnacle close", PSC), ("Pinnacle pre-match", ["ps_h", "ps_d", "ps_a"]), ("best named sportsbook pre-match", ["soft_h", "soft_d", "soft_a"]),
                   ("market maximum pre-match", ["max_h", "max_d", "max_a"]), ("market average pre-match", ["avg_h", "avg_d", "avg_a"])):
    for wl, d in (("2019 onwards", main), ("RECENT", main[main.syear >= RECENT_FROM])):
        O = d[cols].to_numpy(dtype=float)
        ok = np.isfinite(O).all(1) & (O > 1).all(1) & valid_odds(d, PSC, 1.0, 1.12)
        O = O[ok]
        W = np.eye(3)[d.y.to_numpy()[ok]]
        r = {"price": name, "window": wl, "matches": int(ok.sum())}
        for j, s in enumerate(("home", "draw", "away")):
            m_, lo, hi, _ = mean_ci(W[:, j] * O[:, j] - 1)
            r[f"{s}_ROI_%"] = m_ * 100
            r[f"{s}_lo"] = lo * 100
            r[f"{s}_hi"] = hi * 100
        rows.append(r)
print(pd.DataFrame(rows).round(2).to_string(index=False))
# all leagues at the Pinnacle close, long history
allc = df[valid_odds(df, PSC, 1.0, 1.12)]
for wl, d in (("all 32 leagues, 2012 onwards", allc), ("all 32 leagues, RECENT", allc[allc.syear >= RECENT_FROM])):
    O = d[PSC].to_numpy(dtype=float)
    W = np.eye(3)[d.y.to_numpy()]
    out = []
    for j, s in enumerate(("home", "draw", "away")):
        m_, lo, hi, _ = mean_ci(W[:, j] * O[:, j] - 1)
        out.append(f"{s} {m_*100:+.2f}% [{lo*100:+.2f}, {hi*100:+.2f}]")
    print(f"blind at the Pinnacle close, {wl} ({len(d):,} matches): " + "; ".join(out))
