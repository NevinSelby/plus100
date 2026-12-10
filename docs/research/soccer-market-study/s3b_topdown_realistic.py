"""Section 3, part two: the top-down rule on prices a bettor could plausibly take.

s3_topdown.py uses the anonymous market maximum (Max). This script
  A. removes Max prices that are data errors and shows what that changes,
  B. replaces Max with the best price among the NAMED sportsbooks in each file
     (Bet365, bwin, William Hill, ... never Pinnacle or the exchange),
  C. repeats it at the close,
  D. tests the single-book two-way markets (Bet365 over/under 2.5 and Asian
     handicap against Pinnacle no-vig) and the cleaned Max for those markets,
  E. tests the Betfair Exchange as the sharp anchor, because the files stop
     carrying Pinnacle in January 2026.
All pairs are time-consistent (pre-match against pre-match, close against close).
Usage: python s3b_topdown_realistic.py DATA.pkl SOFT.pkl"""
import sys
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, ah_profit, ah_units, attach_soft, bet_row, brier_vec, load,
                 logloss_vec, logpool_fit, mean_ci, suspect_2way, suspect_3way, valid_odds, wls_slope)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_rows", 400)
df, _ = load(sys.argv[1])
df = attach_soft(df, sys.argv[2])
df = df[df.tier != "extra"].reset_index(drop=True)          # pre-match prices exist for the main 16 only
TH = [0.0, 0.01, 0.02, 0.03, 0.05]
BANDS = [(-1, 0.0), (0.0, 0.01), (0.01, 0.02), (0.02, 0.03), (0.03, 0.05), (0.05, 0.10), (0.10, 9)]
H3 = ("h", "d", "a")


def long_1x2(d, price, fair, devig="power", close_fair=("psc_h", "psc_d", "psc_a"), avg=None, drop_suspect=False,
             fair_lo=1.0, fair_hi=1.12):
    """One row per outcome. price/fair are 3 column names each. clv is against the
    Pinnacle closing no-vig (power) where it exists."""
    O = d[list(price)].to_numpy(dtype=float)
    ok = valid_odds(d, fair, fair_lo, fair_hi) & np.isfinite(O).all(1) & (O > 1).all(1)
    x = d[ok]
    O = O[ok]
    P = DEVIG[devig](x[list(fair)].to_numpy(dtype=float))
    W = np.eye(3)[x.y.to_numpy()]
    keep = np.ones(O.shape, bool)
    if drop_suspect:
        keep = ~suspect_3way(O, x[list(avg)].to_numpy(dtype=float))
    okc = valid_odds(x, close_fair, 1.0, 1.12)
    Pc = DEVIG["power"](np.where(okc[:, None], x[list(close_fair)].to_numpy(dtype=float), 3.0))
    clv = np.where(okc[:, None], O * Pc - 1, np.nan)
    k = keep.ravel()
    rep = lambda a: np.repeat(a, 3)[k]
    return {"profit": (W * O - 1).ravel()[k], "won": W.ravel()[k], "odds": O.ravel()[k],
            "edge": (O * P - 1).ravel()[k], "clv": clv.ravel()[k], "cluster": rep(x.index.to_numpy()),
            "tier": rep(x.tier.to_numpy()), "syear": rep(x.syear.to_numpy()), "league": rep(x.league.to_numpy()),
            "side": np.tile(np.array(H3), len(x))[k], "n_matches": len(x), "dropped": int((~keep).sum())}


def table(B, base, thresholds=TH, extra_rows=()):
    rows = [bet_row("every outcome", base, B["profit"], B["won"], B["odds"], B["cluster"],
                    {"claimed_%": B["edge"] * 100, "CLV_%": B["clv"] * 100})]
    for t in thresholds:
        rows.append(bet_row(f"edge >= {t*100:g}%", base & (B["edge"] >= t), B["profit"], B["won"], B["odds"], B["cluster"],
                            {"claimed_%": B["edge"] * 100, "CLV_%": B["clv"] * 100}))
    for lab, m in extra_rows:
        rows.append(bet_row(lab, base & m, B["profit"], B["won"], B["odds"], B["cluster"],
                            {"claimed_%": B["edge"] * 100, "CLV_%": B["clv"] * 100}))
    return pd.DataFrame(rows).round(3).to_string(index=False)


