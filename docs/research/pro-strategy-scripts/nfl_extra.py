"""NFL extras from the nflverse games file: moneyline favourite-longshot bias, hold, home field
by era, quarterback changes, temperature, Thursday games.

Source: https://github.com/nflverse/nfldata/raw/master/data/games.csv
Usage:  python nfl_extra.py /path/to/games.csv
spread_line > 0 means the HOME team is favoured; result = home score - away score.
"""
import sys

import numpy as np
import pandas as pd

g = pd.read_csv(sys.argv[1])
g = g.dropna(subset=["result", "spread_line", "total_line"]).copy()
g = g[g.season >= 1999]


def rate(k, n):
    se = np.sqrt(k / n * (1 - k / n) / n) if n else float("nan")
    return f"{100*k/n:5.1f}% (n={n:,}, se {100*se:.1f})"


def dec(a):
    a = np.asarray(a, float)
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


print("=== 1. MONEYLINE: hold and favourite-longshot bias at the close ===")
m = g.dropna(subset=["home_moneyline", "away_moneyline"]).copy()
m = m[m.result != 0]
m["dh"], m["da"] = dec(m.home_moneyline), dec(m.away_moneyline)
hold = 1 / m.dh + 1 / m.da - 1
print(f"  games: {len(m):,} (seasons {m.season.min()}-{m.season.max()}); mean two-way overround {100*hold.mean():.2f}%  median {100*hold.median():.2f}%")
rows = pd.concat([
    pd.DataFrame({"odds": m.dh, "win": (m.result > 0).astype(int), "other": m.da}),
    pd.DataFrame({"odds": m.da, "win": (m.result < 0).astype(int), "other": m.dh}),
])
rows["ret"] = rows.win * rows.odds - 1
rows["p_fair"] = (1 / rows.odds) / (1 / rows.odds + 1 / rows.other)
for lo, hi in ((1.0, 1.2), (1.2, 1.5), (1.5, 1.91), (1.91, 2.2), (2.2, 3.0), (3.0, 5.0), (5.0, 50)):
    s = rows[(rows.odds >= lo) & (rows.odds < hi)]
    se = s.ret.std(ddof=1) / np.sqrt(len(s))
    print(f"  odds {lo:>4}-{hi:<5} n={len(s):>5,}  win {100*s.win.mean():5.1f}%  no-vig (multiplicative) said {100*s.p_fair.mean():5.1f}%  return {100*s.ret.mean():+6.2f}% (se {100*se:.2f})")
f = rows[rows.odds < rows.other]
d = rows[rows.odds > rows.other]
print(f"  all favourites: return {100*f.ret.mean():+.2f}% (se {100*f.ret.std(ddof=1)/np.sqrt(len(f)):.2f}) | all underdogs: return {100*d.ret.mean():+.2f}% (se {100*d.ret.std(ddof=1)/np.sqrt(len(d)):.2f})")

print("\n=== 2. SPREAD PRICE: recorded closing juice ===")
s = g.dropna(subset=["home_spread_odds", "away_spread_odds"])
h = 1 / dec(s.home_spread_odds) + 1 / dec(s.away_spread_odds) - 1
print(f"  games with spread prices: {len(s):,}; mean overround {100*h.mean():.2f}% (a -110/-110 market is 4.76% overround, 4.55% hold)")
t = g.dropna(subset=["over_odds", "under_odds"])
h = 1 / dec(t.over_odds) + 1 / dec(t.under_odds) - 1
print(f"  games with total prices:  {len(t):,}; mean overround {100*h.mean():.2f}%")

print("\n=== 3. HOME FIELD by era (regular season, non-neutral) ===")
r = g[(g.game_type == "REG") & (g.location == "Home")]
for lo, hi in ((1999, 2005), (2006, 2012), (2013, 2018), (2019, 2022), (2023, 2026)):
    s = r[(r.season >= lo) & (r.season <= hi)]
    print(f"  {lo}-{hi}: home margin {s.result.mean():+.2f} (se {s.result.std()/np.sqrt(len(s)):.2f})  home win {100*(s.result>0).mean():.1f}%  avg closing home spread {s.spread_line.mean():+.2f}  n={len(s):,}")

print("\n=== 4. QUARTERBACK CHANGES against the closing spread ===")
rows = []
for _, x in g[g.game_type == "REG"].sort_values(["season", "week"]).iterrows():
    rows.append((x.season, x.week, x.home_team, x.home_qb_name, x.result - x.spread_line, x.result, x.spread_line))
    rows.append((x.season, x.week, x.away_team, x.away_qb_name, -(x.result - x.spread_line), -x.result, -x.spread_line))
