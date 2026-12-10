"""Section 7: small follow-ups used in the recommendations.

  A. The cost of the 75/25 blend on the window the scanner's own comment cites
     (fit July 2024 to June 2025, validation July 2025 to January 2026).
  B. The top-down rule with an odds cap, and realised return minus claimed edge
     by odds band (where is the fair price least reliable?).
  C. How often a top-down bet appears (bets per 100 matches).
Usage: python s7_extras.py DATA.pkl SOFT.pkl"""
import sys
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, attach_soft, bet_row, brier_vec, load, logloss_vec, mean_ci,
                 suspect_3way, valid_odds)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
df, _ = load(sys.argv[1])
df = attach_soft(df, sys.argv[2])
df = df[df.m_h.notna()]
PSP, PSC, AVG = ["ps_h", "ps_d", "ps_a"], ["psc_h", "psc_d", "psc_a"], ["avg_h", "avg_d", "avg_a"]

# ============================================================ A
print("=" * 20, "A. cost of the 75/25 blend on the scanner's own windows", "=" * 20)
M = df[["m_h", "m_d", "m_a"]].to_numpy()
y = df.y.to_numpy()
for mk_name, cols, dv in (("the price the product itself stores (oddsH/D/A: Pinnacle pre-match in the main 16, Pinnacle close in the extras, Bet365 when Pinnacle is absent), proportional de-vig", ["oddsH", "oddsD", "oddsA"], "multiplicative"),
                          ("Pinnacle close, power de-vig", PSC, "power"), ("market average pre-match, proportional de-vig", AVG, "multiplicative")):
    ok = valid_odds(df, cols, 1.0, 1.15)
    P = DEVIG[dv](np.where(ok[:, None], df[cols].to_numpy(dtype=float), 3.0))
    for wl, lo, hi in (("fit window Jul 2024 to Jun 2025", "2024-07-01", "2025-07-01"), ("validation window Jul 2025 to Jan 2026", "2025-07-01", "2026-02-01"),
                       ("both", "2024-07-01", "2026-02-01"), ("Jul 2022 to Jan 2026", "2022-07-01", "2026-02-01")):
        m = ok & (df.date >= lo).to_numpy() & (df.date < hi).to_numpy()
        if m.sum() < 500:
            continue
        b100, b75 = brier_vec(P[m], y[m]), brier_vec(0.75 * P[m] + 0.25 * M[m], y[m])
        l100, l75 = logloss_vec(P[m], y[m]), logloss_vec(0.75 * P[m] + 0.25 * M[m], y[m])
        d, dl = mean_ci(b75 - b100), mean_ci(l75 - l100)
        ws = np.arange(0.5, 1.0001, 0.05)
        best = ws[int(np.argmin([brier_vec(w * P[m] + (1 - w) * M[m], y[m]).mean() for w in ws]))]
        print(f"{mk_name} | {wl}: n={int(m.sum()):,}  Brier market {b100.mean():.4f}, 75/25 {b75.mean():.4f}, cost {d[0]*1e4:+.1f}e-4 [{d[1]*1e4:+.1f}, {d[2]*1e4:+.1f}]"
              f"  log-loss cost {dl[0]*1e4:+.1f}e-4 [{dl[1]*1e4:+.1f}, {dl[2]*1e4:+.1f}]  best weight on a 0.05 grid {best:.2f}")