def bands(B, base):
    rows = [bet_row(f"{a*100:g}% to {b*100:g}%", base & (B["edge"] >= a) & (B["edge"] < b), B["profit"], B["won"], B["odds"],
                    B["cluster"], {"claimed_%": B["edge"] * 100, "CLV_%": B["clv"] * 100}) for a, b in BANDS]
    return pd.DataFrame(rows).round(3).to_string(index=False)


MAXP, MAXC = ("max_h", "max_d", "max_a"), ("maxc_h", "maxc_d", "maxc_a")
AVGP, AVGC = ("avg_h", "avg_d", "avg_a"), ("avgc_h", "avgc_d", "avgc_a")
PSP, PSC = ("ps_h", "ps_d", "ps_a"), ("psc_h", "psc_d", "psc_a")
SOFTP, SOFTC = ("soft_h", "soft_d", "soft_a"), ("softc_h", "softc_d", "softc_a")
since19 = df[df.syear >= 2019]

# ============================================================ A. cleaning Max
print("=" * 20, "A. 1X2 pre-match: Max against Pinnacle pre-match no-vig (power), with and without suspect prices", "=" * 20)
for lab, drop in (("raw Max", False), ("Max without suspect prices", True)):
    B = long_1x2(since19, MAXP, PSP, avg=AVGP, drop_suspect=drop)
    print(f"\n-- {lab}: {B['n_matches']:,} matches, {B['dropped']} prices dropped --")
    for wl, wm in (("2019 onwards", B["syear"] >= 2019), ("RECENT (2022 onwards)", B["syear"] >= RECENT_FROM)):
        print(f"[{wl}]")
        print(table(B, wm))
    if drop:
        print("[2019 onwards, by band of claimed edge]")
        print(bands(B, B["syear"] >= 2019))
        BA = B
print("\n-- closing: closing Max against Pinnacle closing no-vig, raw and cleaned, 2019 onwards, main 16 --")
for lab, drop in (("raw", False), ("cleaned", True)):
    B = long_1x2(since19, MAXC, PSC, avg=AVGC, drop_suspect=drop)
    print(f"[{lab}; {B['dropped']} prices dropped]")
    print(table(B, np.ones(len(B["profit"]), bool)))
    if drop:
        print("[by band]")
        print(bands(B, np.ones(len(B["profit"]), bool)))

# ============================================================ B. named sportsbooks, pre-match
print("\n" + "=" * 20, "B. 1X2 pre-match: best NAMED sportsbook against Pinnacle pre-match no-vig (power)", "=" * 20)
B = long_1x2(since19, SOFTP, PSP)
print(f"matches: {B['n_matches']:,}; mean number of named books per match: {since19.soft_n.mean():.2f}")
for wl, wm in (("2019 onwards", B["syear"] >= 2019), ("RECENT (2022 onwards)", B["syear"] >= RECENT_FROM),
               ("2019 to 2023 seasons (five named books)", B["syear"] <= 2023),
               ("2024 season (four named books)", B["syear"] == 2024)):
    print(f"\n[{wl}]")
    print(table(B, wm))
print("\n[2019 onwards, by band of claimed edge]")
print(bands(B, np.ones(len(B["profit"]), bool)))
print("\n[2019 onwards, edge >= 2%, by tier / side / odds range / season]")
rows = []
e2 = B["edge"] >= 0.02
X = {"claimed_%": B["edge"] * 100, "CLV_%": B["clv"] * 100}
for t in ("top5", "second", "rest_eu"):
    rows.append(bet_row(t, e2 & (B["tier"] == t), B["profit"], B["won"], B["odds"], B["cluster"], X))
for s in H3:
    rows.append(bet_row({"h": "home", "d": "draw", "a": "away"}[s], e2 & (B["side"] == s), B["profit"], B["won"], B["odds"], B["cluster"], X))
for lo, hi in ((1, 2), (2, 3.5), (3.5, 6), (6, 1000)):
    rows.append(bet_row(f"odds {lo:g}-{hi:g}", e2 & (B["odds"] >= lo) & (B["odds"] < hi), B["profit"], B["won"], B["odds"], B["cluster"], X))
