"""Fit the cost of absent players, which backend/nba.py currently assumes.

Research prototype for docs/research/nba-market-study.md.

  .venv/bin/python docs/research/nba_injury_fit.py <logs_dir>

ESPN keeps no historical injury report, so absences are read from the game
logs: a pool player (the twelve minutes leaders of each franchise) who is on
the team and has no line in the box score of a game did not play it. That is
hindsight the injury report mostly has by tip-off (a player listed Out), so the
numbers below are an UPPER bound on what the report can give before a game.

The product's rule: an absent player costs INJURY_SHARE['out'] (0.55) of his
scoring average, capped at 10 points a side, and 0.6 of that comes off the
side's total. Here the share is fitted instead: the residual of the margin
against the rest-aware Elo projection is regressed on the absent scoring
(away minus home), on 2024-25 and 2025-26 regular-season games.
"""
from __future__ import annotations

import bisect
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from backend import nba  # noqa: E402
import nba_market_eval as me  # noqa: E402

LOGS = Path(sys.argv[1])
MIN_MPG = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0     # an absence counts when the player averages this many minutes
SEASONS = (2025, 2026)
FRESH = 5            # an absence is "fresh" for the first FRESH team games, "long" after


def load_log(aid, season):
    f = LOGS / f"log_{aid}_{season}.json"
    if not f.exists():
        return []
    out = [r for r in json.loads(f.read_text()) if r["kind"] != "pre" and (r["min"] or 0) > 0 and r["pts"] is not None]
    out.sort(key=lambda r: r["dt"] or r["date"])
    return out


