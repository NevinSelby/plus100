"""Tennis: two checks a model designer needs, on Sackmann-format match files.

1. Is the 'independent points' serve model good enough? If every service point is won with
   the same probability p, a service game is held with probability
       G(p) = p^4 (1 + 4q + 10q^2) + 20 p^3 q^3 * p^2 / (1 - 2pq),   q = 1 - p
   We compare G(p) with the hold rate that actually happened.
2. Does a surface-specific Elo add anything to an all-surface Elo? And does a rating fitted
   mostly on best-of-three matches understate favourites in best-of-five?

Usage: python tennis_models.py /path/to/folder_with_csvs   (atp_matches_YYYY.csv, wta_matches_YYYY.csv)
Needs only pandas + numpy. Ratings use information available before each match only.
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

folder = sys.argv[1]


def load(prefix):
    fs = sorted(glob.glob(os.path.join(folder, f"{prefix}_matches_[12][0-9][0-9][0-9].csv")))
    d = pd.concat([pd.read_csv(f, low_memory=False) for f in fs], ignore_index=True)
    d["date"] = pd.to_datetime(d.tourney_date.astype(str), format="%Y%m%d", errors="coerce")
    d = d.dropna(subset=["date", "winner_id", "loser_id"]).sort_values(["date", "tourney_id", "match_num"]).reset_index(drop=True)
    return d


def G(p):
    q = 1 - p
    return p**4 * (1 + 4 * q + 10 * q * q) + 20 * p**3 * q**3 * p * p / (1 - 2 * p * q)


def hold_check(d, lab):
    print(f"\n=== 1. INDEPENDENT-POINTS SERVE MODEL, {lab} (2015 on, completed matches with serve stats) ===")
    d = d[(d.date.dt.year >= 2015)]
    rows = []
    for s in ("w", "l"):
        x = d[[f"{s}_svpt", f"{s}_1stWon", f"{s}_2ndWon", f"{s}_SvGms", f"{s}_bpSaved", f"{s}_bpFaced", "surface"]].copy()
        x.columns = ["svpt", "w1", "w2", "gms", "bps", "bpf", "surface"]
        rows.append(x)
    x = pd.concat(rows).dropna()
    x = x[(x.gms >= 6) & (x.svpt >= 30)]
    x["p"] = (x.w1 + x.w2) / x.svpt
    x["held"] = x.gms - (x.bpf - x.bps)
    x["pred"] = G(x.p) * x.gms
    print(f"  player-matches: {len(x):,}; service games: {int(x.gms.sum()):,}")
    print(f"  actual hold rate {100*x.held.sum()/x.gms.sum():.2f}%   model G(p) from each player's own point rate {100*x.pred.sum()/x.gms.sum():.2f}%   G(pooled p) {100*G((x.w1.sum()+x.w2.sum())/x.svpt.sum()):.2f}%")
    for lo, hi in ((0.40, 0.55), (0.55, 0.60), (0.60, 0.65), (0.65, 0.70), (0.70, 0.75), (0.75, 0.95)):
        b = x[(x.p >= lo) & (x.p < hi)]
        if len(b) < 200:
            continue
        print(f"    serve points won {lo:.2f}-{hi:.2f}: actual hold {100*b.held.sum()/b.gms.sum():5.1f}%  model {100*b.pred.sum()/b.gms.sum():5.1f}%  (n={len(b):,})")
    print("  one point of serve-points-won is worth about "
          f"{100*(G(0.65)-G(0.64)):.1f} points of hold rate near 64% and {100*(G(0.57)-G(0.56)):.1f} near 56%")


def elo_check(d, lab):
    print(f"\n=== 2. ELO: ALL-SURFACE vs SURFACE-SPECIFIC, {lab} (ratings from {d.date.dt.year.min()}, scored on 2015 on) ===")
    d = d[d.surface.isin(["Hard", "Clay", "Grass"])]
    comp = ~d.score.astype(str).str.contains("W/O|RET|DEF|Def|ABN|Walkover", regex=True, na=False)
    wo = d.score.astype(str).str.contains("W/O|Walkover", regex=True, na=False)       # never played: no rating update
    R, n = {}, {}
    RS, ns = {}, {}
    out = []
    for w, l, surf, yr, ok, skip, bo, wr, lr in zip(d.winner_id, d.loser_id, d.surface, d.date.dt.year, comp, wo, d.best_of, d.winner_rank, d.loser_rank):
        ra, rb = R.get(w, 1500.0), R.get(l, 1500.0)
        sa, sb = RS.get((w, surf), 1500.0), RS.get((l, surf), 1500.0)
        pa = 1 / (1 + 10 ** ((rb - ra) / 400))
        ps = 1 / (1 + 10 ** ((sb - sa) / 400))
        pb = 1 / (1 + 10 ** (((rb + sb) - (ra + sa)) / 800))          # 50/50 blend of the two ratings
        if yr >= 2015 and ok and n.get(w, 0) >= 20 and n.get(l, 0) >= 20:
            out.append((pa, ps, pb, bo, wr, lr))
        if skip:
            continue
        ka, kb = 250 / (n.get(w, 0) + 5) ** 0.4, 250 / (n.get(l, 0) + 5) ** 0.4
        R[w], R[l] = ra + ka * (1 - pa), rb - kb * (1 - pa)
        n[w], n[l] = n.get(w, 0) + 1, n.get(l, 0) + 1
        ksa, ksb = 250 / (ns.get((w, surf), 0) + 5) ** 0.4, 250 / (ns.get((l, surf), 0) + 5) ** 0.4
        RS[(w, surf)], RS[(l, surf)] = sa + ksa * (1 - ps), sb - ksb * (1 - ps)
        ns[(w, surf)], ns[(l, surf)] = ns.get((w, surf), 0) + 1, ns.get((l, surf), 0) + 1
    o = pd.DataFrame(out, columns=["all", "surf", "blend", "bo", "wr", "lr"])
    print(f"  matches scored: {len(o):,} (both players with 20+ earlier matches, completed)")
    for c, name in (("all", "all-surface Elo"), ("surf", "surface-only Elo"), ("blend", "50/50 blend")):
        p = o[c].clip(1e-6, 1 - 1e-6)
        print(f"    {name:<18} log loss {(-np.log(p)).mean():.4f}   picks the winner {100*(p > 0.5).mean():.1f}%")
    rk = o.dropna(subset=["wr", "lr"])
    print(f"    official ranking   picks the winner {100*(rk.wr < rk.lr).mean():.1f}%  (n={len(rk):,})")
    if (o.bo == 5).sum() > 500:
        print("  best of five: does a rating fitted mostly on best-of-three understate the favourite?")
        for bo in (3, 5):
            b = o[o.bo == bo]
            fav_p = np.maximum(b.blend, 1 - b.blend)
            fav_won = (b.blend > 0.5)
            for lo, hi in ((0.5, 0.65), (0.65, 0.8), (0.8, 1.0)):
                m = (fav_p >= lo) & (fav_p < hi)
                print(f"    best of {bo}, favourite rated {lo:.2f}-{hi:.2f}: rating says {100*fav_p[m].mean():.1f}%, actual {100*fav_won[m].mean():.1f}%  (n={int(m.sum()):,})")


for prefix, lab in (("atp", "ATP"), ("wta", "WTA")):
    d = load(prefix)
    hold_check(d, lab)
    elo_check(d, lab)