for s in sorted(set(B["syear"])):
    rows.append(bet_row(str(s), e2 & (B["syear"] == s), B["profit"], B["won"], B["odds"], B["cluster"], X))
print(pd.DataFrame(rows).round(3).to_string(index=False))
rows = [bet_row(lg, e2 & (B["league"] == lg), B["profit"], B["won"], B["odds"], B["cluster"], X) for lg in sorted(set(B["league"]))]
pl = pd.DataFrame(rows)
print("\n[2019 onwards, edge >= 2%, by league]")
print(pl.round(3).to_string(index=False))
print(f"leagues with positive ROI: {(pl['ROI_%'] > 0).sum()} of {len(pl)}; z > 1.96: {(pl.z > 1.96).sum()}; z < -1.96: {(pl.z < -1.96).sum()}")
m = (B["edge"] > -0.05) & (B["edge"] < 0.15)
b, se, a = wls_slope(B["edge"][m], B["profit"][m], B["cluster"][m])
print(f"slope of profit on claimed edge (edge between -5% and 15%): {b:.2f} (se {se:.2f}); 1 = the claimed edge is honest")
okc = np.isfinite(B["clv"]) & m
b, se, a = wls_slope(B["edge"][okc], B["clv"][okc], B["cluster"][okc])
print(f"slope of closing line value on claimed edge: {b:.2f} (se {se:.2f}), intercept {a*100:+.2f}% (how much of a pre-match edge is still there at the close)")
print("which book is the best named price on flagged bets (edge >= 2%, 2019 onwards)?")
ok = valid_odds(since19, PSP, 1.0, 1.12) & np.isfinite(since19[list(SOFTP)].to_numpy(dtype=float)).all(1)
x = since19[ok]
P = DEVIG["power"](x[list(PSP)].to_numpy(dtype=float))
cnt = {}
tot = 0
for j, o in enumerate(H3):
    fl = (x[f"soft_{o}"].to_numpy() * P[:, j] - 1) >= 0.02
    for bk, c in x.loc[fl, f"soft_{o}_book"].value_counts().items():
        cnt[bk] = cnt.get(bk, 0) + int(c)
    tot += int(fl.sum())
print("   " + ", ".join(f"{k} {v/tot*100:.1f}%" for k, v in sorted(cnt.items(), key=lambda kv: -kv[1])) + f"  (n={tot:,})")

# ============================================================ C. named sportsbooks, closing
print("\n" + "=" * 20, "C. 1X2 closing: best NAMED sportsbook closing price against Pinnacle closing no-vig (power)", "=" * 20)
Bc = long_1x2(since19, SOFTC, PSC)
for wl, wm in (("2019 onwards", Bc["syear"] >= 2019), ("RECENT (2022 onwards)", Bc["syear"] >= RECENT_FROM)):
    print(f"\n[{wl}; {len(np.unique(Bc['cluster'][wm])):,} matches]")
    print(table(Bc, wm))
print("[2019 onwards, by band]")
print(bands(Bc, np.ones(len(Bc["profit"]), bool)))

# ============================================================ D. two-way markets
print("\n" + "=" * 20, "D. over/under 2.5 and Asian handicap", "=" * 20)


def long_2way(d, price, fair, kind, line=None, avg=None, drop_suspect=False, close_fair=None, close_line=None, devig="power"):
    O = d[list(price)].to_numpy(dtype=float)
    ok = valid_odds(d, fair, 1.0, 1.12) & np.isfinite(O).all(1) & (O > 1).all(1)
    if kind == "ah":
        ok &= d[line].notna().to_numpy()
    x = d[ok]
    O = O[ok]
    P = DEVIG[devig](x[list(fair)].to_numpy(dtype=float))
    if kind == "ou":
        W = np.column_stack([x.over.to_numpy(), 1 - x.over.to_numpy()]).astype(float)
        prof, won = W * O - 1, W
    else:
        u = ah_units(x.gd.to_numpy(), x[line].to_numpy())
        prof = np.column_stack([ah_profit(u, O[:, 0]), ah_profit(-u, O[:, 1])])
        won = np.column_stack([(u + 1) / 2, (1 - u) / 2])
    keep = np.ones(O.shape, bool)
    if drop_suspect:
        keep = ~suspect_2way(O, x[list(avg)].to_numpy(dtype=float))
    clv = np.full(O.shape, np.nan)
    if close_fair is not None:
        okc = valid_odds(x, close_fair, 1.0, 1.12)
        if kind == "ah":
            okc &= (x[line].to_numpy() == x[close_line].to_numpy())
        Pc = DEVIG["power"](np.where(okc[:, None], x[list(close_fair)].to_numpy(dtype=float), 2.0))
        clv = np.where(okc[:, None], O * Pc - 1, np.nan)
    k = keep.ravel()
    rep = lambda a: np.repeat(a, 2)[k]
    return {"profit": prof.ravel()[k], "won": won.ravel()[k], "odds": O.ravel()[k], "edge": (O * P - 1).ravel()[k],
            "clv": clv.ravel()[k], "cluster": rep(x.index.to_numpy()), "tier": rep(x.tier.to_numpy()),
            "syear": rep(x.syear.to_numpy()), "league": rep(x.league.to_numpy()),
            "side": np.tile(np.array(["a", "b"]), len(x))[k], "n_matches": len(x), "dropped": int((~keep).sum())}


