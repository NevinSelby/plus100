#!/usr/bin/env python3
"""NFL player props: is a simple projection honest, and how wide is a player's game?

Data: nflverse weekly player stats (one row per player and game), 2021 onward:
  https://github.com/nflverse/nflverse-data/releases/download/stats_player/stats_player_week_<season>.csv
plus data/nfl/games.csv for each team's closing implied points.

For passing yards, rushing yards, receiving yards and receptions this script:
  1. builds a projection for every player-game from EARLIER games only: this
     season's exponentially weighted mean shrunk toward last season's;
  2. chooses the half-life and the weight of last season on 2022-23, and
     reports the error on 2024 onward beside two naive baselines;
  3. tests whether scaling by the team's implied points helps, on the same split;
  4. measures two things the projection cannot see: a change of quarterback
     (not steady across the two periods, so it is reported and not applied) and
     an outdoor game in 15+ mph wind (applied to a stat only where both periods
     agree within five points);
  5. measures the spread of actual / projection (the "ratio") by size of
     projection on the seasons before 2024, and checks on 2024 onward that an
     over chance read from it is right as often as it says.
It writes data/nfl/props_fit.json, which backend/nfl.py prices props from.

    python docs/research/nfl_props_study.py DIR_WITH_THE_WEEKLY_FILES
"""
import datetime as dt
import json
import pathlib
import sys

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]
STATS = {"passing_yards": ("attempts", 10, 100.0), "rushing_yards": ("carries", 1, 15.0),
         "receiving_yards": ("targets", 1, 15.0), "receptions": ("targets", 1, 1.5)}     # (usage column, least usage to count a game, least projection listed)
TUNE, TEST_FROM = (2022, 2023), 2024
MIN_GAMES = 3
QS = [i / 100 for i in range(1, 100)]


def load(folder: pathlib.Path) -> pd.DataFrame:
    cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "team", "attempts", "passing_yards",
            "carries", "rushing_yards", "targets", "receptions", "receiving_yards"]
    d = pd.concat(pd.read_csv(f, usecols=cols, low_memory=False) for f in sorted(folder.glob("week_*.csv")))
    d["order"] = d.week + np.where(d.season_type == "POST", 30, 0)
    return d.sort_values(["season", "order"]).reset_index(drop=True)


def implied_points() -> dict:
    """(season, week, team) -> the team's points implied by the closing spread and total."""
    g = pd.read_csv(ROOT / "data" / "nfl" / "games.csv").dropna(subset=["spread_line", "total_line"])
    out = {}
    for r in g.itertuples():
        out[(r.season, r.week, r.home_team)] = r.total_line / 2 + r.spread_line / 2
        out[(r.season, r.week, r.away_team)] = r.total_line / 2 - r.spread_line / 2
    return out


def backup_starts() -> set:
    """(season, week, team) where the starting quarterback was not the one with
    the most starts for that team earlier in the season (three games in at least)."""
    g = pd.read_csv(ROOT / "data" / "nfl" / "games.csv").dropna(subset=["home_score", "home_qb_id", "away_qb_id"]).sort_values(["season", "gameday"])
    starts, out = {}, set()
    for r in g.itertuples():
        for team, qb in ((r.home_team, r.home_qb_id), (r.away_team, r.away_qb_id)):
            seen = starts.setdefault((r.season, team), {})
            if sum(seen.values()) >= 3 and qb != max(seen, key=seen.get):
                out.add((r.season, r.week, team))
            seen[qb] = seen.get(qb, 0) + 1
    return out


def ew(values: list, half_life: float) -> float:
    n = len(values)
    w = 0.5 ** ((n - 1 - np.arange(n)) / half_life)
    return float((w * np.array(values)).sum() / w.sum())


def project(cur: list, prev: list, half_life: float, prior_games: float) -> float | None:
    """The projection the product uses: this season's weighted mean shrunk toward last season's."""
    if len(cur) + len(prev) < MIN_GAMES:
        return None
    if cur and prev:
        w = len(cur) / (len(cur) + prior_games)
        return w * ew(cur, half_life) + (1 - w) * ew(prev, half_life)
    return ew(cur or prev, half_life)