# ============================================================ B
print("\n" + "=" * 20, "B. top-down rule with an odds cap; realised minus claimed by odds band", "=" * 20)
main = df[(df.tier != "extra") & (df.syear >= 2019)]
for price_name, price, clean in (("best named sportsbook", ["soft_h", "soft_d", "soft_a"], False), ("market maximum (cleaned)", ["max_h", "max_d", "max_a"], True)):
    O = main[price].to_numpy(dtype=float)
    ok = valid_odds(main, PSP, 1.0, 1.12) & np.isfinite(O).all(1) & (O > 1).all(1)
    x = main[ok]
    O = O[ok]
    W = np.eye(3)[x.y.to_numpy()]
    keep = ~suspect_3way(O, x[AVG].to_numpy(dtype=float)) if clean else np.ones(O.shape, bool)
    okc = valid_odds(x, PSC, 1.0, 1.12)
    Pc = DEVIG["power"](np.where(okc[:, None], x[PSC].to_numpy(dtype=float), 3.0))
    k = keep.ravel()
    prof, won, odds = (W * O - 1).ravel()[k], W.ravel()[k], O.ravel()[k]
    clv = np.where(okc[:, None], O * Pc - 1, np.nan).ravel()[k]
    cl = np.repeat(x.index.to_numpy(), 3)[k]
    rec = np.repeat(x.syear.to_numpy(), 3)[k] >= RECENT_FROM
    P = DEVIG["power"](x[PSP].to_numpy(dtype=float)).ravel()[k]
    edge = P * odds - 1
    X = {"claimed_%": edge * 100, "CLV_%": clv * 100}
    rows = []
    for t in (0.0, 0.01, 0.02, 0.03):
        for cap_name, cap in (("any odds", 1e9), ("odds <= 4", 4.0), ("odds <= 3", 3.0)):
            for hi_name, hi in (("", 9.0), (", edge < 10%", 0.10)):
                if hi_name and cap_name != "odds <= 4":
                    continue
                r = bet_row(f"edge >= {t*100:g}%, {cap_name}{hi_name}", (edge >= t) & (edge < hi) & (odds <= cap), prof, won, odds, cl, X)
                r2 = bet_row("", (edge >= t) & (edge < hi) & (odds <= cap) & rec, prof, won, odds, cl)
                r["RECENT_bets"], r["RECENT_ROI_%"], r["RECENT_lo"], r["RECENT_hi"] = r2.get("bets", 0), r2.get("ROI_%"), r2.get("lo"), r2.get("hi")
                rows.append(r)
    print(f"\n-- {price_name} against Pinnacle pre-match no-vig (power), 2019 onwards: {len(x):,} matches ({len(x)/1:.0f}) --")
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    rows = []
    for lo, hi in ((1, 1.5), (1.5, 2), (2, 2.5), (2.5, 3), (3, 4), (4, 5), (5, 7), (7, 10), (10, 1000)):
        m = (odds >= lo) & (odds < hi)
        d = mean_ci((prof - edge)[m], cl[m])
        m2 = m & (edge >= 0)
        d2 = mean_ci((prof - edge)[m2], cl[m2]) if m2.sum() > 30 else (np.nan, np.nan, np.nan, 0)
        rows.append({"odds": f"{lo:g}-{hi:g}", "outcomes": int(m.sum()), "mean_claimed_%": edge[m].mean() * 100, "realised_%": prof[m].mean() * 100,
                     "realised_minus_claimed_pp": d[0] * 100, "lo": d[1] * 100, "hi": d[2] * 100,
                     "flagged(edge>=0)": int(m2.sum()), "flagged_realised_minus_claimed_pp": d2[0] * 100, "f_lo": d2[1] * 100, "f_hi": d2[2] * 100})
    print("   realised return minus claimed edge, every outcome, by odds band:")
    print(pd.DataFrame(rows).round(2).to_string(index=False))
    # C. frequency
    nm = len(x)
    for t in (0.0, 0.02):
        for cap in (1e9, 4.0):
            s = (edge >= t) & (edge < 0.10) & (odds <= cap)
            print(f"   frequency: edge >= {t*100:g}% (below 10%){', odds <= 4' if cap < 100 else ''}: {int(s.sum()):,} bets on {nm:,} matches = "
                  f"{s.sum()/nm*100:.1f} per 100 matches; matches with at least one: {len(np.unique(cl[s]))/nm*100:.1f}%")
