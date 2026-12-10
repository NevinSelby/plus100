"""Tennis market measurements from tennis-data.co.uk style files (one row per match, with
B365W/B365L, PSW/PSL (Pinnacle), MaxW/MaxL, AvgW/AvgL closing-ish odds).

Usage: python tennis_market.py /path/to/folder   (files named like 2023m.csv = ATP, 2023f.csv = WTA)
Retired / walkover matches are excluded from the return calculations (books void or settle them
differently; see the rules section of the report).
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

folder = sys.argv[1]
fr = []
for f in sorted(glob.glob(os.path.join(folder, "20*[mf].csv"))):
    d = pd.read_csv(f, encoding="latin-1", low_memory=False)
    d["tour"] = "ATP" if f.endswith("m.csv") else "WTA"
    d["year"] = int(os.path.basename(f)[:4])
    fr.append(d)
A = pd.concat(fr, ignore_index=True, sort=False)
for c in ("B365W", "B365L", "PSW", "PSL", "MaxW", "MaxL", "AvgW", "AvgL", "WRank", "LRank"):
    A[c] = pd.to_numeric(A[c], errors="coerce")
print(f"matches: {len(A):,}  years {A.year.min()}-{A.year.max()}  by tour: {A.tour.value_counts().to_dict()}")
print("  comment field:", A.Comment.value_counts().head(5).to_dict())
done = A[A.Comment.astype(str).str.strip().str.lower() == "completed"].copy()


def se_ret(r):
    return r.std(ddof=1) / np.sqrt(len(r))


def two_sided(d, w, l):
    """Stack winner and loser rows: odds, the opponent's odds, win flag."""
    k = d.dropna(subset=[w, l])
    k = k[(k[w] > 1) & (k[l] > 1)]
    a = pd.DataFrame({"odds": k[w].to_numpy(), "other": k[l].to_numpy(), "win": 1, "tour": k.tour.to_numpy(), "bo": k["Best of"].to_numpy(), "series": k.get("Series", pd.Series(index=k.index, dtype=object)).to_numpy()})
    b = pd.DataFrame({"odds": k[l].to_numpy(), "other": k[w].to_numpy(), "win": 0, "tour": k.tour.to_numpy(), "bo": k["Best of"].to_numpy(), "series": k.get("Series", pd.Series(index=k.index, dtype=object)).to_numpy()})
    r = pd.concat([a, b], ignore_index=True)
    r["ret"] = r.win * r.odds - 1
    r["q"] = 1 / r.odds
    r["over"] = 1 / r.odds + 1 / r.other - 1
    r["p_mult"] = r.q / (1 + r.over)
    return r, len(k)


def power_two(q1, q2, iters=60):
    lo = np.ones(len(q1)); hi = np.full(len(q1), 3.0)
    for _ in range(iters):
        mid = (lo + hi) / 2
        s = q1 ** mid + q2 ** mid
        hi = np.where(s < 1, mid, hi)
        lo = np.where(s >= 1, mid, lo)
    k = (lo + hi) / 2
    return q1 ** k, q2 ** k


print("\n=== 1. OVERROUND BY BOOK (completed matches) ===")
for lab, w, l in (("Pinnacle", "PSW", "PSL"), ("Bet365", "B365W", "B365L"), ("market average", "AvgW", "AvgL"), ("best price", "MaxW", "MaxL")):
    r, n = two_sided(done, w, l)
    print(f"  {lab:15s} n={n:>6,}  mean overround {100*r.over.mean():5.2f}%  ATP {100*r[r.tour=='ATP'].over.mean():5.2f}%  WTA {100*r[r.tour=='WTA'].over.mean():5.2f}%  blind return {100*r.ret.mean():+.2f}%")

print("\n=== 2. FAVOURITE-LONGSHOT BIAS: return per unit by quoted odds ===")
for lab, w, l in (("Pinnacle", "PSW", "PSL"), ("Bet365", "B365W", "B365L"), ("best price", "MaxW", "MaxL")):
    r, n = two_sided(done, w, l)
    print(f"  {lab} (n matches={n:,})")
    for lo, hi in ((1.0, 1.2), (1.2, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, 1000)):
        s = r[(r.odds >= lo) & (r.odds < hi)]
        if len(s) < 50:
            continue
        print(f"    odds {lo:>4}-{hi:<6} n={len(s):>6,}  win {100*s.win.mean():5.1f}%  multiplicative no-vig said {100*s.p_mult.mean():5.1f}%  return {100*s.ret.mean():+6.2f}% (se {100*se_ret(s.ret):.2f})")