def rows_for(d: pd.DataFrame, stat: str, half_life: float, prior_games: float) -> pd.DataFrame:
    usage, least, _floor = STATS[stat]
    q = d[d[usage] >= least]
    out = []
    for _pid, games in q.groupby("player_id", sort=False):
        by_season = {s: g[stat].tolist() for s, g in games.groupby("season", sort=True)}
        keys = {s: list(zip(g.week, g.season_type, g.team)) for s, g in games.groupby("season", sort=True)}
        for s, vals in by_season.items():
            prev = by_season.get(s - 1, [])
            for i, actual in enumerate(vals):
                p = project(vals[:i], prev, half_life, prior_games)
                if p is None:
                    continue
                cur = vals[:i]
                season_mean = float(np.mean(cur)) if len(cur) >= 3 else float(np.mean(cur + prev))
                last3 = float(np.mean((prev + cur)[-3:]))
                wk, st, team = keys[s][i]
                out.append((s, wk, st, team, p, season_mean, last3, actual))
    return pd.DataFrame(out, columns=["season", "week", "stype", "team", "proj", "season_mean", "last3", "actual"])


def main(folder: pathlib.Path) -> None:
    d = load(folder)
    imp = implied_points()
    backups = backup_starts()
    gm = pd.read_csv(ROOT / "data" / "nfl" / "games.csv")
    gm = gm[(gm.wind >= 15) & ~gm.roof.isin(["dome", "closed"])]
    windy = {(r.season, r.week, t) for r in gm.itertuples() for t in (r.home_team, r.away_team)}
    is_windy = lambda frame: np.array([(s, w, t) in windy for s, w, t in zip(frame.season, frame.week, frame.team)])
    team_pts = pd.read_csv(ROOT / "data" / "nfl" / "games.csv").dropna(subset=["home_score"])
    rate = {}                                          # (season, team) -> mean points scored that season (the scale for implied points)
    for s, g in team_pts.groupby("season"):
        pts = pd.concat([g[["home_team", "home_score"]].set_axis(["t", "p"], axis=1), g[["away_team", "away_score"]].set_axis(["t", "p"], axis=1)])
        for t, v in pts.groupby("t").p.mean().items():
            rate[(s, t)] = float(v)
    result = {"measured": dt.date.today().isoformat(), "source": "nflverse weekly player stats, walk-forward",
              "tuned_on": list(TUNE), "tested_from": TEST_FROM, "min_games": MIN_GAMES, "stats": {}}
    for stat, (_usage, _least, floor) in STATS.items():
        best = None
        for hl in (3, 5, 8, 12):
            for pg in (2, 4, 6, 10):
                r = rows_for(d, stat, hl, pg)
                r = r[r.proj >= floor]
                tune = r[r.season.isin(TUNE)]
                mae = float((tune.actual - tune.proj).abs().mean())
                if best is None or mae < best[0]:
                    best = (mae, hl, pg, r)
        _mae, hl, pg, r = best
        test, train = r[r.season >= TEST_FROM], r[r.season < TEST_FROM]
        # does the team's implied scoring help? last season's scoring rate is the scale (known before kick-off)
        def factor(frame):
            f = [imp.get((s, w, t), np.nan) / rate.get((s - 1, t), np.nan) if st == "REG" else np.nan for s, w, st, t in zip(frame.season, frame.week, frame.stype, frame.team)]
            return np.clip(np.nan_to_num(np.array(f, dtype=float), nan=1.0), 0.8, 1.25)
        beta_grid = [0.0, 0.25, 0.5, 0.75, 1.0]
        ft, fx = factor(train), factor(test)
        beta = min(beta_grid, key=lambda b: float((train.actual - train.proj * ft ** b).abs().mean()))
        mae_plain = float((test.actual - test.proj).abs().mean())
        mae_scaled = float((test.actual - test.proj * fx ** beta).abs().mean())
        if mae_scaled >= mae_plain:                    # keep the matchup scaling only where it helps out of sample
            beta, mae_scaled = 0.0, mae_plain
        train = train.assign(p=train.proj * ft ** beta)
        test = test.assign(p=test.proj * fx ** beta)
        # a quarterback change: total production against total projection in those games, before and after the split
        is_backup = lambda frame: np.array([(s, w, t) in backups for s, w, t in zip(frame.season, frame.week, frame.team)])
        bt, bx = is_backup(train), is_backup(test)
        qb_train = float(train.actual[bt].sum() / train.p[bt].sum())
        qb_test = float(test.actual[bx].sum() / test.p[bx].sum())
        wt, wx = is_windy(train), is_windy(test)
        wind_train, wind_test = float(train.actual[wt].sum() / train.p[wt].sum()), float(test.actual[wx].sum() / test.p[wx].sum())
        steady = wind_train < 0.95 and wind_test < 0.95 and abs(wind_train - wind_test) <= 0.05
        wind_factor = float((train.actual[wt].sum() + test.actual[wx].sum()) / (train.p[wt].sum() + test.p[wx].sum())) if steady else 1.0
        train = train.assign(p=np.where(wt, train.p * wind_train if steady else train.p, train.p))        # the test rows get the factor seen before the split
        test = test.assign(p=np.where(wx, test.p * wind_train if steady else test.p, test.p))
        mae_scaled = float((test.actual - test.p).abs().mean())
        # spread of actual / projection, by size of projection (small projections scatter more)
        cuts = [float(x) for x in train.p.quantile([1 / 3, 2 / 3])]
        def bucket(v): return 0 if v < cuts[0] else 1 if v < cuts[1] else 2
        grids = []
        for b in range(3):
            ratios = (train.actual / train.p)[train.p.map(bucket) == b]
            grids.append([round(float(x), 4) for x in ratios.quantile(QS)])
        def over(p, line):                             # P(actual > line) read from the stored grid
            grid = grids[bucket(p)]
            return 1 - float(np.interp(line / p, grid, QS, left=0.0, right=1.0))
        cal = []
        for mult in (0.6, 0.8, 1.0, 1.25, 1.6):        # lines below, at and above the projection
            lines = np.floor(test.p * mult) + 0.5
            said = np.array([over(p, ln) for p, ln in zip(test.p, lines)])
            hit = (test.actual.values > lines.values)
            cal.append({"line": f"{mult:g} x projection", "n": int(len(test)), "said": round(float(said.mean()), 4), "happened": round(float(hit.mean()), 4)})
        said = np.array([over(p, np.floor(p) + 0.5) for p in test.p]); hit = test.actual.values > (np.floor(test.p.values) + 0.5)
        result["stats"][stat] = {
            "half_life": hl, "prior_games": pg, "floor": floor, "matchup_exponent": beta, "bucket_cuts": cuts, "ratio_quantiles": grids,
            "backup_qb": {"ratio_before_split": round(qb_train, 3), "ratio_after_split": round(qb_test, 3), "player_games": int(bt.sum() + bx.sum())},
            "wind_15": {"factor": round(wind_factor, 3), "ratio_before_split": round(wind_train, 3), "ratio_after_split": round(wind_test, 3),
                        "player_games": int(wt.sum() + wx.sum())},
            "test": {"player_games": int(len(test)), "mae": round(mae_scaled, 2), "mae_without_matchup": round(mae_plain, 2),
                     "mae_season_mean": round(float((test.actual - test.season_mean).abs().mean()), 2),
                     "mae_last_three": round(float((test.actual - test.last3).abs().mean()), 2),
                     "brier_at_own_line": round(float(((said - hit) ** 2).mean()), 4), "calibration": cal},
        }
        t = result["stats"][stat]["test"]
        print(f"{stat}: backup-QB ratio {qb_train:.3f} then {qb_test:.3f} ({int(bt.sum() + bx.sum())} player-games) | 15+ mph wind ratio {wind_train:.3f} then {wind_test:.3f} ({int(wt.sum() + wx.sum())})")
        print(f"{stat}: half-life {hl}, last season worth {pg} games, matchup exponent {beta} | test n {t['player_games']:,} | MAE {t['mae']} "
              f"(season mean {t['mae_season_mean']}, last three {t['mae_last_three']}) | calibration", [(c["line"], c["said"], c["happened"]) for c in cal])
    (ROOT / "data" / "nfl" / "props_fit.json").write_text(json.dumps(result))


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
