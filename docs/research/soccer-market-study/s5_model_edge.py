"""Section 5: does the product's model find bets that win?

  A. the scanner's rule as shipped (75% market consensus + 25% model against the
     best price; value if edge > 1%, or > 2.5% for outcomes under 25%), and the
     same rule at other market weights,
  B. the model alone against several prices, by threshold,
  C. the worldwide extra leagues (closing prices only),
  D. over/under 2.5 and Asian handicap from the model's own score matrix,
  E. the opposite bet (follow the market against the model) and the model as a
     filter on top-down bets,
  F. leagues and cells picked on past seasons, tested on the next (walk-forward),
  G. a count of how many cells look significant against how many chance gives.
Flat one-unit stakes; intervals are cluster-robust by match.
Usage: python s5_model_edge.py DATA.pkl SOFT.pkl"""
import sys
import numpy as np
import pandas as pd
from lib import (DEVIG, RECENT_FROM, ah_ev_from_margin, ah_profit, ah_units, attach_soft, bet_row, load,
                 mean_ci, suspect_2way, suspect_3way, valid_odds)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 60)
pd.set_option("display.max_rows", 400)
df, margin = load(sys.argv[1])
df = attach_soft(df, sys.argv[2])
df["pos"] = np.arange(len(df))
df = df[df.m_h.notna()].copy()
for o in "hda":                                   # pre-match average: Avg from 2019/20, BetBrain average before
    df["avgp_" + o] = df["avg_" + o].where(df["avg_" + o].notna(), df["bbav_" + o])
    df["maxp_" + o] = df["max_" + o].where(df["max_" + o].notna(), df["bbmx_" + o])
main = df[df.tier != "extra"]
PSP, PSC = ["ps_h", "ps_d", "ps_a"], ["psc_h", "psc_d", "psc_a"]
AVG, MAXP, SOFT, B365 = ["avg_h", "avg_d", "avg_a"], ["max_h", "max_d", "max_a"], ["soft_h", "soft_d", "soft_a"], ["b365_h", "b365_d", "b365_a"]
SIDES = np.array(["home", "draw", "away"])
CELLS = []                                        # (label, n, z) for the multiple-testing count


def long3(d, price, model=("m_h", "m_d", "m_a"), anchor=None, anchor_devig="multiplicative", clean_avg=None):
    """One row per outcome: model probability, optional anchor probability, price, result, CLV."""
    O = d[price].to_numpy(dtype=float)
    ok = np.isfinite(O).all(1) & (O > 1).all(1)
    if anchor is not None:
        ok &= valid_odds(d, anchor, 1.0, 1.15)
    x = d[ok]
    O = O[ok]
    M = x[list(model)].to_numpy(dtype=float)
    W = np.eye(3)[x.y.to_numpy()]
    keep = np.ones(O.shape, bool)
    if clean_avg is not None:
        keep = ~suspect_3way(O, x[clean_avg].to_numpy(dtype=float))
    okc = valid_odds(x, PSC, 1.0, 1.12)
    Pc = DEVIG["power"](np.where(okc[:, None], x[PSC].to_numpy(dtype=float), 3.0))
    clv = np.where(okc[:, None], O * Pc - 1, np.nan)
    k = keep.ravel()
    rep = lambda a: np.repeat(a, 3)[k]
    out = {"profit": (W * O - 1).ravel()[k], "won": W.ravel()[k], "odds": O.ravel()[k], "pm": M.ravel()[k],
           "clv": clv.ravel()[k], "cluster": rep(x.index.to_numpy()), "tier": rep(x.tier.to_numpy()),
           "syear": rep(x.syear.to_numpy()), "league": rep(x.league.to_numpy()), "side": np.tile(SIDES, len(x))[k], "n": len(x)}
    if anchor is not None:
        out["pa"] = DEVIG[anchor_devig](x[anchor].to_numpy(dtype=float)).ravel()[k]
    return out


