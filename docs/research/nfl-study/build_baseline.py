"""Build data/nfl/games.csv: a trimmed copy of the nflverse games file.

Source: https://github.com/nflverse/nfldata/raw/master/data/games.csv
Usage:  python build_baseline.py [path-to-a-downloaded-copy]
With no argument the file is downloaded. Only the columns the product reads are kept;
integer-valued columns are written without a trailing ".0" to keep the file small.
"""
import io
import os
import sys

import pandas as pd
import requests

URL = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.abspath(os.path.join(HERE, "..", "..", "..", "data", "nfl", "games.csv"))

KEEP = [
    "game_id", "season", "game_type", "week", "gameday", "weekday", "gametime",
    "away_team", "away_score", "home_team", "home_score", "location", "result", "total", "overtime",
    "espn", "away_rest", "home_rest",
    "away_moneyline", "home_moneyline", "spread_line", "away_spread_odds", "home_spread_odds",
    "total_line", "under_odds", "over_odds",
    "div_game", "roof", "temp", "wind",
    "away_qb_id", "home_qb_id", "away_qb_name", "home_qb_name",
]
INTS = ["away_score", "home_score", "result", "total", "overtime", "away_moneyline", "home_moneyline",
        "away_spread_odds", "home_spread_odds", "under_odds", "over_odds", "temp", "wind"]


def main():
    if len(sys.argv) > 1:
        raw = pd.read_csv(sys.argv[1])
    else:
        r = requests.get(URL, timeout=60)
        r.raise_for_status()
        raw = pd.read_csv(io.StringIO(r.text))
    d = raw[KEEP].copy()
    for c in INTS:
        assert ((d[c].dropna() % 1) == 0).all(), c
        d[c] = d[c].astype("Int64")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    d.to_csv(OUT, index=False)
    played = d[d.home_score.notna()]
    print("rows", len(d), "played", len(played), "last played", played.gameday.max(),
          "bytes", os.path.getsize(OUT))


if __name__ == "__main__":
    main()
