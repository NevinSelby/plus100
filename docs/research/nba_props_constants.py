"""Pooled constants for the props model, written to data/nba/props_fit.json.

Research prototype for docs/research/nba-market-study.md.
  .venv/bin/python docs/research/nba_props_constants.py <logs_dir>

Same records as nba_props_eval.py (the product's projection, walk-forward, on
2024-25 and 2025-26 regular-season player-games); the dispersion of each stat
around the projection, the level of the projection and the role-change slope
are fitted on both seasons pooled, with each season's own value beside it so
the stability can be seen.
"""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(HERE))
sys.argv = [sys.argv[0], sys.argv[1]]
from backend import nba  # noqa: E402
import nba_market_eval as me  # noqa: E402
import nba_props_eval as pe  # noqa: E402

games = me.load(); me.rest_features(games); me.walk_forward(games)
tid = {t["name"]: t["id"] for t in nba._team_info().values()}
by_id = {}
for g in games:
    g["home_id"] = tid.get(g["home"]); by_id[g["espn_id"]] = g
rec = {s: [r for r in pe.records(s, by_id) if r["kind"] == "reg"] for s in (2025, 2026)}
pooled = rec[2025] + rec[2026]
out = {"measured": dt.date.today().isoformat(),
       "source": "ESPN game logs, product projection (backend/nba._blend_stats with the matchup scaling), walk-forward",
       "sample": {nba.season_label(s): {"player_games": len(rs), "players": len({r["aid"] for r in rs})} for s, rs in rec.items()},
       "stats": {}}
for k in pe.STATS:
    row = {}
    for lab, rs in (("pooled", pooled), ("2024-25", rec[2025]), ("2025-26", rec[2026])):
        d = pe.fit_dispersion(rs, k)
        row[lab] = {"nb_phi": round(d["nb1"], 3), "normal_var_intercept": round(d["curve"][0], 3), "normal_var_slope": round(d["curve"][1], 3),
                    "skew": round(d["skew"], 3),
                    "level": round(float(sum(r["act"][k] for r in rs) / sum(r["mean"][k] for r in rs)), 4)}
    out["stats"][k] = row
ok = lambda r: r["min_last3"] is not None and r["n_cur"] >= 5 and r["min_proj"] > 0
for lab, rs in (("pooled", pooled), ("2024-25", rec[2025]), ("2025-26", rec[2026])):
    R = [r for r in rs if ok(r)]
    gap = np.array([r["min_last3"] - r["min_proj"] for r in R]); miss = np.array([r["min_act"] - r["min_proj"] for r in R])
    out.setdefault("role_change_slope", {})[lab] = round(float((gap @ miss) / (gap @ gap)), 3)
(ROOT / "data" / "nba" / "props_fit.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