def rows_for(B, base, rules, note_cells=None):
    rows = []
    for lab, sel in rules:
        r = bet_row(lab, base & sel, B["profit"], B["won"], B["odds"], B["cluster"], {"CLV_%": B["clv"] * 100})
        rows.append(r)
        if note_cells and r.get("bets", 0) >= 100:
            CELLS.append((f"{note_cells} | {lab}", r["bets"], r["z"]))
    return pd.DataFrame(rows).round(3).to_string(index=False)


# ============================================================ A. the scanner's rule
print("=" * 20, "A. the scanner's rule as shipped, main 16 leagues", "=" * 20)
print("p = w * market consensus (average price, margin removed proportionally) + (1 - w) * model; bet when p * best price - 1 clears")
print("the scanner's bar (1%, or 2.5% for outcomes under 25%).")
for price_name, price, clean in (("market maximum (cleaned)", MAXP, AVG), ("best named sportsbook", SOFT, None), ("Bet365", B365, None)):
    B = long3(main[main.syear >= 2019], price, anchor=AVG, clean_avg=clean)
    for wl, wm in (("2019 onwards", B["syear"] >= 2019), ("RECENT (2022 onwards)", B["syear"] >= RECENT_FROM)):
        rules = []
        for w in (1.0, 0.9, 0.75, 0.5, 0.0):
            p = w * B["pa"] + (1 - w) * B["pm"]
            edge = p * B["odds"] - 1
            rules.append((f"market weight {w:g}", edge > np.where(p < 0.25, 0.025, 0.01)))
        print(f"\n-- price: {price_name} | {wl} | {len(np.unique(B['cluster'][wm])):,} matches --")
        print(rows_for(B, wm, rules, note_cells=f"A {price_name} {wl}" if wl == "2019 onwards" else None))
    if price_name == "best named sportsbook":
        p = 0.75 * B["pa"] + 0.25 * B["pm"]
        val = (p * B["odds"] - 1) > np.where(p < 0.25, 0.025, 0.01)
        print("\n   scanner rule (weight 0.75) at the best named sportsbook, 2019 onwards, by tier / side / season:")
        rules = [(t, B["tier"] == t) for t in ("top5", "second", "rest_eu")] + [(s, B["side"] == s) for s in SIDES] \
            + [(str(s), B["syear"] == s) for s in sorted(set(B["syear"]))]
        print(rows_for(B, val, rules))
        # of the bets the 0.75 rule flags, how many would the pure consensus rule also flag?
        v1 = (B["pa"] * B["odds"] - 1) > np.where(B["pa"] < 0.25, 0.025, 0.01)
        print(f"   bets flagged at weight 0.75: {int(val.sum()):,}; also flagged at weight 1.0: {int((val & v1).sum()):,}; only because of the model: {int((val & ~v1).sum()):,}")
        print(rows_for(B, np.ones(len(val), bool), [("flagged at 0.75 and at 1.0", val & v1), ("flagged at 0.75 only (the model's doing)", val & ~v1),
                                                    ("flagged at 1.0 only (the model vetoed it)", ~val & v1)]))

# ============================================================ B. the model alone
print("\n" + "=" * 20, "B. the model alone: bet when model probability * price - 1 >= t", "=" * 20)
TB = [0.0, 0.02, 0.05, 0.10, 0.15, 0.20]
for price_name, price, clean, since in (("Pinnacle pre-match", PSP, None, 2012), ("market average pre-match", ["avgp_h", "avgp_d", "avgp_a"], None, 2012),
                                        ("best named sportsbook pre-match", SOFT, None, 2012), ("market maximum pre-match (cleaned)", MAXP, AVG, 2019)):
    B = long3(main[main.syear >= since], price, clean_avg=clean)
    edge = B["pm"] * B["odds"] - 1
    for wl, wm in ((f"{since} onwards", np.ones(len(edge), bool)), ("RECENT (2022 onwards)", B["syear"] >= RECENT_FROM)):
        rules = [("every outcome", np.ones(len(edge), bool))] + [(f"model edge >= {t*100:g}%", edge >= t) for t in TB]
        print(f"\n-- price: {price_name} | {wl} | {len(np.unique(B['cluster'][wm])):,} matches --")
        print(rows_for(B, wm, rules, note_cells=f"B {price_name} {wl}" if "onwards" in wl and "RECENT" not in wl else None))
    if price_name == "best named sportsbook pre-match":
        for t in (0.05,):
            rules = [(tt, B["tier"] == tt) for tt in ("top5", "second", "rest_eu")] + [(s, B["side"] == s) for s in SIDES] \
                + [(f"odds {lo:g}-{hi:g}", (B["odds"] >= lo) & (B["odds"] < hi)) for lo, hi in ((1, 2), (2, 3.5), (3.5, 6), (6, 1000))]
            print(f"\n   model edge >= {t*100:g}% at the best named sportsbook, {since} onwards, by tier / side / odds:")
            print(rows_for(B, edge >= t, rules, note_cells="B soft5 split"))
        BS, ES = B, edge