def main():
    games = me.load()
    me.rest_features(games)
    me.walk_forward(games)
    tid = {t["name"]: t["id"] for t in nba._team_info().values()}
    rows = []
    for season in SEASONS:
        G = [g for g in games if g["season"] == season and g.get("mu_raw") is not None and g["tip"] is not None]
        G.sort(key=lambda g: g["tip"])
        team_games: dict[str, list] = {}
        for g in G:
            for side in ("home", "away"):
                team_games.setdefault(tid[g[side]], []).append(g)
        L = json.loads((LOGS / f"leaders_{season}.json").read_text())
        pool = {aid for cats in L.values() for aid, _ in sorted(cats.get("minutesPerGame", []), key=lambda x: -x[1])[:12] if aid}
        absent: dict[tuple, list] = {}          # (team, event) -> [(scoring average, team games missed so far)]
        for aid in pool:
            cur, prev = load_log(aid, season), load_log(aid, season - 1)
            if len(cur) < 5:
                continue
            prev_ppg = float(np.mean([r["pts"] for r in prev])) if len(prev) >= 10 else None
            prev_mpg = float(np.mean([r["min"] for r in prev])) if len(prev) >= 10 else None
            teams = sorted({r["team"] for r in cur})
            played = {r["eid"] for r in cur}
            pts_before = {}
            cum = 0.0
            for i, r in enumerate(cur):
                pts_before[r["eid"]] = (cum, i)
                cum += r["pts"]
            dts = [r["dt"] for r in cur]
            for t in teams:
                own = [r for r in cur if r["team"] == t]
                first, last = own[0]["dt"], own[-1]["dt"]
                missed = 0
                for g in team_games.get(t, []):
                    gdt = g["tip"].strftime("%Y-%m-%dT%H:%M")
                    if len(teams) > 1 and not (first[:16] <= gdt <= last[:16]):
                        continue                 # traded players: only between their first and last game for the side
                    if g["espn_id"] in played:
                        missed = 0
                        continue
                    k = bisect.bisect_left([d[:16] for d in dts], gdt)       # games he has played before this one
                    s = sum(r["pts"] for r in cur[:k]); sm = sum(r["min"] for r in cur[:k])
                    if k >= 10:
                        ppg, mpg = s / k, sm / k
                    elif prev_ppg is not None:
                        ppg, mpg = (s + prev_ppg * (10 - k)) / 10, (sm + prev_mpg * (10 - k)) / 10
                    elif k:
                        ppg, mpg = s / k, sm / k
                    else:
                        continue
                    missed += 1                  # the count of team games missed runs on whether or not he clears the minutes bar
                    if mpg < MIN_MPG:
                        continue
                    absent.setdefault((t, g["espn_id"]), []).append((ppg, missed))
        for g in G:
            if g["stype"] != 2 or g["neutral"] or g["rest_h"] is None or g["rest_a"] is None:
                continue
            ah, aa = absent.get((tid[g["home"]], g["espn_id"]), []), absent.get((tid[g["away"]], g["espn_id"]), [])
            f = lambda xs, lo, hi: sum(p for p, k in xs if lo <= k <= hi)
            rows.append({"g": g, "season": season, "Ah": f(ah, 1, 999), "Aa": f(aa, 1, 999),
                         "Ah_fresh": f(ah, 1, FRESH), "Aa_fresh": f(aa, 1, FRESH),
                         "Ah_long": f(ah, FRESH + 1, 999), "Aa_long": f(aa, FRESH + 1, 999),
                         "Ah_star": sum(p for p, k in ah if p >= 20), "Aa_star": sum(p for p, k in aa if p >= 20),
                         "Nh": len(ah), "Na": len(aa),
                         "b2b": float(g["b2b_a"]) - float(g["b2b_h"])})
    n = len(rows)
    arr = lambda fn: np.array([fn(r) for r in rows], dtype=float)
    margin = arr(lambda r: r["g"]["hs"] - r["g"]["as"]); total = arr(lambda r: r["g"]["hs"] + r["g"]["as"])
    mu_raw = arr(lambda r: r["g"]["mu_raw"]); b2b = arr(lambda r: r["b2b"]); one = np.ones(n)
    has_line = np.array([r["g"]["spread"] is not None and r["g"]["tline"] is not None for r in rows])
    close = arr(lambda r: -r["g"]["spread"] if r["g"]["spread"] is not None else np.nan)
    tclose = arr(lambda r: r["g"]["tline"] if r["g"]["tline"] is not None else np.nan)
    tot_prod = arr(lambda r: r["g"]["tot_prod"]); lg = arr(lambda r: r["g"]["lg_total"])
    d_all = arr(lambda r: r["Aa"] - r["Ah"]); d_fresh = arr(lambda r: r["Aa_fresh"] - r["Ah_fresh"]); d_long = arr(lambda r: r["Aa_long"] - r["Ah_long"])
    s_all = arr(lambda r: r["Aa"] + r["Ah"])
    season = arr(lambda r: r["season"])
    print(f"# Absent players averaging {MIN_MPG:g}+ minutes: {n} regular-season non-neutral games, {nba.season_label(SEASONS[0])} and {nba.season_label(SEASONS[1])}")
    A = np.concatenate([arr(lambda r: r["Ah"]), arr(lambda r: r["Aa"])])
    print(f"absent scoring per side (points a game of pool players who did not play): mean {A.mean():.1f}, median {np.median(A):.1f}, "
          f"none absent {100 * (A == 0).mean():.0f}%, 20+ {100 * (A >= 20).mean():.0f}%, 40+ {100 * (A >= 40).mean():.0f}%")
    AF = np.concatenate([arr(lambda r: r["Ah_fresh"]), arr(lambda r: r["Aa_fresh"])])
    print(f"of which fresh (first {FRESH} team games of an absence): mean {AF.mean():.1f}; long: mean {(A - AF).mean():.1f}")

    def fit(y, cols, names, label, mask=None):
        m = np.ones(n, bool) if mask is None else mask
        X = np.column_stack([c[m] for c in cols])
        b, se, sd = me.ols(X, y[m])
        return [{"model": label, "term": nm, "coef": me.r2(b[i], 3), "se": me.r2(se[i], 3), "t": me.r2(b[i] / se[i], 1), "games": int(m.sum())}
                for i, nm in enumerate(names) if nm]

    out = []
    y = margin - mu_raw
    out += fit(y, [one, b2b, d_all], [None, "back-to-back (tired side)", "absent scoring, away minus home (share of a point of margin per point a game)"],
               "result minus rest-blind Elo projection")
    out += fit(y, [one, b2b, d_fresh, d_long], [None, None, f"fresh absences (first {FRESH} team games)", "long absences"],
               "same, absences split by age")
    L = has_line
    out += fit(close - mu_raw, [one, b2b, d_all], [None, "back-to-back", "absent scoring"], "closing spread minus Elo projection (what the market charges)", L)
    out += fit(close - mu_raw, [one, b2b, d_fresh, d_long], [None, None, "fresh absences", "long absences"], "same, split by age", L)
    out += fit(margin - close, [one, d_fresh, d_long], [None, "fresh absences", "long absences"], "result minus closing spread (anything left after the market)", L)
    d_star = arr(lambda r: r["Aa_star"] - r["Ah_star"]); d_n = arr(lambda r: r["Na"] - r["Nh"])
    out += fit(y, [one, b2b, d_star, d_all - d_star], [None, None, "absent players scoring 20+ a game", "absent players scoring under 20"], "same, absences split by the player's scoring")
    out += fit(y, [one, b2b, d_n], [None, None, "absent players, count (away minus home): points of margin per player"], "result minus Elo projection on the COUNT of absent players")
    out += fit(close - mu_raw, [one, b2b, d_n], [None, None, "absent players, count: what the market charges per player"], "closing spread minus Elo projection on the count", L)
    me.show(out, "N1. The cost of absent scoring on the margin (the product assumes 0.55 for a player listed Out)")

    # totals
    out = []
    out += fit(total - tot_prod, [one, s_all], [None, "absent scoring, both sides (points of total per point a game)"], "total minus the product's total")
    out += fit(tclose - tot_prod, [one, s_all], [None, "absent scoring, both sides"], "closing total minus the product's total (market)", L)
    out += fit(total - tclose, [one, s_all], [None, "absent scoring, both sides"], "total minus closing total", L)
    me.show(out, "N2. Absent scoring and the total (the product takes 0.6 x 0.55 = 0.33 off the side's points)")

    # is it a straight line, and does the 10-point cap bind?
    out = []
    for lo, hi in ((-200, -30), (-30, -15), (-15, -5), (-5, 5), (5, 15), (15, 30), (30, 200)):
        m = (d_all >= lo) & (d_all < hi)
        if m.sum() < 40:
            continue
        r = y[m] - (np.polyfit(b2b, y, 1)[0] * b2b[m])
        ml = m & L
        out.append({"absent scoring, away minus home": f"{lo} to {hi}".replace("-200", "below").replace("200", "above"), "games": int(m.sum()),
                    "mean_gap": me.r2(d_all[m].mean(), 1), "mean_result_minus_elo": me.r2(r.mean(), 2), "se": me.r2(r.std() / math.sqrt(m.sum()), 2),
                    "market_minus_elo": me.r2((close - mu_raw)[ml].mean(), 2), "result_minus_close": me.r2((margin - close)[ml].mean(), 2)})
    me.show(out, "N3. Is the cost a straight line in the absent scoring?")

    # cross-fitted: coefficients from one season applied to the other
    out = []
    for fit_s, app_s in ((SEASONS[0], SEASONS[1]), (SEASONS[1], SEASONS[0])):
        tr, te = season == fit_s, (season == app_s) & L
        X = np.column_stack([b2b[tr], d_fresh[tr], d_long[tr]])
        c, *_ = np.linalg.lstsq(X, (margin - mu_raw)[tr], rcond=None)
        c1 = float((d_all[tr] @ ((margin - mu_raw)[tr] - c[0] * b2b[tr])) / (d_all[tr] @ d_all[tr]))
        base = mu_raw[te] + c[0] * b2b[te]
        cap = lambda v: np.clip(v, -nba.INJURY_CAP_PTS, nba.INJURY_CAP_PTS)
        variants = {"no absences priced": base,
                    "product rule (0.55, capped at 10 a side)": base + cap(0.55 * arr(lambda r: r["Aa"])[te]) - cap(0.55 * arr(lambda r: r["Ah"])[te]),
                    "one fitted share": base + c1 * d_all[te],
                    "fitted fresh and long shares": base + c[1] * d_fresh[te] + c[2] * d_long[te]}
        for nm, mu in variants.items():
            dd = mu - close[te]
            w = float((dd @ (margin[te] - close[te])) / (dd @ dd))
            sew = float(np.std(margin[te] - close[te] - w * dd) / math.sqrt(dd @ dd))
            side = np.sign(dd); res = np.sign(margin[te] - close[te]) * side
            big = np.abs(dd) >= 3
            wn, ls = int((res[big] > 0).sum()), int((res[big] < 0).sum())
            out.append({"fitted_on": nba.season_label(fit_s), "applied_to": nba.season_label(app_s), "games": int(te.sum()), "model": nm,
                        "shares (b2b, one, fresh, long)": f"{c[0]:.2f}, {c1:.2f}, {c[1]:.2f}, {c[2]:.2f}",
                        "margin_mae": me.r2(np.abs(margin[te] - mu).mean(), 3), "close_mae": me.r2(np.abs(margin[te] - close[te]).mean(), 3),
                        "mean_abs_gap_to_close": me.r2(np.abs(dd).mean(), 2),
                        "weight_beside_close": f"{w:.3f} (se {sew:.3f})",
                        "ats_gap_3_plus": f"{wn}-{ls} ({100 * wn / max(1, wn + ls):.1f}%)"})
    me.show(out, "N4. With absences known in hindsight: accuracy and the weight beside the closing spread (cross-fitted)")


if __name__ == "__main__":
    main()