print("\n=== 3. DE-VIG ON A TWO-WAY MARKET: multiplicative vs power (Pinnacle) ===")
k = done.dropna(subset=["PSW", "PSL"])
k = k[(k.PSW > 1) & (k.PSL > 1)]
qw, ql = 1 / k.PSW.to_numpy(), 1 / k.PSL.to_numpy()
pm = qw / (qw + ql)
pw, pl = power_two(qw, ql)
print(f"  n={len(k):,}  log loss multiplicative {-np.log(pm).mean():.5f}  power {-np.log(pw).mean():.5f}")
fav_m = np.maximum(pm, 1 - pm); fav_p = np.maximum(pw, pl)
for lo, hi in ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0)):
    s = (fav_m >= lo) & (fav_m < hi)
    fav_won = (pm >= 0.5)[s]
    print(f"  favourite priced {lo:.0%}-{hi:.0%} (multiplicative): multiplicative {100*fav_m[s].mean():.1f}%  power {100*fav_p[s].mean():.1f}%  actual {100*fav_won.mean():.1f}%  n={int(s.sum()):,}")

print("\n=== 4. TOP-DOWN: Pinnacle no-vig (power) as truth ===")
k = done.dropna(subset=["PSW", "PSL", "B365W", "B365L", "MaxW", "MaxL"])
k = k[(k.PSW > 1) & (k.PSL > 1) & (k.B365W > 1) & (k.B365L > 1)]
pw, pl = power_two(1 / k.PSW.to_numpy(), 1 / k.PSL.to_numpy())
for lab, w, l in (("Bet365", "B365W", "B365L"), ("best price across books", "MaxW", "MaxL")):
    ev = np.concatenate([k[w].to_numpy() * pw - 1, k[l].to_numpy() * pl - 1])
    ret = np.concatenate([k[w].to_numpy() - 1, np.full(len(k), -1.0)])
    odds = np.concatenate([k[w].to_numpy(), k[l].to_numpy()])
    print(f"  bet at {lab}: matches={len(k):,}")
    for thr in (0.0, 0.01, 0.02, 0.03, 0.05):
        s = (ev >= thr) & (odds <= 5)
        if s.sum() < 30:
            continue
        print(f"    edge >= {100*thr:.0f}% (odds <= 5): bets={int(s.sum()):>6,} ({s.sum()/len(k):.2f}/match)  expected {100*ev[s].mean():+.2f}%  realised {100*ret[s].mean():+.2f}% (se {100*ret[s].std(ddof=1)/np.sqrt(s.sum()):.2f})  win {100*(ret[s]>0).mean():.1f}%")
print("  note: the 'best price' column includes Pinnacle itself and prices that may not have been available at the same moment.")

print("\n=== 5. LINE SHOPPING ===")
k = done.dropna(subset=["MaxW", "MaxL", "AvgW", "AvgL"])
up = np.concatenate([(k.MaxW / k.AvgW - 1).to_numpy(), (k.MaxL / k.AvgL - 1).to_numpy()])
print(f"  best price vs average price: mean +{100*np.nanmean(up):.2f}%  median +{100*np.nanmedian(up):.2f}%  (n={len(k):,} matches)")

print("\n=== 6. RETIREMENTS BY PRICE (all matches with Pinnacle odds) ===")
k = A.dropna(subset=["PSW", "PSL"]).copy()
k["ret_flag"] = k.Comment.astype(str).str.lower().str.contains("retired")
k["wo"] = k.Comment.astype(str).str.lower().str.contains("walkover")
print(f"  retired {100*k.ret_flag.mean():.2f}%  walkover {100*k.wo.mean():.2f}%  (n={len(k):,})")
r = k[k.ret_flag]
print(f"  in retirements the player who retired was the pre-match favourite {100*(r.PSL < r.PSW).mean():.1f}% of the time (n={len(r):,}); favourites lose {100*(done.dropna(subset=['PSW','PSL']).PSL < done.dropna(subset=['PSW','PSL']).PSW).mean():.1f}% of completed matches")

print("\n=== 7. BEST OF FIVE vs BEST OF THREE (ATP, Pinnacle favourite) ===")
k = done[(done.tour == "ATP")].dropna(subset=["PSW", "PSL"])
for bo in (3, 5):
    s = k[k["Best of"] == bo]
    fav_odds = np.minimum(s.PSW, s.PSL)
    print(f"  best of {bo}: favourite wins {100*(s.PSW < s.PSL).mean():.1f}%  mean favourite price {fav_odds.mean():.2f}  share of favourites under 1.20: {100*(fav_odds<1.2).mean():.0f}%  n={len(s):,}")