# Elo-only variant (what the product's own report card scores)
B = long3(main[main.syear >= 2012], SOFT, model=("e_h", "e_d", "e_a"))
edge = B["pm"] * B["odds"] - 1
print("\n-- Elo-only probabilities (the product's report-card model) at the best named sportsbook, 2012 onwards --")
print(rows_for(B, np.ones(len(edge), bool), [(f"model edge >= {t*100:g}%", edge >= t) for t in TB]))

# ============================================================ C. extra leagues
print("\n" + "=" * 20, "C. worldwide extra leagues (closing prices only)", "=" * 20)
ex = df[df.tier == "extra"]
for price_name, price, clean in (("Pinnacle close", PSC, None), ("closing market maximum (cleaned)", ["maxc_h", "maxc_d", "maxc_a"], ["avgc_h", "avgc_d", "avgc_a"]),
                                 ("closing market average", ["avgc_h", "avgc_d", "avgc_a"], None)):
    B = long3(ex[ex.syear >= 2012], price, clean_avg=clean)
    edge = B["pm"] * B["odds"] - 1
    for wl, wm in (("2012 onwards", np.ones(len(edge), bool)), ("RECENT (2022 onwards)", B["syear"] >= RECENT_FROM)):
        rules = [("every outcome", np.ones(len(edge), bool))] + [(f"model edge >= {t*100:g}%", edge >= t) for t in TB]
        print(f"\n-- price: {price_name} | {wl} | {len(np.unique(B['cluster'][wm])):,} matches --")
        print(rows_for(B, wm, rules, note_cells=f"C {price_name}" if wl == "2012 onwards" else None))

# ============================================================ D. totals and handicaps
print("\n" + "=" * 20, "D. over/under 2.5 and Asian handicap from the model's score matrix, main 16, 2019 onwards", "=" * 20)
m19 = main[main.syear >= 2019]
for price_name, price, clean in (("Pinnacle pre-match", ["ps_o", "ps_u"], None), ("Bet365 pre-match", ["b365_o", "b365_u"], None),
                                 ("market maximum pre-match (cleaned)", ["max_o", "max_u"], ["avg_o", "avg_u"])):
    O = m19[price].to_numpy(dtype=float)
    ok = np.isfinite(O).all(1) & (O > 1).all(1)
    x = m19[ok]
    O = O[ok]
    pm = np.column_stack([x.m_o25.to_numpy(), 1 - x.m_o25.to_numpy()])
    W = np.column_stack([x.over.to_numpy(), 1 - x.over.to_numpy()]).astype(float)
    keep = np.ones(O.shape, bool) if clean is None else ~suspect_2way(O, x[clean].to_numpy(dtype=float))
    okc = valid_odds(x, ["psc_o", "psc_u"], 1.0, 1.12)
    Pc = DEVIG["power"](np.where(okc[:, None], x[["psc_o", "psc_u"]].to_numpy(dtype=float), 2.0))
    k = keep.ravel()
    B2 = {"profit": (W * O - 1).ravel()[k], "won": W.ravel()[k], "odds": O.ravel()[k],
          "clv": np.where(okc[:, None], O * Pc - 1, np.nan).ravel()[k], "cluster": np.repeat(x.index.to_numpy(), 2)[k],
          "syear": np.repeat(x.syear.to_numpy(), 2)[k], "tier": np.repeat(x.tier.to_numpy(), 2)[k]}
    edge = (pm * O - 1).ravel()[k]
    side = np.tile(np.array(["over", "under"]), len(x))[k]
    rules = [("every outcome", np.ones(len(edge), bool))] + [(f"model edge >= {t*100:g}%", edge >= t) for t in (0.0, 0.02, 0.05, 0.10)] \
        + [(f"model edge >= 5%, {s}", (edge >= 0.05) & (side == s)) for s in ("over", "under")] \
        + [(f"model edge >= 5%, {t}", (edge >= 0.05) & (B2["tier"] == t)) for t in ("top5", "second", "rest_eu")] \
        + [("model edge >= 5%, RECENT", (edge >= 0.05) & (B2["syear"] >= RECENT_FROM))]
    print(f"\n-- O/U 2.5 at {price_name}: {len(x):,} matches --")
    print(rows_for(B2, np.ones(len(edge), bool), rules, note_cells=f"D OU {price_name}"))
