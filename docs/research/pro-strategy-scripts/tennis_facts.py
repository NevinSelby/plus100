"""Tennis facts from Sackmann-format match files (atp_matches_YYYY.csv / wta_matches_YYYY.csv).

Usage: python tennis_facts.py /path/to/folder_with_csvs
No odds are in these files: this measures what happens on court (retirements, best-of-five,
surface, fatigue), not whether the market prices it.
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

folder = sys.argv[1]


def load(tour):
    fr = []
    for f in sorted(glob.glob(os.path.join(folder, f"{tour}_matches_20*.csv"))):
        y = int(os.path.basename(f)[-8:-4])
        if y < 2015:
            continue
        d = pd.read_csv(f, low_memory=False)
        d["year"] = y
        fr.append(d)
    d = pd.concat(fr, ignore_index=True)
    d["tour"] = tour
    return d


def rate(k, n):
    return f"{100*k/n:5.2f}% (n={n:,})" if n else "n=0"


for tour in ("atp", "wta"):
    d = load(tour)
    d = d[~d.tourney_level.isin(["D"])]          # drop Davis Cup / team ties
    sc = d.score.fillna("").astype(str)
    d["ret"] = sc.str.contains("RET", case=False)
    d["wo"] = sc.str.contains("W/O", case=False) | sc.str.contains("Walkover", case=False)
    d["defd"] = sc.str.contains("DEF", case=False)
    print(f"\n===== {tour.upper()} tour-level matches 2015-{d.year.max()}: {len(d):,} =====")
    print("  ended by retirement:", rate(int(d.ret.sum()), len(d)), "| walkover:", rate(int(d.wo.sum()), len(d)))
    for lv, name in (("G", "Grand Slams"), ("M", "Masters 1000 / WTA 1000"), ("A", "other ATP tour events"), ("P", "WTA premier"), ("I", "WTA international"), ("F", "tour finals")):
        s = d[d.tourney_level == lv]
        if len(s) > 300:
            print(f"    {name:26s} retirement {rate(int(s.ret.sum()), len(s))}  walkover {rate(int(s.wo.sum()), len(s))}")
    for sf in ("Hard", "Clay", "Grass"):
        s = d[d.surface == sf]
        print(f"    {sf:26s} retirement {rate(int(s.ret.sum()), len(s))}")
    played = d[~d.wo & ~d.ret & ~d.defd].copy()

    # completed first set before retirement? (matters for void rules)
    r = d[d.ret]
    sets_done = r.score.astype(str).str.replace("RET", "", case=False).str.strip().str.split().map(
        lambda parts: sum(1 for p in parts[:-1]) if parts else 0)
    print(f"  of retirements: {100*(sets_done>=1).mean():.0f}% came after at least one full set was completed (n={len(r):,})")

    # ranking favourite win rate, best of 3 vs best of 5, same rank matchup bands
    k = played.dropna(subset=["winner_rank", "loser_rank"])
    k = k[(k.winner_rank > 0) & (k.loser_rank > 0)]
    hi_won = k.winner_rank < k.loser_rank
    ratio = np.log(np.maximum(k.winner_rank, k.loser_rank) / np.minimum(k.winner_rank, k.loser_rank))
    print("  better-ranked player wins (completed matches):")
    for bo in sorted(k.best_of.dropna().unique()):
        s = k.best_of == bo
        if s.sum() < 500:
            continue
        line = f"    best of {int(bo)}: overall {rate(int(hi_won[s].sum()), int(s.sum()))}"
        for lo, hi, lab in ((0, np.log(2), "rank ratio <2"), (np.log(2), np.log(5), "2-5x"), (np.log(5), 99, ">5x")):
            b = s & (ratio >= lo) & (ratio < hi)
            line += f" | {lab}: {rate(int(hi_won[b].sum()), int(b.sum()))}"
        print(line)

    # serve dominance by surface
    st = played.dropna(subset=["w_svpt", "l_svpt", "w_1stWon", "w_2ndWon", "l_1stWon", "l_2ndWon", "w_SvGms", "l_SvGms", "w_bpFaced", "w_bpSaved", "l_bpFaced", "l_bpSaved"])
    print("  serve by surface (both players pooled):")
    for sf in ("Hard", "Clay", "Grass"):
        s = st[st.surface == sf]
        pts = s.w_svpt.sum() + s.l_svpt.sum()
        won = s.w_1stWon.sum() + s.w_2ndWon.sum() + s.l_1stWon.sum() + s.l_2ndWon.sum()
        gms = s.w_SvGms.sum() + s.l_SvGms.sum()
        broken = (s.w_bpFaced - s.w_bpSaved).sum() + (s.l_bpFaced - s.l_bpSaved).sum()
        print(f"    {sf:6s} service points won {100*won/pts:.1f}%   service games held {100*(1-broken/gms):.1f}%   matches {len(s):,}")

    # fatigue: previous match length within the same tournament
    p = played.dropna(subset=["minutes", "winner_rank", "loser_rank"]).sort_values(["tourney_id", "match_num"])
    prev = {}
    rows = []
    order = {"R128": 1, "R64": 2, "R32": 3, "R16": 4, "QF": 5, "SF": 6, "F": 7}
    p = p[p["round"].isin(order)]
    p["ro"] = p["round"].map(order)
    for (tid), grp in p.sort_values(["tourney_id", "ro"]).groupby("tourney_id", sort=False):
        last = {}
        for ro, g2 in grp.groupby("ro", sort=True):
            new = {}
            for w, l, mins, wr, lr in zip(g2.winner_id, g2.loser_id, g2.minutes, g2.winner_rank, g2.loser_rank):
                if w in last and l in last:
                    rows.append((last[w] - last[l], np.log(lr / wr)))
                new[w] = mins
            last = new
    F = pd.DataFrame(rows, columns=["extra_min_winner", "log_rank_adv_winner"])
    # symmetrise: one row per match from the better-ranked player's side
    fav_won = F.log_rank_adv_winner > 0
    x_rank = F.log_rank_adv_winner.abs()
    x_min = np.where(fav_won, F.extra_min_winner, -F.extra_min_winner)     # favourite's extra minutes last round
    X = np.column_stack([np.ones(len(F)), x_rank, x_min / 60.0])
    y = fav_won.astype(float).to_numpy()
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res_ = y - X @ beta
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ X) * res_.var(ddof=3)))
    print(f"  fatigue (linear probability, n={len(F):,} matches where both players' previous-round minutes are known):")
    print(f"    each extra HOUR the better-ranked player spent on court last round changes their win chance by {100*beta[2]:+.2f} points (se {100*se[2]:.2f})")
    big = x_min >= 60
    small = x_min <= -60
    print(f"    favourite played 60+ min longer last round: wins {rate(int(y[big].sum()), int(big.sum()))}; 60+ min shorter: wins {rate(int(y[small].sum()), int(small.sum()))}; "
          f"mean log rank edge {x_rank[big].mean():.2f} vs {x_rank[small].mean():.2f}")