TW = [
    ("O/U 2.5 pre-match: Max (cleaned) against Pinnacle pre-match no-vig", dict(price=("max_o", "max_u"), fair=("ps_o", "ps_u"), kind="ou",
     avg=("avg_o", "avg_u"), drop_suspect=True, close_fair=("psc_o", "psc_u"))),
    ("O/U 2.5 pre-match: Bet365 against Pinnacle pre-match no-vig", dict(price=("b365_o", "b365_u"), fair=("ps_o", "ps_u"), kind="ou",
     close_fair=("psc_o", "psc_u"))),
    ("O/U 2.5 closing: closing Max (cleaned) against Pinnacle closing no-vig", dict(price=("maxc_o", "maxc_u"), fair=("psc_o", "psc_u"), kind="ou",
     avg=("avgc_o", "avgc_u"), drop_suspect=True)),
    ("O/U 2.5 closing: Bet365 close against Pinnacle closing no-vig", dict(price=("b365c_o", "b365c_u"), fair=("psc_o", "psc_u"), kind="ou")),
    ("AH pre-match: Max (cleaned) against Pinnacle pre-match no-vig", dict(price=("max_ahh", "max_aha"), fair=("ps_ahh", "ps_aha"), kind="ah",
     line="ah_line", avg=("avg_ahh", "avg_aha"), drop_suspect=True, close_fair=("psc_ahh", "psc_aha"), close_line="ahc_line")),
    ("AH pre-match: Bet365 against Pinnacle pre-match no-vig", dict(price=("b365_ahh", "b365_aha"), fair=("ps_ahh", "ps_aha"), kind="ah",
     line="ah_line", close_fair=("psc_ahh", "psc_aha"), close_line="ahc_line")),
    ("AH closing: closing Max (cleaned) against Pinnacle closing no-vig", dict(price=("maxc_ahh", "maxc_aha"), fair=("psc_ahh", "psc_aha"), kind="ah",
     line="ahc_line", avg=("avgc_ahh", "avgc_aha"), drop_suspect=True)),
    ("AH closing: Bet365 close against Pinnacle closing no-vig", dict(price=("b365c_ahh", "b365c_aha"), fair=("psc_ahh", "psc_aha"), kind="ah",
     line="ahc_line")),
]
for title, kw in TW:
    B2 = long_2way(since19, **kw)
    print(f"\n-- {title}: {B2['n_matches']:,} matches, {B2['dropped']} prices dropped --")
    for wl, wm in (("2019 onwards", B2["syear"] >= 2019), ("RECENT (2022 onwards)", B2["syear"] >= RECENT_FROM)):
        print(f"[{wl}]")
        print(table(B2, wm))
    print("[2019 onwards, by band]")
    print(bands(B2, np.ones(len(B2["profit"]), bool)))
    if "AH pre-match: Max" in title:
        rows = [bet_row(f"{s} side, edge >= 2%", (B2["edge"] >= 0.02) & (B2["side"] == k), B2["profit"], B2["won"], B2["odds"],
                        B2["cluster"], {"claimed_%": B2["edge"] * 100, "CLV_%": B2["clv"] * 100}) for k, s in (("a", "home"), ("b", "away"))]
        rows += [bet_row(str(s), (B2["edge"] >= 0.02) & (B2["syear"] == s), B2["profit"], B2["won"], B2["odds"], B2["cluster"],
                         {"claimed_%": B2["edge"] * 100, "CLV_%": B2["clv"] * 100}) for s in sorted(set(B2["syear"]))]
        print(pd.DataFrame(rows).round(3).to_string(index=False))