for price_name, price, line, clean, cf, cl in (("Pinnacle pre-match", ["ps_ahh", "ps_aha"], "ah_line", None, ["psc_ahh", "psc_aha"], "ahc_line"),
                                               ("Bet365 pre-match", ["b365_ahh", "b365_aha"], "ah_line", None, ["psc_ahh", "psc_aha"], "ahc_line"),
                                               ("market maximum pre-match (cleaned)", ["max_ahh", "max_aha"], "ah_line", ["avg_ahh", "avg_aha"], ["psc_ahh", "psc_aha"], "ahc_line")):
    O = m19[price].to_numpy(dtype=float)
    ok = np.isfinite(O).all(1) & (O > 1).all(1) & m19[line].notna().to_numpy()
    x = m19[ok]
    O = O[ok]
    ln = x[line].to_numpy(dtype=float)
    evh, eva = ah_ev_from_margin(margin[x.pos.to_numpy()].astype(float), ln, O[:, 0], O[:, 1])
    u = ah_units(x.gd.to_numpy(), ln)
    prof = np.column_stack([ah_profit(u, O[:, 0]), ah_profit(-u, O[:, 1])])
    won = np.column_stack([(u + 1) / 2, (1 - u) / 2])
    keep = np.ones(O.shape, bool) if clean is None else ~suspect_2way(O, x[clean].to_numpy(dtype=float))
    okc = valid_odds(x, cf, 1.0, 1.12) & (ln == x[cl].to_numpy(dtype=float))
    Pc = DEVIG["power"](np.where(okc[:, None], x[cf].to_numpy(dtype=float), 2.0))
    k = keep.ravel()
    B2 = {"profit": prof.ravel()[k], "won": won.ravel()[k], "odds": O.ravel()[k],
          "clv": np.where(okc[:, None], O * Pc - 1, np.nan).ravel()[k], "cluster": np.repeat(x.index.to_numpy(), 2)[k],
          "syear": np.repeat(x.syear.to_numpy(), 2)[k], "tier": np.repeat(x.tier.to_numpy(), 2)[k]}
    edge = np.column_stack([evh, eva]).ravel()[k]
    side = np.tile(np.array(["home", "away"]), len(x))[k]
    rules = [("every outcome", np.ones(len(edge), bool))] + [(f"model EV >= {t*100:g}%", edge >= t) for t in (0.0, 0.02, 0.05, 0.10)] \
        + [(f"model EV >= 5%, {s} side", (edge >= 0.05) & (side == s)) for s in ("home", "away")] \
        + [(f"model EV >= 5%, {t}", (edge >= 0.05) & (B2["tier"] == t)) for t in ("top5", "second", "rest_eu")] \
        + [("model EV >= 5%, RECENT", (edge >= 0.05) & (B2["syear"] >= RECENT_FROM))]
    print(f"\n-- Asian handicap at {price_name}: {len(x):,} matches --")
    print(rows_for(B2, np.ones(len(edge), bool), rules, note_cells=f"D AH {price_name}"))

