#!/usr/bin/env python3
"""Try to prove the models wrong: does any past prediction use the future?

For each league a past season is predicted twice, once from the whole data
set and once from a copy with everything after that season deleted. A model
that only looks backward gives the same numbers both times. Any difference is
leakage. Run from the repository root:

    python docs/contract/verify_leakage.py

Soccer is not covered: its ratings are sequential by construction, but its
four goal-curve parameters are fitted on the whole history (the report card
says so) and the store takes minutes to rebuild.
"""
import csv
import pathlib
import shutil
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from backend import cfb, nba, nfl, tennis  # noqa: E402

FAILS = []


def check(name: str, full, cut, n: int) -> None:
    worst = float(np.nanmax(np.abs(np.asarray(full, dtype=float) - np.asarray(cut, dtype=float)))) if n else float("nan")
    ok = n > 0 and worst < 1e-9
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {n} predictions, largest change when the future is deleted {worst:.2e}")
    if not ok:
        FAILS.append(name)


def nfl_check(season: int = 2021) -> None:
    def preds(d):
        d = d.reset_index(drop=True)
        f = nfl._fit(d, nfl._Arrays(d), season, ({}, {}))
        te = (d.season == season).values & d.played.values
        return np.concatenate([f["margin_pred"][te], f["total_pred"][te], [f["sigma_model"], f["rest_coef"]], [f["weights"][k] for k in (3, 7, 10)]])
    d = nfl.load_games()
    full, cut = preds(d), preds(d[d.season <= season])
    check(f"NFL {season} margins, totals, spreads and key-number weights", full, cut, len(full))


def nba_check(season: int = 2024) -> None:
    games = nba.load_games()
    rows = lambda gs: [v for r in nba._season_rows(gs, season, {}) for v in (r[1], r[2], r[4] if r[4] is not None else 0.0)]
    full, cut = rows(games), rows([g for g in games if g["season"] <= season])
    check(f"NBA {nba.season_label(season)} margins, win chances and totals", full, cut, len(full))


def cfb_check(season: int = 2024) -> None:
    g = cfb.load_games()
    def preds(frame):
        frame = frame.reset_index(drop=True)
        _mdl, wf = cfb._fit(frame)
        keep = (frame.season == season).values
        return dict(zip(frame.espn_id[keep], zip(wf.margin[keep], wf.total[keep])))
    full, cut = preds(g), preds(g[g.season <= season])
    ids = [i for i in full if not np.isnan(full[i][0])]
    check(f"College football {season} margins and totals", [v for i in ids for v in full[i]], [v for i in ids for v in cut[i]], 2 * len(ids))


def tennis_check(year: int = 2023) -> None:
    def preds(tour):
        out = []
        tennis._walk(tour, lambda r, p, c: out.append(p) if int(r["yr"]) == year else None)
        return out
    real = tennis.DATA
    full = {t: preds(t) for t in tennis.TOURS}
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        for name in ("players.csv", "events.csv"):
            shutil.copy(real / name, tmp / name)
        for t in tennis.TOURS:
            with open(real / f"{t}.csv", newline="", encoding="utf-8") as src, open(tmp / f"{t}.csv", "w", newline="", encoding="utf-8") as dst:
                rows = csv.DictReader(src)
                w = csv.DictWriter(dst, fieldnames=rows.fieldnames)
                w.writeheader()
                w.writerows(r for r in rows if int(r["yr"]) <= year)
        tennis.DATA = tmp
        for t in tennis.TOURS:
            cut = preds(t)
            check(f"Tennis {t.upper()} {year} match probabilities", full[t], cut if len(cut) == len(full[t]) else [float("nan")] * len(full[t]), len(full[t]))
    finally:
        tennis.DATA = real
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    for run in (nfl_check, nba_check, cfb_check, tennis_check):
        run()
    print("\nLEAKS FOUND:" if FAILS else "\nNo prediction changed when the future was deleted.", *FAILS)
    sys.exit(1 if FAILS else 0)