# ============================================================ E. the exchange as the anchor
print("\n" + "=" * 20, "E. Betfair Exchange as the sharp anchor (files carry it from 2024/25; Pinnacle is unreliable from 23 July 2025)", "=" * 20)
BFP, BFC = ("bfe_h", "bfe_d", "bfe_a"), ("bfec_h", "bfec_d", "bfec_a")
x = df[valid_odds(df, BFC, 0.98, 1.06) & valid_odds(df, PSC, 1.0, 1.12)]
yy = x.y.to_numpy()
pb = DEVIG["multiplicative"](x[list(BFC)].to_numpy(dtype=float))
pp = DEVIG["power"](x[list(PSC)].to_numpy(dtype=float))
d = mean_ci(logloss_vec(pb, yy) - logloss_vec(pp, yy))
th, cov = logpool_fit([np.log(pp), np.log(pb)], yy)
se = np.sqrt(np.diag(cov))
print(f"closing accuracy on the same {len(x):,} matches ({x.date.min().date()} to {x.date.max().date()}): "
      f"log-loss Pinnacle close (power) {logloss_vec(pp, yy).mean():.4f}, Betfair Exchange close (normalised) {logloss_vec(pb, yy).mean():.4f}, "
      f"difference {d[0]*1e4:+.1f}e-4 [{d[1]*1e4:+.1f}, {d[2]*1e4:+.1f}]; Brier {brier_vec(pp, yy).mean():.4f} vs {brier_vec(pb, yy).mean():.4f}")
print(f"log-linear pool of the two closes: Pinnacle {th[0]:.2f} (se {se[0]:.2f}), exchange {th[1]:.2f} (se {se[1]:.2f}); "
      f"mean exchange book sum {((1 / x[list(BFC)].to_numpy(dtype=float)).sum(1)).mean():.4f}")
x = df[valid_odds(df, BFP, 0.98, 1.15) & valid_odds(df, PSP, 1.0, 1.12)]
yy = x.y.to_numpy()
pb = DEVIG["multiplicative"](x[list(BFP)].to_numpy(dtype=float))
pp = DEVIG["power"](x[list(PSP)].to_numpy(dtype=float))
d = mean_ci(logloss_vec(pb, yy) - logloss_vec(pp, yy))
print(f"pre-match accuracy on the same {len(x):,} matches: Pinnacle pre-match {logloss_vec(pp, yy).mean():.4f}, exchange pre-match "
      f"{logloss_vec(pb, yy).mean():.4f}, difference {d[0]*1e4:+.1f}e-4 [{d[1]*1e4:+.1f}, {d[2]*1e4:+.1f}]; "
      f"mean exchange pre-match book sum {((1 / x[list(BFP)].to_numpy(dtype=float)).sum(1)).mean():.4f} "
      f"(the pre-match exchange snapshot is taken days ahead, when the exchange is thin)")
for title, price, fair, flo, fhi in (
        ("closing: best named sportsbook close against exchange closing no-vig (normalised)", SOFTC, BFC, 0.98, 1.06),
        ("pre-match: best named sportsbook against exchange pre-match no-vig (normalised)", SOFTP, BFP, 0.98, 1.06)):
    Be = long_1x2(df[df.syear >= 2024], price, fair, devig="multiplicative", fair_lo=flo, fair_hi=fhi)
    print(f"\n-- {title}: {Be['n_matches']:,} matches, seasons 2024/25 to October 2026 --")
    print(table(Be, np.ones(len(Be["profit"]), bool)))
    for s in (2024, 2025, 2026):
        r = bet_row(f"season {s}, edge >= 2%", (Be["edge"] >= 0.02) & (Be["syear"] == s), Be["profit"], Be["won"], Be["odds"], Be["cluster"],
                    {"claimed_%": Be["edge"] * 100})
        print("   ", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in r.items()})