# ============================================================ E. the opposite bet, and the model as a filter
print("\n" + "=" * 20, "E. follow the market against the model, and the model as a filter", "=" * 20)
for price_name, price, clean in (("best named sportsbook pre-match", SOFT, None), ("market maximum pre-match (cleaned)", MAXP, AVG), ("Pinnacle pre-match", PSP, None)):
    B = long3(main[main.syear >= 2019], price, anchor=PSP, anchor_devig="power", clean_avg=clean)
    gap = B["pa"] - B["pm"]                      # Pinnacle fair probability minus model probability
    rules = [("every outcome", np.ones(len(gap), bool))] + [(f"market above model by >= {g*100:g} pts", gap >= g) for g in (0.03, 0.06, 0.10, 0.15)] \
        + [(f"model above market by >= {g*100:g} pts", -gap >= g) for g in (0.03, 0.06, 0.10)]
    print(f"\n-- {price_name}, 2019 onwards --")
    print(rows_for(B, np.ones(len(gap), bool), rules, note_cells=f"E {price_name}"))
    if clean is None and price_name.startswith("best"):
        Bf, gapf = B, gap
td = (Bf["pa"] * Bf["odds"] - 1)
print("\n-- top-down bets at the best named sportsbook (price beats Pinnacle pre-match no-vig), split by what the model says --")
rules = []
for t in (0.0, 0.02):
    rules += [(f"top-down edge >= {t*100:g}%: all", td >= t), (f"top-down edge >= {t*100:g}%: model agrees (model prob > fair prob)", (td >= t) & (gapf < 0)),
              (f"top-down edge >= {t*100:g}%: model disagrees", (td >= t) & (gapf >= 0)),
              (f"top-down edge >= {t*100:g}%: model edge also >= 5%", (td >= t) & (Bf["pm"] * Bf["odds"] - 1 >= 0.05))]
print(rows_for(Bf, np.ones(len(td), bool), rules))

# ============================================================ F. walk-forward selection of leagues and cells
print("\n" + "=" * 20, "F. leagues and cells chosen on past seasons, tested on the next", "=" * 20)


def walk_select(B, sel, unit_cols, first_test, min_bets=150, label=""):
    """For each test season pick the units (e.g. leagues) whose bets under rule `sel`
    made money over all earlier seasons, then book the next season's bets."""
    unit = np.array(["|".join(t) for t in zip(*[B[c].astype(str) for c in unit_cols])])
    picked = np.zeros(len(unit), bool)
    rest = np.zeros(len(unit), bool)
    n_pick = []
    for s in range(first_test, int(B["syear"].max()) + 1):
        tr = sel & (B["syear"] < s)
        te = sel & (B["syear"] == s)
        g = pd.DataFrame({"u": unit[tr], "p": B["profit"][tr]}).groupby("u").p.agg(["mean", "size"])
        good = set(g.index[(g["mean"] > 0) & (g["size"] >= min_bets)])
        isin = np.isin(unit, list(good)) if good else np.zeros(len(unit), bool)
        picked |= te & isin
        rest |= te & ~isin
        n_pick.append(len(good))
    r1 = bet_row(f"{label}: units that were profitable before", picked, B["profit"], B["won"], B["odds"], B["cluster"], {"CLV_%": B["clv"] * 100})
    r2 = bet_row(f"{label}: all other units", rest, B["profit"], B["won"], B["odds"], B["cluster"], {"CLV_%": B["clv"] * 100})
    r1["units_picked_per_season"] = "/".join(str(k) for k in n_pick)
    return [r1, r2]


