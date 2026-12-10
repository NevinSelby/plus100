"""College football (FBS) against the closing line: data/cfb/games.csv + data/cfb/lines.csv.

Both files come from ESPN's free API (docs/research/cfb_backfill.py). In lines.csv the
spread is the HOME spread (negative = home favoured), a consensus of the books ESPN
archived for the game, so these are retail closes, not a sharp close.
Run from the repo root:  .venv/bin/python docs/research/pro-strategy-scripts/cfb_market.py
"""
import numpy as np
import pandas as pd

from common import ROOT

g = pd.read_csv(ROOT / "data" / "cfb" / "games.csv")
l = pd.read_csv(ROOT / "data" / "cfb" / "lines.csv")
g = g[(g.status == "F") & (g.home_fbs == 1) & (g.away_fbs == 1)].dropna(subset=["hs", "as_"])
g = g.merge(l, on="espn_id", how="inner")
g["date"] = pd.to_datetime(g.date, utc=True)
g["result"] = g.hs - g.as_                       # home margin
g["points"] = g.hs + g.as_
s = g.dropna(subset=["spread"]).copy()
print(f"FBS v FBS finished games with a closing spread: {len(s):,}  seasons {s.season.min()}-{s.season.max()}  (median books per game {s.books.median():.0f})")


def rate(k, n):
    se = np.sqrt(k / n * (1 - k / n) / n) if n else float("nan")
    return f"{100*k/n:5.1f}% (n={n:,}, se {100*se:.1f})" if n else "n=0"


# ------------------------------------------------------------------ baselines
print("\n=== 1. AGAINST THE CLOSING SPREAD (pushes excluded) ===")
s["ats"] = s.result + s.spread                   # > 0 home covers
s["fav_line"] = s.spread.abs()
s["fav_margin"] = np.where(s.spread <= 0, s.result, -s.result)
np_ = s[s.ats != 0]
print("  home team covers (non-neutral):", rate(int((np_[np_.neutral == 0].ats > 0).sum()), len(np_[np_.neutral == 0])))
fav = np_[np_.spread != 0]
print("  favourite covers:", rate(int((fav.fav_margin > fav.fav_line).sum()), len(fav)))
hd = np_[(np_.spread > 0) & (np_.neutral == 0)]
print("  home underdog covers:", rate(int((hd.ats > 0).sum()), len(hd)))
for lo, hi in ((0.5, 6.5), (7, 13.5), (14, 20.5), (21, 27.5), (28, 70)):
    b = fav[(fav.fav_line >= lo) & (fav.fav_line <= hi)]
    su = s[(s.fav_line >= lo) & (s.fav_line <= hi)]
    print(f"  favourite of {lo:>4}-{hi:<4}: covers {rate(int((b.fav_margin > b.fav_line).sum()), len(b))}   wins outright {100*(su.fav_margin > 0).mean():.1f}%")
print(f"  push rate on the spread: {100*(s.ats == 0).mean():.2f}% ; share of closing spreads on a half point: {100*((s.spread*2) % 2 == 1).mean():.0f}%")
print(f"  closing spread error: mean {s.ats.mean():+.2f}, sd {s.ats.std():.2f} points")
t = g.dropna(subset=["total"])
tt = t[t.points != t.total]
print("  over hits:", rate(int((tt.points > tt.total).sum()), len(tt)), f"; total error mean {(t.points - t.total).mean():+.2f}, sd {(t.points - t.total).std():.2f}")

# ------------------------------------------------------------------ key numbers
print("\n=== 2. PUSH RATE AND VALUE OF A HALF POINT, by closing spread (favourite's margin) ===")
for num in (3, 7, 10, 14, 4, 6, 17, 21, 1):
    b = s[(s.fav_line >= num - 0.5) & (s.fav_line <= num + 0.5)]
    k, n = int((b.fav_margin == num).sum()), len(b)
    if n < 100:
        continue
    fair = (1 + k / n) / 2
    print(f"  favourite by {num-0.5}-{num+0.5}: lands exactly on {num}: {rate(k, n)}  -> half point across {num} is worth about {100*fair/(1-fair)-100:.0f} cents of price")

# ------------------------------------------------------------------ teasers
print("\n=== 3. SIX-POINT TEASER LEGS (pushes excluded) ===")
legs = []
for _, r in s.iterrows():
    legs.append((r.spread, r.result, r.total))          # home side: line = spread, margin = result
    legs.append((-r.spread, -r.result, r.total))        # away side
L = pd.DataFrame(legs, columns=["line", "margin", "total"])
L["t"] = L.margin + L.line + 6
L = L[L.t != 0]
wong_f = L[(L.line <= -7.5) & (L.line >= -8.5)]
wong_d = L[(L.line >= 1.5) & (L.line <= 2.5)]
wong = pd.concat([wong_f, wong_d])
print("  break-even per leg for a two-team teaser: -110: 72.37%, -120: 73.85%, -130: 75.18%")
print("  favourites -7.5 to -8.5 teased to -1.5..-2.5:  ", rate(int((wong_f.t > 0).sum()), len(wong_f)))
print("  underdogs +1.5 to +2.5 teased to +7.5..+8.5:   ", rate(int((wong_d.t > 0).sum()), len(wong_d)))
print("  both groups (the NFL 'Wong' legs):             ", rate(int((wong.t > 0).sum()), len(wong)))
other = L.drop(wong.index)
print("  every other leg:                               ", rate(int((other.t > 0).sum()), len(other)))

