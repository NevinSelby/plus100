"""NFL measurements from the nflverse games file (closing spread/total, scores, rest, wind).

Source: https://github.com/nflverse/nfldata/raw/master/data/games.csv  (about 2.2 MB)
Usage:  python nfl_market.py /path/to/games.csv
In this file spread_line > 0 means the HOME team is favoured by that many points and
result = home score - away score, so the home side covers when result > spread_line.
"""
import sys

import numpy as np
import pandas as pd

g = pd.read_csv(sys.argv[1])
g = g.dropna(subset=["result", "spread_line", "total_line"]).copy()
g = g[g.season >= 1999]
print(f"games with result + closing spread + total: {len(g):,}  seasons {g.season.min()}-{g.season.max()}")


def rate(k, n):
    se = np.sqrt(k / n * (1 - k / n) / n) if n else float("nan")
    return f"{100*k/n:5.1f}% (n={n:,}, se {100*se:.1f})"


# --------------------------------------------------------------- key numbers
print("\n=== 1. KEY NUMBERS: share of games decided by exactly N points ===")
for lab, d in (("1999-2014", g[g.season <= 2014]), ("2015-2026 (longer extra point)", g[g.season >= 2015]), ("all", g)):
    mg = d.result.abs().astype(int)
    vc = mg.value_counts(normalize=True)
    top = ", ".join(f"{k}: {100*vc.get(k,0):.1f}%" for k in (3, 7, 6, 10, 4, 1, 14, 2, 17, 8, 5))
    print(f"  {lab} (n={len(d):,}): {top}")

print("\n=== 2. PUSH RATE AND VALUE OF A HALF POINT, by closing spread (favourite's margin) ===")
g["fav_line"] = g.spread_line.abs()
g["fav_margin"] = np.where(g.spread_line >= 0, g.result, -g.result)   # favourite's winning margin
for era, d in (("1999-2014", g[g.season <= 2014]), ("2015-2026", g[g.season >= 2015]), ("all", g)):
    print(f"  {era}")
    for num, lo, hi in ((3, 2.5, 3.5), (7, 6.5, 7.5), (6, 5.5, 6.5), (10, 9.5, 10.5), (4, 3.5, 4.5), (14, 13.5, 14.5), (1, 0.5, 1.5)):
        s = d[(d.fav_line >= lo) & (d.fav_line <= hi)]
        k = int((s.fav_margin == num).sum())
        n = len(s)
        if n < 100:
            continue
        t = k / n
        fair = (1 + t) / 2                         # win prob of the better side of the half point if the whole number is 50/50
        cents = 100 * fair / (1 - fair) - 100
        print(f"    favourite by {lo}-{hi}: lands exactly on {num}: {rate(k, n)}  -> half point across {num} is worth about {cents:.0f} cents of price")

# --------------------------------------------------------------- ATS basics
print("\n=== 3. AGAINST THE CLOSING SPREAD (pushes excluded) ===")
np_ = g[g.result != g.spread_line]
home_cov = (np_.result > np_.spread_line)
print("  home team covers:", rate(int(home_cov.sum()), len(np_)))
fav = np_[np_.spread_line != 0]
fav_cov = (fav.fav_margin > fav.fav_line)
print("  favourite covers:", rate(int(fav_cov.sum()), len(fav)))
hd = np_[np_.spread_line < 0]
print("  home underdog covers:", rate(int((hd.result > hd.spread_line).sum()), len(hd)))
tt = g[g.total != g.total_line]
print("  over hits:", rate(int((tt.total > tt.total_line).sum()), len(tt)))
err = g.result - g.spread_line
print(f"  closing spread error: mean {err.mean():+.2f}, sd {err.std():.2f} points; total error mean {(g.total-g.total_line).mean():+.2f}, sd {(g.total-g.total_line).std():.2f}")
print("  favourite straight-up win rate by closing spread:")
for lo, hi in ((1, 2.5), (3, 3), (3.5, 6.5), (7, 7), (7.5, 9.5), (10, 13.5), (14, 30)):
    s = g[(g.fav_line >= lo) & (g.fav_line <= hi) & (g.result != 0)]
    print(f"    {lo:>4}-{hi:<4}: {rate(int((s.fav_margin > 0).sum()), len(s))}")

# --------------------------------------------------------------- teasers
print("\n=== 4. SIX-POINT TEASER LEGS (leg wins if the side covers the spread moved 6 points its way) ===")
be = {p: np.sqrt(abs(p) / (abs(p) + 100)) for p in (-110, -120, -130, -135)}
print("  break-even per leg for a two-team teaser: " + ", ".join(f"{p}: {100*v:.2f}%" for p, v in be.items()))


def legs(d):
    """One row per team per game: that team's closing line (negative = favourite) and margin."""
    h = pd.DataFrame({"season": d.season, "line": -d.spread_line, "margin": d.result, "home": 1, "total_line": d.total_line})
    a = pd.DataFrame({"season": d.season, "line": d.spread_line, "margin": -d.result, "home": 0, "total_line": d.total_line})
    return pd.concat([h, a], ignore_index=True)


L = legs(g)
L["teased"] = L.line + 6
L["win"] = (L.margin + L.teased > 0)
L["push"] = (L.margin + L.teased == 0)


def show(lab, s):
    s = s[~s.push]
    print(f"    {lab:58s} {rate(int(s.win.sum()), len(s))}")