rows = []
B = long3(main[main.syear >= 2012], PSP)
e = B["pm"] * B["odds"] - 1
rows += walk_select(B, e >= 0.05, ["league"], 2016, label="main 16, model edge >= 5% at Pinnacle pre-match, by league")
rows += walk_select(B, e >= 0.05, ["league", "side"], 2016, min_bets=100, label="same, by league x side")
rows += walk_select(B, e >= 0.0, ["league"], 2016, label="main 16, model edge >= 0% at Pinnacle pre-match, by league")
B = long3(main[main.syear >= 2012], SOFT)
e = B["pm"] * B["odds"] - 1
rows += walk_select(B, e >= 0.05, ["league"], 2016, label="main 16, model edge >= 5% at best named sportsbook, by league")
B = long3(df[df.syear >= 2012], PSC)
e = B["pm"] * B["odds"] - 1
rows += walk_select(B, e >= 0.05, ["league"], 2016, label="all 32, model edge >= 5% at Pinnacle close, by league")
rows += walk_select(B, e >= 0.05, ["league", "side"], 2016, min_bets=100, label="same, by league x side")
print(pd.DataFrame(rows).round(3).to_string(index=False))

print("\n-- per league: model edge >= 5% at the Pinnacle closing price, all seasons 2012 onwards, and the recent window --")
rows = []
for lg in sorted(set(B["league"])):
    r = bet_row(lg, (e >= 0.05) & (B["league"] == lg), B["profit"], B["won"], B["odds"], B["cluster"])
    r2 = bet_row(lg, (e >= 0.05) & (B["league"] == lg) & (B["syear"] >= RECENT_FROM), B["profit"], B["won"], B["odds"], B["cluster"])
    r["tier"] = B["tier"][B["league"] == lg][0]
    r["recent_bets"], r["recent_ROI_%"], r["recent_z"] = r2.get("bets", 0), r2.get("ROI_%", np.nan), r2.get("z", np.nan)
    rows.append(r)
    CELLS.append((f"F league {lg} close", r["bets"], r["z"]))
pl = pd.DataFrame(rows).sort_values(["tier", "rule"])
print(pl.round(3).to_string(index=False))
print(f"leagues with positive ROI 2012 onwards: {(pl['ROI_%'] > 0).sum()} of {len(pl)}; z > 1.96: {(pl.z > 1.96).sum()}; z < -1.96: {(pl.z < -1.96).sum()}; "
      f"positive in the recent window: {(pl['recent_ROI_%'] > 0).sum()}; positive in BOTH: {((pl['ROI_%'] > 0) & (pl['recent_ROI_%'] > 0)).sum()}")
early = []
for lg in sorted(set(B["league"])):
    a = bet_row(lg, (e >= 0.05) & (B["league"] == lg) & (B["syear"] < RECENT_FROM), B["profit"], B["won"], B["odds"], B["cluster"])
    b = bet_row(lg, (e >= 0.05) & (B["league"] == lg) & (B["syear"] >= RECENT_FROM), B["profit"], B["won"], B["odds"], B["cluster"])
    early.append((a.get("ROI_%", np.nan), b.get("ROI_%", np.nan)))
early = np.array(early)
print(f"correlation across leagues between ROI before 2022 and ROI from 2022: {np.corrcoef(early[:, 0], early[:, 1])[0, 1]:+.2f} "
      f"(a real league effect would repeat; near zero means noise)")

# ============================================================ G. multiple testing
print("\n" + "=" * 20, "G. how many of the cells above look significant?", "=" * 20)
c = pd.DataFrame(CELLS, columns=["cell", "bets", "z"]).dropna()
print(f"cells examined (at least 100 bets): {len(c)}; z > 1.96: {(c.z > 1.96).sum()} (chance alone: {0.025*len(c):.1f}); "
      f"z < -1.96: {(c.z < -1.96).sum()} (chance alone: {0.025*len(c):.1f})")
print("largest positive z:")
print(c.sort_values("z", ascending=False).head(8).round(2).to_string(index=False))
print("largest negative z:")
print(c.sort_values("z").head(8).round(2).to_string(index=False))