# ------------------------------------------------------------------ opener to close
print("\n=== 4. OPENER TO CLOSE (games where ESPN archived an opening spread) ===")
o = s.dropna(subset=["open_spread"]).copy()
o["move"] = o.spread - o.open_spread             # negative = moved toward the home team
print(f"  games: {len(o):,}  seasons {o.season.min()}-{o.season.max()}; moved at all {100*(o.move != 0).mean():.0f}%; mean absolute move {o.move.abs().mean():.2f} points; moved 1+ {100*(o.move.abs() >= 1).mean():.0f}%; 2+ {100*(o.move.abs() >= 2).mean():.0f}%; 3+ {100*(o.move.abs() >= 3).mean():.0f}%")
print(f"  mean absolute error: opener {(o.result + o.open_spread).abs().mean():.3f}, closer {(o.result + o.spread).abs().mean():.3f} points")
for thr in (1, 2):
    m = o[o.move.abs() >= thr]
    side = np.where(m.move < 0, 1, -1)                                   # +1 = home is the side the line moved toward
    at_open = side * (m.result + m.open_spread)
    at_close = side * (m.result + m.spread)
    print(f"  side the line moved toward by {thr}+ points: at the OPENING spread {rate(int((at_open > 0).sum()), int((at_open != 0).sum()))} ; at the CLOSING spread {rate(int((at_close > 0).sum()), int((at_close != 0).sum()))}")

# ------------------------------------------------------------------ rest
print("\n=== 5. REST (days since the team's previous game, any opponent) against the closing spread ===")
allg = pd.read_csv(ROOT / "data" / "cfb" / "games.csv")
allg = allg[allg.status == "F"].copy()
allg["date"] = pd.to_datetime(allg.date, utc=True)
long = pd.concat([allg[["date", "season", "home_id"]].rename(columns={"home_id": "team"}),
                  allg[["date", "season", "away_id"]].rename(columns={"away_id": "team"})]).sort_values("date")
long["rest"] = long.groupby(["team", "season"]).date.diff().dt.total_seconds() / 86400
rest = long.dropna(subset=["rest"]).set_index(["team", "date"]).rest
rest = rest[~rest.index.duplicated()]
s["home_rest"] = [rest.get((t, d), np.nan) for t, d in zip(s.home_id, s.date)]
s["away_rest"] = [rest.get((t, d), np.nan) for t, d in zip(s.away_id, s.date)]
r = s.dropna(subset=["home_rest", "away_rest"])
r = r[r.ats != 0]
hb = r[(r.home_rest >= 12) & (r.away_rest.between(5.5, 8.5))]
ab = r[(r.away_rest >= 12) & (r.home_rest.between(5.5, 8.5))]
k = int((hb.ats > 0).sum()) + int((ab.ats < 0).sum())
print("  team off a bye (12+ days) against a team on a normal week covers:", rate(k, len(hb) + len(ab)))
sh = r[(r.home_rest <= 5.5) & (r.away_rest >= 6)]
sa = r[(r.away_rest <= 5.5) & (r.home_rest >= 6)]
k = int((sh.ats > 0).sum()) + int((sa.ats < 0).sum())
print("  team on a short week (5 days or fewer) against a team with 6+ covers:", rate(k, len(sh) + len(sa)))

# ------------------------------------------------------------------ moneylines
print("\n=== 6. MONEYLINE: overround and favourite-longshot bias at the close ===")
m = g.dropna(subset=["home_ml", "away_ml"]).copy()


def dec(a):
    a = np.asarray(a, float)
    a = np.where(a == 0, np.nan, a)                    # a zero moneyline is a missing price
    return np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))


m["oh"], m["oa"] = dec(m.home_ml), dec(m.away_ml)
m = m[(m.oh > 1) & (m.oa > 1)]
m["over"] = 1 / m.oh + 1 / m.oa - 1
m = m[(m.over > -0.02) & (m.over < 0.25)]
print(f"  games: {len(m):,}; mean two-way overround {100*m.over.mean():.2f}%  median {100*m.over.median():.2f}%")
odds = np.concatenate([m.oh.values, m.oa.values])
won = np.concatenate([(m.result > 0).values, (m.result < 0).values]).astype(float)
ret = won * odds - 1
for lo, hi in ((1.0, 1.1), (1.1, 1.3), (1.3, 1.6), (1.6, 2.0), (2.0, 3.0), (3.0, 5.0), (5.0, 10.0), (10.0, 100.0)):
    b = (odds >= lo) & (odds < hi)
    n = int(b.sum())
    print(f"  odds {lo:>4}-{hi:<5} n={n:>5,}  win {100*won[b].mean():5.1f}%  return {100*ret[b].mean():+7.2f}% (se {100*ret[b].std()/np.sqrt(n):.2f})")
print(f"  all outcomes: return {100*ret.mean():+.2f}%")