for era, d in (("1999-2014", L[L.season <= 2014]), ("2015-2026", L[L.season >= 2015]), ("all seasons", L)):
    print(f"  {era}")
    show("Wong favourites (-7.5 to -8.5, teased to -1.5..-2.5)", d[(d.line <= -7.5) & (d.line >= -8.5)])
    show("Wong underdogs (+1.5 to +2.5, teased to +7.5..+8.5)", d[(d.line >= 1.5) & (d.line <= 2.5)])
    w = d[((d.line <= -7.5) & (d.line >= -8.5)) | ((d.line >= 1.5) & (d.line <= 2.5))]
    show("all Wong legs", w)
    show("  Wong legs, game total <= 44", w[w.total_line <= 44])
    show("  Wong legs, game total >= 49", w[w.total_line >= 49])
    show("  Wong legs, home teams", w[w.home == 1])
    show("  Wong legs, away teams", w[w.home == 0])
    show("all other legs", d.drop(w.index))
    show("every leg", d)

# --------------------------------------------------------------- wind and totals
print("\n=== 5. WIND AND TOTALS (outdoor / open-roof games with wind recorded, pushes excluded) ===")
o = g[g.roof.isin(["outdoors", "open"]) & g.wind.notna() & (g.total != g.total_line)]
for era, d in (("1999-2014", o[o.season <= 2014]), ("2015-2026", o[o.season >= 2015]), ("all", o)):
    print(f"  {era}")
    for lo, hi in ((0, 9), (10, 14), (15, 19), (20, 99)):
        s = d[(d.wind >= lo) & (d.wind <= hi)]
        if len(s) < 30:
            continue
        diff = (s.total - s.total_line).mean()
        print(f"    wind {lo:>2}-{hi:<2} mph: under hits {rate(int((s.total < s.total_line).sum()), len(s))}  avg closing total {s.total_line.mean():.1f}  actual minus line {diff:+.2f}")

# --------------------------------------------------------------- rest
print("\n=== 6. REST AND BYES against the closing spread (regular season, pushes excluded) ===")
r = g[(g.game_type == "REG") & (g.result != g.spread_line) & (g.week > 1)]
hc = r.result > r.spread_line
for era, m_ in (("1999-2014", r.season <= 2014), ("2015-2026", r.season >= 2015), ("all", r.season > 0)):
    d, c = r[m_], hc[m_]
    print(f"  {era}")
    a = (d.home_rest >= 13) & (d.away_rest < 13)
    b = (d.away_rest >= 13) & (d.home_rest < 13)
    k = int(c[a].sum() + (~c[b]).sum()); n = int(a.sum() + b.sum())
    print("    team off a bye (13+ days) vs team on normal rest covers:", rate(k, n))
    a = (d.home_rest <= 5) & (d.away_rest >= 6)
    b = (d.away_rest <= 5) & (d.home_rest >= 6)
    k = int(c[a].sum() + (~c[b]).sum()); n = int(a.sum() + b.sum())
    print("    team on short rest (<=5 days) vs opponent with 6+ covers:", rate(k, n))
    a = (d.home_rest - d.away_rest >= 3); b = (d.away_rest - d.home_rest >= 3)
    k = int(c[a].sum() + (~c[b]).sum()); n = int(a.sum() + b.sum())
    print("    team with 3+ more days of rest covers:", rate(k, n))
# raw scoring effect of a bye, before the market: margin vs the spread tells us it is priced; show the straight-up edge too
d = g[(g.game_type == "REG") & (g.week > 1)]
a = (d.home_rest >= 13) & (d.away_rest < 13); b = (d.away_rest >= 13) & (d.home_rest < 13)
print(f"  average closing spread given to the team off a bye: home {d[a].spread_line.mean():+.2f} vs all-home {d.spread_line.mean():+.2f}; away off bye: home line {d[b].spread_line.mean():+.2f}")

# --------------------------------------------------------------- divisional / simple narrative angles
print("\n=== 7. SIMPLE 'ANGLES' against the closing spread (pushes excluded) ===")
r = g[(g.game_type == "REG") & (g.result != g.spread_line)].sort_values(["season", "week"])
rows = []
for _, x in r.iterrows():
    rows.append((x.season, x.week, x.home_team, x.away_team, x.result - x.spread_line, x.result))
    rows.append((x.season, x.week, x.away_team, x.home_team, -(x.result - x.spread_line), -x.result))
T = pd.DataFrame(rows, columns=["season", "week", "team", "opp", "ats", "margin"]).sort_values(["team", "season", "week"])
T["prev_ats"] = T.groupby(["team", "season"]).ats.shift(1)
T["prev_margin"] = T.groupby(["team", "season"]).margin.shift(1)
T["cover"] = T.ats > 0
s = T[T.prev_margin <= -21]
print("  team that lost by 21+ last week ('bounce back'):", rate(int(s.cover.sum()), len(s)))
s = T[T.prev_margin >= 21]
print("  team that won by 21+ last week ('letdown' fade means betting against):", rate(int(s.cover.sum()), len(s)))
s = T[T.prev_ats > 0]
print("  team that covered last week:", rate(int(s.cover.sum()), len(s)))
# revenge: lost to this opponent earlier in the same season
key = T.set_index(["season", "team", "opp"])
T["first_meet_margin"] = T.groupby(["season", "team", "opp"]).margin.shift(1)
s = T[T.first_meet_margin < 0]
print("  'revenge' (lost to this opponent earlier in the season):", rate(int(s.cover.sum()), len(s)))
dv = g[(g.game_type == "REG") & (g.result != g.spread_line) & (g.div_game == 1) & (g.spread_line < 0)]
print("  divisional home underdog:", rate(int((dv.result > dv.spread_line).sum()), len(dv)))
print("  note: 52.38% is needed to break even at -110; none of these is tested out of sample here.")