T = pd.DataFrame(rows, columns=["season", "week", "team", "qb", "ats", "margin", "line"]).dropna(subset=["qb"])
T = T.sort_values(["team", "season", "week"])
T["prev_qb"] = T.groupby(["team", "season"]).qb.shift(1)
T["prev_line"] = T.groupby(["team", "season"]).line.shift(1)
T["starts_before"] = T.groupby(["team", "season", "qb"]).cumcount()
main = T.groupby(["team", "season"]).qb.agg(lambda s: s.value_counts().index[0]).rename("main_qb")
T = T.join(main, on=["team", "season"])
T["changed"] = T.prev_qb.notna() & (T.qb != T.prev_qb)
# no look-ahead definition of "the starter is out": the previous game's QB had started every game so far
# (3 or more), and today's QB has not started a game for this team this season.
T["games_before"] = T.groupby(["team", "season"]).cumcount()
prev_starts = T.groupby(["team", "season", "qb"]).cumcount() + 1
T["prev_qb_starts"] = prev_starts.groupby([T.team, T.season]).shift(1)
T["starter_out"] = T.changed & (T.starts_before == 0) & (T.games_before >= 3) & (T.prev_qb_starts == T.games_before)
np_ = T[T.ats != 0]
s = np_[np_.changed]
print("  team starting a different QB from its previous game (no look-ahead):", rate(int((s.ats > 0).sum()), len(s)))
s1 = np_[np_.starter_out]
print("  established starter replaced by a QB making his first start of the season (no look-ahead):", rate(int((s1.ats > 0).sum()), len(s1)))
c = T[T.starter_out & T.prev_line.notna()]
print(f"    closing line that week: team favoured by {c.line.mean():+.2f} vs {c.prev_line.mean():+.2f} the week before, a swing of {c.line.mean()-c.prev_line.mean():+.2f} points (n={len(c):,}; opponents differ, so this is rough); margin vs spread mean {c.ats.mean():+.2f} (se {c.ats.std()/np.sqrt(len(c)):.2f})")
for lo, hi in ((1999, 2012), (2013, 2026)):
    e = T[T.starter_out & (T.season >= lo) & (T.season <= hi)]
    en = e[e.ats != 0]
    print(f"    {lo}-{hi}: covers {rate(int((en.ats > 0).sum()), len(en))}; margin vs spread mean {e.ats.mean():+.2f} (se {e.ats.std()/np.sqrt(len(e)):.2f})")
s3 = np_[np_.changed & (np_.starts_before >= 3)]
print("  a QB with 3+ earlier starts this season returns to the line-up:", rate(int((s3.ats > 0).sum()), len(s3)))
b_ = np_[(np_.qb != np_.main_qb)]
print("  for reference only (LOOK-AHEAD BIASED: 'main QB' is known only after the season):", rate(int((b_.ats > 0).sum()), len(b_)))

print("\n=== 5. TEMPERATURE AND TOTALS (outdoor / open roof, pushes excluded) ===")
o = g[g.roof.isin(["outdoors", "open"]) & g.temp.notna() & (g.total != g.total_line)]
for lo, hi in ((-20, 24), (25, 39), (40, 59), (60, 79), (80, 120)):
    s = o[(o.temp >= lo) & (o.temp <= hi)]
    print(f"  temp {lo:>3} to {hi:<3} F: under hits {rate(int((s.total < s.total_line).sum()), len(s))}  avg closing total {s.total_line.mean():.1f}  actual minus line {(s.total-s.total_line).mean():+.2f}")
d = g[g.roof.isin(["dome", "closed"]) & (g.total != g.total_line)]
print(f"  dome / closed roof:  under hits {rate(int((d.total < d.total_line).sum()), len(d))}  avg closing total {d.total_line.mean():.1f}  actual minus line {(d.total-d.total_line).mean():+.2f}")

print("\n=== 6. THURSDAY (short week for both) and totals / home side ===")
th = g[(g.game_type == "REG") & (g.weekday == "Thursday") & (g.week > 1)]
x = th[th.result != th.spread_line]
print("  Thursday home team covers:", rate(int((x.result > x.spread_line).sum()), len(x)))
x = th[th.total != th.total_line]
print("  Thursday under hits:", rate(int((x.total < x.total_line).sum()), len(x)))

print("\n=== 7. WHAT A POINT IS WORTH OFF THE KEY NUMBERS ===")
fm = np.where(g.spread_line >= 0, g.result, -g.result)
fl = g.spread_line.abs()
for lo, hi in ((1, 2.5), (4, 6), (8, 9.5), (11, 13)):
    s = (fl >= lo) & (fl <= hi)
    # share of these games where the favourite's margin lands within the line bucket (each whole number)
    vals = [((fm[s] == k).mean()) for k in range(int(np.floor(lo)), int(np.ceil(hi)) + 1)]
    print(f"  closing spread {lo}-{hi}: chance the margin lands exactly on each whole number in that range: " + ", ".join(f"{100*v:.1f}%" for v in vals) + f"  (n={int(s.sum()):,})")
