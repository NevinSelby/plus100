"""NFL: team and quarterback ratings fitted from the nflverse games file, priced
through a margin distribution that knows the key numbers.

Everything is refitted from data/nfl/games.csv at build: there are no stored
coefficients. The file carries every game since 1999 with the closing spread
and total, rest days, roof, wind and starting quarterbacks, and the lines and
projected starters of the games still to be played.

What the evidence says (docs/research/nfl.md), and so what this module does:
  - The closing line beats any scores-based model, and the model adds nothing
    measurable beside it. When a market line exists the page prices from the
    market, moved toward the model only by the weight the model's walk-forward
    record has earned. The model is the price when no line exists and a second
    opinion otherwise. A model-versus-market gap is never called an edge.
  - Margins land on 3 and 7 far more often than a smooth curve says. Every
    spread, alternate line, moneyline and teaser probability comes from a
    distribution reweighted by key-number multipliers fitted on the last ten
    seasons.

Sign convention: margin = home minus away, and a positive spread means the home
side is favoured by that many points (as in the file). A sportsbook's home
handicap is the negative of that number.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from . import analysis, edge, espn, margin, stats

DATA = Path(__file__).resolve().parent.parent / "data" / "nfl"
GAMES = DATA / "games.csv"
TEAMS_FILE = DATA / "teams.json"            # last good ESPN team list (names, logos, colours)
ETAG_FILE = DATA / "etag.txt"
PROPS_FIT = DATA / "props_fit.json"         # measured prop distributions: written by docs/research/nfl_props_study.py
FIT_FILE = DATA / "fit.json"                # fitted constants and the report card: written offline by `python -m backend.fit`
SOURCE = "https://github.com/nflverse/nfldata/raw/master/data/games.csv"
ESPN_NFL = f"{espn.SITE}/football/nfl"
COLUMNS = ["game_id", "season", "game_type", "week", "gameday", "weekday", "gametime", "away_team", "away_score",
           "home_team", "home_score", "location", "result", "total", "overtime", "espn", "away_rest", "home_rest",
           "away_moneyline", "home_moneyline", "spread_line", "away_spread_odds", "home_spread_odds", "total_line",
           "under_odds", "over_odds", "div_game", "roof", "temp", "wind", "away_qb_id", "home_qb_id",
           "away_qb_name", "home_qb_name"]
FRANCHISE = {"OAK": "LV", "SD": "LAC", "STL": "LA"}        # relocations: one rating per franchise
ESPN_ABBR = {"WSH": "WAS", "LAR": "LA"}                    # ESPN's abbreviations that differ from the file's
EASTERN = ZoneInfo("America/New_York")                     # the file's kick-off times are US Eastern

# Modelling choices that cannot be fitted from the file (each is an assumption,
# stated in the report card): ratings are fitted from 2002 (32 teams since
# then); the spread of results and the key-number weights use the last ten
# seasons (the extra-point rule changed in 2015); rest differences are capped
# at seven days; wind counts from 10 mph.
FIT_FROM, WINDOW, EVAL_FROM, REST_CAP, WIND_FROM = 2002, 10, 2015, 7, 10.0
# Search ranges for the fit (coordinate descent on squared error over past
# games). These are candidates, not answers: the fit picks among them.
RANGES = {
    "k": [0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10],       # team rating gain per game
    "R": [0.2, 0.3, 0.4, 0.5, 0.6],                        # share of a team's rating lost between seasons
    "kq": [0.0, 0.01, 0.02, 0.03, 0.04, 0.06],             # quarterback rating gain per game
    "Rq": [0.0, 0.1, 0.25, 0.4],                           # share of a quarterback's rating lost between seasons
    "q0": [0.0, -1.0, -2.0, -3.0, -4.0],                   # rating of a quarterback with no starts yet
    "cap": [21.0, 28.0, 35.0, 99.0],                       # margin cap used in the update (blowouts)
    "kh": [0.0, 0.00025, 0.0005, 0.001, 0.002, 0.004],     # gain of the moving home-field estimate
}
START = {"k": 0.06, "R": 0.4, "kq": 0.02, "Rq": 0.1, "q0": -1.0, "cap": 28.0, "kh": 0.001}
T_RANGES = {"k": [0.02, 0.03, 0.04, 0.05, 0.06], "R": [0.2, 0.3, 0.4, 0.5, 0.6], "kmu": [0.001, 0.002, 0.005, 0.01]}
T_START = {"k": 0.04, "R": 0.4, "kmu": 0.002}

BANDS = [(1, 3), (4, 7), (8, 14), (15, None)]              # one score, one touchdown, two scores, more
KEY_MARGINS = (3, 7, 6, 10, 14, 4, 1, 17)
TEASER_POINTS = 6.0
GAP_FLAG = 3.0                                             # model-versus-close gap whose record is reported

_lock = threading.Lock()
_model: dict | None = None


# ------------------------------------------------------------------ data
def load_games() -> pd.DataFrame:
    d = pd.read_csv(GAMES, usecols=COLUMNS)
    d["home"] = d.home_team.replace(FRANCHISE)
    d["away"] = d.away_team.replace(FRANCHISE)
    d["neutral"] = (d.location == "Neutral").astype(int)
    d["date"] = pd.to_datetime(d.gameday)
    d["played"] = d.home_score.notna()
    d["result"] = d.home_score - d.away_score
    d["total"] = d.home_score + d.away_score
    d["rest"] = (d.home_rest - d.away_rest).clip(-REST_CAP, REST_CAP).astype(float)
    d["indoor"] = d.roof.isin(["dome", "closed"]).astype(float)
    d["wind_known"] = d.wind.notna() & (d.indoor == 0)
    d["windx"] = np.where(d.wind_known, (d.wind.fillna(0) - WIND_FROM).clip(lower=0), 0.0)
    return d.sort_values(["date", "gametime", "game_id"]).reset_index(drop=True)


class _Arrays:
    """Plain lists for the sequential rating passes (much faster than frame access)."""

    def __init__(self, d: pd.DataFrame):
        self.n = len(d)
        self.H, self.A, self.S = d.home.tolist(), d.away.tolist(), d.season.tolist()
        self.N, self.P = d.neutral.tolist(), d.played.tolist()
        self.M, self.T = d.result.fillna(0.0).tolist(), d.total.fillna(0.0).tolist()
        self.D = d.gameday.tolist()
        self.HQ = [q if isinstance(q, str) else None for q in d.home_qb_id.tolist()]
        self.AQ = [q if isinstance(q, str) else None for q in d.away_qb_id.tolist()]
        first = d[d.played & (d.season <= d.season.min() + 2)]
        self.hfa0 = float(first[first.neutral == 0].result.mean())    # starting home field: the first three seasons
        self.mu0 = float(first.total.mean())


def _margin_pass(a: _Arrays, k, R, kq, Rq, q0, cap, kh, state: bool = False):
    """Team rating + quarterback rating, both in points, plus a slowly moving
    home-field term. The value written for each game uses only earlier games,
    so the output is walk-forward. With state=True also returns the final
    ratings and each team's rating history."""
    r: dict = {}
    qv: dict = {}
    hist: dict = {}
    hfa, last = a.hfa0, None
    out = np.zeros(a.n)
    for i in range(a.n):
        if a.S[i] != last:
            if last is not None:
                for t in r:
                    r[t] *= 1.0 - R
                for t in qv:
                    qv[t] *= 1.0 - Rq
            last = a.S[i]
        h, aw, hq, aq = a.H[i], a.A[i], a.HQ[i], a.AQ[i]
        rh, ra = r.get(h, 0.0), r.get(aw, 0.0)
        known = hq is not None and aq is not None
        qh, qa = (qv.get(hq, q0), qv.get(aq, q0)) if known else (0.0, 0.0)
        pred = rh + qh - ra - qa + (0.0 if a.N[i] else hfa)
        out[i] = pred
        if not a.P[i]:
            continue
        err = max(-cap, min(cap, a.M[i])) - pred
        r[h], r[aw] = rh + k * err, ra - k * err
        if known and kq:
            qv[hq], qv[aq] = qh + kq * err, qa - kq * err
        if not a.N[i]:
            hfa += kh * err
        if state:
            hist.setdefault(h, []).append((a.D[i], round(r[h], 2)))
            hist.setdefault(aw, []).append((a.D[i], round(r[aw], 2)))
    return (out, r, qv, hfa, hist) if state else out


def _total_pass(a: _Arrays, k, R, kmu, state: bool = False):
    """Team total-points tendency: expected total = league level + home + away."""
    t: dict = {}
    mu, last = a.mu0, None
    out = np.zeros(a.n)
    for i in range(a.n):
        if a.S[i] != last:
            if last is not None:
                for x in t:
                    t[x] *= 1.0 - R
            last = a.S[i]
        h, aw = a.H[i], a.A[i]
        th, ta = t.get(h, 0.0), t.get(aw, 0.0)
        out[i] = mu + th + ta
        if not a.P[i]:
            continue
        err = a.T[i] - out[i]
        t[h], t[aw] = th + k * err, ta + k * err
        mu += kmu * err
    return (out, t, mu) if state else out


def _descend(fn, ranges: dict, start: dict, y, mask, cache: dict):
    """Coordinate descent over the candidate lists: (best parameters, predictions)."""
    def loss(p):
        key = tuple(p[n] for n in ranges)
        if key not in cache:
            cache[key] = fn(**p)
        return float(np.mean((y[mask] - cache[key][mask]) ** 2)), cache[key]

    best = dict(start)
    best_loss, best_pred = loss(best)
    for _ in range(6):
        improved = False
        for name, cands in ranges.items():
            for c in cands:
                if c == best[name]:
                    continue
                trial = {**best, name: c}
                trial_loss, pred = loss(trial)
                if trial_loss < best_loss - 1e-9:
                    best, best_loss, best_pred, improved = trial, trial_loss, pred, True
        if not improved:
            break
    return best, best_pred


def _fit(d: pd.DataFrame, a: _Arrays, upto: int | None, caches: tuple[dict, dict]) -> dict:
    """Fit everything on the played games of seasons before `upto` (None = all)."""
    S, P = d.season.values, d.played.values
    res, tot = d.result.fillna(0).values, d.total.fillna(0).values
    tr = P & (S >= FIT_FROM) & ((S < upto) if upto else True)
    mp, base = _descend(lambda **p: _margin_pass(a, **p), RANGES, START, res, tr, caches[0])
    rest = d.rest.values
    rest_coef = float(np.dot(rest[tr], (res - base)[tr]) / np.dot(rest[tr], rest[tr]))
    margin_pred = base + rest_coef * rest
    tp, tbase = _descend(lambda **p: _total_pass(a, **p), T_RANGES, T_START, tot, tr, caches[1])
    indoor, windx = d.indoor.values, d.windx.values
    trw = tr & (d.wind_known.values | (indoor == 1))
    X = np.column_stack([np.ones(len(d)), indoor, windx])
    total_coef = np.linalg.lstsq(X[trw], (tot - tbase)[trw], rcond=None)[0]
    total_pred = tbase + total_coef[0] + total_coef[1] * indoor + total_coef[2] * windx
    last = int(S[tr].max())
    recent = tr & (S > last - WINDOW) & d.spread_line.notna().values & d.total_line.notna().values
    sp, tl = d.spread_line.values, d.total_line.values
    sigma_market = float(np.sqrt(np.mean((res - sp)[recent] ** 2)))
    return {
        "mp": mp, "tp": tp, "rest_coef": rest_coef, "total_coef": [float(x) for x in total_coef],
        "margin_pred": margin_pred, "total_pred": total_pred, "window": (last - WINDOW + 1, last),
        "sigma_market": sigma_market, "sigma_model": float(np.sqrt(np.mean((res - margin_pred)[recent] ** 2))),
        "sigma_total_market": float(np.sqrt(np.mean((tot - tl)[recent] ** 2))),
        "sigma_total_model": float(np.sqrt(np.mean((tot - total_pred)[recent] ** 2))),
        "weights": stats.fit_key_weights([int(x) for x in res[recent]], [float(x) for x in sp[recent]], sigma_market),
        "n_train": int(tr.sum()), "n_recent": int(recent.sum()),
    }


def _evaluate(d: pd.DataFrame, a: _Arrays, caches: tuple[dict, dict]) -> dict:
    """Walk-forward from EVAL_FROM: each season is predicted with ratings,
    parameters, spreads and key weights taken from earlier seasons only."""
    S, P = d.season.values, d.played.values
    rows = {"res": [], "tot": [], "sp": [], "tl": [], "mm": [], "mt": [], "pm": [], "pk": []}
    last_season = int(d[d.played].season.max())
    for season in range(EVAL_FROM, last_season + 1):
        f = _fit(d, a, season, caches)
        te = P & (S == season) & d.spread_line.notna().values & d.total_line.notna().values
        q = d[te]
        rows["res"] += q.result.tolist()
        rows["tot"] += q.total.tolist()
        rows["sp"] += q.spread_line.tolist()
        rows["tl"] += q.total_line.tolist()
        rows["mm"] += f["margin_pred"][te].tolist()
        rows["mt"] += f["total_pred"][te].tolist()
        for mu_model, line in zip(f["margin_pred"][te], q.spread_line):
            rows["pm"].append(stats.win_probability(stats.margin_pmf(mu_model, f["sigma_model"], f["weights"], True)))
            rows["pk"].append(stats.win_probability(stats.margin_pmf(line, f["sigma_market"], f["weights"], True)))
    res, sp, mm = rows["res"], rows["sp"], rows["mm"]
    decided = [i for i, r in enumerate(res) if r != 0]
    won = [1 if res[i] > 0 else 0 for i in decided]
    pm, pk = [rows["pm"][i] for i in decided], [rows["pk"][i] for i in decided]
    n = len(res)
    w_model, _w_line, _c = stats.ols_two(res, mm, sp)
    w_total, _wl, _c = stats.ols_two(rows["tot"], rows["mt"], rows["tl"])
    gap = [(m - s, r - s) for m, s, r in zip(mm, sp, res) if abs(m - s) >= GAP_FLAG]
    wins = sum(1 for g, e in gap if g * e > 0)
    losses = sum(1 for g, e in gap if g * e < 0)
    return {
        "window": f"{EVAL_FROM} to {last_season} seasons, walk-forward", "n": n,
        "accuracy": sum((p > 0.5) == bool(o) for p, o in zip(pm, won)) / len(won),
        "accuracy_market": sum((p > 0.5) == bool(o) for p, o in zip(pk, won)) / len(won),
        "brier": stats.brier(pm, won), "brier_market": stats.brier(pk, won),
        "mae": sum(abs(r - m) for r, m in zip(res, mm)) / n, "mae_market": sum(abs(r - s) for r, s in zip(res, sp)) / n,
        "total_mae": sum(abs(t - m) for t, m in zip(rows["tot"], rows["mt"])) / n,
        "total_mae_market": sum(abs(t - m) for t, m in zip(rows["tot"], rows["tl"])) / n,
        "model_weight": w_model, "model_weight_total": w_total,
        "gap_wins": wins, "gap_losses": losses,
        "noise": float(np.median(np.abs(np.array(mm) - np.array(sp)))),
        "noise_total": float(np.median(np.abs(np.array(rows["mt"]) - np.array(rows["tl"])))),
        "calibration": stats.calibration(pm, won),
    }


def _measured_context(d: pd.DataFrame) -> dict:
    """Records quoted as context, measured on the whole file: teaser legs that
    cross both 3 and 7 against all other legs, and windy outdoor totals."""
    q = d[d.played & d.spread_line.notna() & (d.season >= FIT_FROM)]
    wong = [0, 0]
    other = [0, 0]
    for line, res in zip(q.spread_line, q.result):
        for side_line, side_res in ((line, res), (-line, -res)):          # the home side, then the away side
            teased = side_line - TEASER_POINTS                            # the side must now win by more than this
            if side_res == teased:
                continue
            crosses = (7.5 <= side_line <= 8.5) or (-2.5 <= side_line <= -1.5)
            bucket = wong if crosses else other
            bucket[0] += side_res > teased
            bucket[1] += 1
    w = d[d.played & d.total_line.notna() & (d.indoor == 0) & (d.wind >= 15)]
    under = int((w.total < w.total_line).sum())
    over = int((w.total > w.total_line).sum())
    return {"wong": {"wins": int(wong[0]), "n": int(wong[1])}, "other_legs": {"wins": int(other[0]), "n": int(other[1])},
            "wind_under": {"wins": under, "n": under + over}}


def _cards() -> dict[str, dict]:
    """abbr (the file's) -> team card, from ESPN with the last good copy on disk."""
    data = espn.get(f"{ESPN_NFL}/teams", ttl=24 * 3600)
    try:
        teams = [t["team"] for t in data["sports"][0]["leagues"][0]["teams"]]
        cards = {ESPN_ABBR.get(t["abbreviation"], t["abbreviation"]): {
            "id": t["displayName"], "name": t["displayName"], "abbr": t["abbreviation"], "espn_id": str(t["id"]),
            "logo": (t.get("logos") or [{}])[0].get("href"),
            "color": f"#{t['color']}" if t.get("color") else None,
            "alt": f"#{t['alternateColor']}" if t.get("alternateColor") else None} for t in teams}
        TEAMS_FILE.write_text(json.dumps(cards))
        return cards
    except (TypeError, KeyError, IndexError, OSError):
        try:
            return json.loads(TEAMS_FILE.read_text())
        except (OSError, ValueError):
            return {}


def fit_all() -> dict:
    """Everything slow: the parameter search on all seasons and the
    walk-forward replay behind the report card. Seconds on a laptop, minutes
    on a small host, so it runs offline and its result ships as FIT_FILE."""
    d = load_games()
    a = _Arrays(d)
    caches: tuple[dict, dict] = ({}, {})
    ev = _evaluate(d, a, caches)
    f = _fit(d, a, None, caches)
    return {**{k: f[k] for k in ("mp", "tp", "rest_coef", "total_coef", "sigma_market", "sigma_model", "sigma_total_market",
                                 "sigma_total_model", "n_train", "n_recent")},
            "window": list(f["window"]), "weights": {str(k): v for k, v in f["weights"].items()}, "eval": ev,
            "fitted": dt.date.today().isoformat()}


def _stored_fit() -> dict:
    """The shipped fit; fitted here only when the file is missing (a fresh checkout)."""
    try:
        f = json.loads(FIT_FILE.read_text())
    except (OSError, ValueError):
        f = fit_all()
    return {**f, "weights": {int(k): v for k, v in f["weights"].items()}}


def build() -> dict:
    """The live model: the stored constants, and ratings replayed through
    every game in the file (two fast passes), so each new result moves them."""
    d = load_games()
    a = _Arrays(d)
    f = _stored_fit()
    ev = f["eval"]
    _out, r, qv, hfa, hist = _margin_pass(a, state=True, **f["mp"])
    _tout, t, mu_t = _total_pass(a, state=True, **f["tp"])
    played = d[d.played]
    season = int(d.season.max())
    cur = played[played.season == season]
    record: dict = {}
    for h, aw, res in zip(cur.home, cur.away, cur.result):
        for team, sign in ((h, 1), (aw, -1)):
            rec = record.setdefault(team, [0, 0, 0])
            rec[0 if res * sign > 0 else 1 if res * sign < 0 else 2] += 1
    starts: dict = {}
    last_start: dict = {}
    last_played: dict = {}
    roof: dict = {}
    for row in played.itertuples():
        for team, qid, qname in ((row.home, row.home_qb_id, row.home_qb_name), (row.away, row.away_qb_id, row.away_qb_name)):
            last_played[team] = row.gameday
            if isinstance(qid, str):
                last_start[team] = (qid, qname)
                if row.season == season:
                    starts.setdefault(team, {}).setdefault(qid, 0)
                    starts[team][qid] += 1
        if not row.neutral:
            roof[row.home] = row.indoor
    cards = _cards()
    for abbr in r:
        cards.setdefault(abbr, {"id": abbr, "name": abbr, "abbr": abbr, "logo": None, "color": None, "alt": None})
    # the model has earned a place in the price only if its weight beside the line is clearly positive
    model_weight = max(0.0, min(1.0, ev["model_weight"]))
    total_weight = max(0.0, min(1.0, ev["model_weight_total"]))
    return {
        "d": d, "fit": f, "eval": ev, "r": r, "qv": qv, "hfa": hfa, "t": t, "mu_t": mu_t, "hist": hist,
        "cards": cards, "by_name": {c["name"].lower(): ab for ab, c in cards.items()},
        "record": {tm: f"{w}-{l}" + (f"-{ti}" if ti else "") for tm, (w, l, ti) in record.items()},
        "primary": {tm: max(s, key=s.get) for tm, s in starts.items()}, "last_start": last_start,
        "last_played": last_played, "roof": roof, "context": _measured_context(d),
        "model_weight": model_weight, "total_weight": total_weight, "season": season,
        "props_fit": json.loads(PROPS_FIT.read_text()),
        # last season's points a game per team: the scale a team's implied points are read against (as in the props study)
        "rate_prev": pd.concat([played[played.season == season - 1][["home", "home_score"]].set_axis(["t", "p"], axis=1),
                                played[played.season == season - 1][["away", "away_score"]].set_axis(["t", "p"], axis=1)]).groupby("t").p.mean().to_dict(),
        "data_from": str(played.gameday.min()), "data_to": str(played.gameday.max()), "n_games": int(len(played)),
    }


def model(force: bool = False) -> dict:
    global _model
    with _lock:
        if _model is None or force:
            _model = build()
        return _model


def _drop_model() -> None:
    """Forget the built model: the next request rebuilds it from the files."""
    global _model
    with _lock:
        _model = None


def refresh() -> bool:
    """Re-download the games file when it has changed (conditional GET). The
    model is rebuilt on the next request. The stored file survives any failure."""
    try:
        etag = ETAG_FILE.read_text().strip() if ETAG_FILE.exists() else ""
        r = requests.get(SOURCE, headers={"If-None-Match": etag} if etag else {}, timeout=40)
        if r.status_code != 200 or len(r.content) < 200_000:
            return False
        fresh = pd.read_csv(pd.io.common.BytesIO(r.content), usecols=COLUMNS)[COLUMNS]
        if len(fresh) < 7000:
            return False
        fresh.to_csv(GAMES, index=False)
        ETAG_FILE.write_text(r.headers.get("ETag", ""))
    except (requests.RequestException, ValueError, OSError):
        return False
    _drop_model()
    return True


# ------------------------------------------------------------------ lookups
def _resolve(name: str, m: dict) -> str:
    """A team id, name or abbreviation -> the file's abbreviation. KeyError if unknown."""
    key = (name or "").strip()
    if key.upper() in m["cards"]:
        return key.upper()
    return m["by_name"][key.lower()]


def _rating_text(x: float) -> str:
    return f"{x:+.1f} pts"


def _card(abbr: str, m: dict) -> dict:
    rating = m["r"].get(abbr, 0.0)
    return {**{k: v for k, v in m["cards"][abbr].items() if k != "espn_id"}, "elo": round(rating, 1), "rating_text": _rating_text(rating),
            "record": m["record"].get(abbr)}


def teams() -> list[dict]:
    m = model()
    return sorted((_card(ab, m) for ab in m["r"] if ab in m["cards"]), key=lambda c: c["name"])


def _kickoff(gameday: str, gametime) -> str:
    hh, mm = (str(gametime).split(":") + ["0"])[:2] if isinstance(gametime, str) else ("13", "0")
    local = dt.datetime.fromisoformat(gameday).replace(hour=int(hh), minute=int(mm), tzinfo=EASTERN)
    return local.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def _book_line(row, m: dict) -> str | None:
    if pd.isna(row.spread_line):
        return None
    fav = row.home if row.spread_line >= 0 else row.away
    return f"{m['cards'][fav]['abbr']} -{abs(row.spread_line):g}" if row.spread_line else "PK"


def _next_games(m: dict) -> pd.DataFrame:
    d = m["d"]
    return d[~d.played]


def upcoming(days: int = 7) -> list[dict]:
    m = model()
    now = dt.datetime.now(dt.timezone.utc)
    out = []
    for row in _next_games(m).itertuples():
        ko = _kickoff(row.gameday, row.gametime)
        start = dt.datetime.fromisoformat(ko.replace("Z", "+00:00"))
        if not now - dt.timedelta(hours=5) <= start <= now + dt.timedelta(days=days):
            continue
        out.append({"home_id": m["cards"][row.home]["id"], "away_id": m["cards"][row.away]["id"],
                    "home": m["cards"][row.home]["name"], "away": m["cards"][row.away]["name"],
                    "home_team": _card(row.home, m), "away_team": _card(row.away, m),
                    "kickoff": ko, "date": row.gameday, "live": start <= now, "neutral": bool(row.neutral),
                    "book_line": _book_line(row, m), "book_total": None if pd.isna(row.total_line) else float(row.total_line),
                    "league": "NFL", "week": int(row.week)})
    return out


def h2h(home: str, away: str, n: int = 8) -> list[dict]:
    m = model()
    h, a = _resolve(home, m), _resolve(away, m)
    d = m["d"]
    q = d[d.played & (((d.home == h) & (d.away == a)) | ((d.home == a) & (d.away == h)))].tail(n)
    return [{"date": r.gameday, "home": m["cards"][r.home]["name"], "away": m["cards"][r.away]["name"],
             "score": f"{int(r.home_score)}-{int(r.away_score)}"} for r in q.itertuples()][::-1]


def _event_extras(espn_id) -> tuple[dict | None, dict]:
    """(injuries by ESPN team name, weather) for a scheduled game, or (None, {})
    when ESPN's game summary cannot be read."""
    if pd.isna(espn_id):
        return None, {}
    data = espn.get(f"{ESPN_NFL}/summary", ttl=1800, params={"event": int(espn_id)},
                    pick=lambda d: {"injuries": d.get("injuries"), "gameInfo": {"weather": (d.get("gameInfo") or {}).get("weather")}})
    if not data:
        return None, {}
    inj = {}
    for side in data.get("injuries") or []:
        inj[(side.get("team") or {}).get("displayName")] = [
            {"player": i.get("athlete", {}).get("displayName"),
             "pos": (i.get("athlete", {}).get("position") or {}).get("abbreviation"),
             "status": i.get("status"), "detail": (i.get("details") or {}).get("type")}
            for i in side.get("injuries") or [] if i.get("athlete")]
    w = (data.get("gameInfo") or {}).get("weather") or {}
    weather = {k: w[k] for k in ("temperature", "gust", "precipitation") if w.get(k) is not None}
    return inj, weather


# ------------------------------------------------------------------ prediction
def _devig_two(odds_a, odds_b) -> float | None:
    """No-vig probability of side a from two American prices, or None."""
    if pd.isna(odds_a) or pd.isna(odds_b):
        return None
    pa, pb = (1 / edge.american_to_decimal(float(x)) for x in (odds_a, odds_b))
    return pa / (pa + pb)


def _numbers(h: str, a: str, neutral: bool, m: dict) -> dict:
    """The model's own numbers for a pairing, and the scheduled game's facts
    (line, rest, starters, roof) when the file has it."""
    d, f = m["d"], m["fit"]
    sched = _next_games(m)
    g = sched[(sched.home == h) & (sched.away == a)]
    row = g.iloc[0] if len(g) else None
    if row is not None:
        neutral = bool(row.neutral)
        rest = float(row.rest) if not pd.isna(row.rest) else 0.0
        hq = (row.home_qb_id, row.home_qb_name) if isinstance(row.home_qb_id, str) else m["last_start"].get(h)
        aq = (row.away_qb_id, row.away_qb_name) if isinstance(row.away_qb_id, str) else m["last_start"].get(a)
        indoor = float(row.indoor)
    else:
        rest, hq, aq, indoor = 0.0, m["last_start"].get(h), m["last_start"].get(a), float(m["roof"].get(h, 0.0))
    q0 = f["mp"]["q0"]
    qh = m["qv"].get(hq[0], q0) if hq and aq else 0.0
    qa = m["qv"].get(aq[0], q0) if hq and aq else 0.0
    hfa = 0.0 if neutral else m["hfa"]
    rest_pts = f["rest_coef"] * rest
    model_mu = float(m["r"].get(h, 0.0) + qh - m["r"].get(a, 0.0) - qa + hfa + rest_pts)
    roof_pts = f["total_coef"][1] * indoor
    model_total = float(m["mu_t"] + m["t"].get(h, 0.0) + m["t"].get(a, 0.0) + f["total_coef"][0] + roof_pts)
    return {"row": row, "neutral": neutral, "rest": rest, "hq": hq, "aq": aq, "qh": qh, "qa": qa, "hfa": hfa,
            "rest_pts": rest_pts, "indoor": indoor, "roof_pts": roof_pts, "model_mu": model_mu, "model_total": model_total}


def _starter(team: str, qb, m: dict) -> dict | None:
    if not qb:
        return None
    primary = m["primary"].get(team)
    return {"name": qb[1], "pos": "QB", "status": "projected starter",
            "is_backup": bool(primary) and qb[0] != primary}


def _teaser(row, pmf_market: dict, names: tuple[str, str], m: dict) -> dict | None:
    if row is None or pd.isna(row.spread_line):
        return None
    line = float(row.spread_line)
    legs = []
    for side, team, hcap in (("home", names[0], -line), ("away", names[1], line)):
        h, a, push = stats.cover(pmf_market, -line + TEASER_POINTS) if side == "home" else stats.cover(pmf_market, -line - TEASER_POINTS)
        win = h if side == "home" else a
        to = hcap + TEASER_POINTS
        legs.append({"side": side, "team": team, "from": hcap, "to": to, "win": round(win, 4), "push": round(push, 4),
                     "crosses_3_and_7": (-8.5 <= hcap <= -7.5) or (1.5 <= hcap <= 2.5)})
    ctx = m["context"]
    return {"points": TEASER_POINTS, "legs": legs,
            "break_even": {price: round(math.sqrt(edge.american_to_decimal(float(price)) ** -1), 4) for price in ("-110", "-120", "-130")},
            "record": {"crossing_3_and_7": ctx["wong"], "other_legs": ctx["other_legs"]},
            "note": ("A two-leg teaser pays only if both legs win, so each leg must win more often than the break-even "
                     "shown for the price offered. Legs that cross both 3 and 7 are the only ones with a record near it.")}


def predict(home: str, away: str, neutral: bool = False, date=None) -> dict:
    """`date` is accepted for interface parity; the schedule in the file decides
    the game's own facts when the pairing is on it."""
    m = model()
    h, a = _resolve(home, m), _resolve(away, m)
    f, ev = m["fit"], m["eval"]
    x = _numbers(h, a, neutral, m)
    row = x["row"]
    hc, ac = _card(h, m), _card(a, m)
    hname, aname = hc["name"], ac["name"]
    line = None if row is None or pd.isna(row.spread_line) else float(row.spread_line)
    tline = None if row is None or pd.isna(row.total_line) else float(row.total_line)
    w = f["weights"]
    if line is not None:
        target = _devig_two(row.home_spread_odds, row.away_spread_odds) or 0.5
        anchored = stats.anchor_mu(line, f["sigma_market"], w, True, target)
        mu = anchored + m["model_weight"] * (x["model_mu"] - line)
        sigma = f["sigma_market"]
    else:
        anchored, mu, sigma = None, x["model_mu"], f["sigma_model"]
    total_mu = margin.best_estimate(x["model_total"], tline, m["total_weight"])
    total_sigma = f["sigma_total_market"] if tline is not None else f["sigma_total_model"]
    fields, pmf, _tpmf = margin.tables(hname, aname, mu, sigma, total_mu, total_sigma, band_edges=BANDS,
                                       spread_step=3, total_step=3, close_within=3, key_weights=w,
                                       allow_zero=True, key_margins=KEY_MARGINS)
    model_p = stats.win_probability(stats.margin_pmf(x["model_mu"], f["sigma_model"], w, True))
    market = None
    if line is not None or tline is not None:
        market = {"line": line, "total": tline, "text": _book_line(row, m), "provider": "nflverse consensus line"}
    injuries, weather = _event_extras(row.espn) if row is not None else (None, {})

    def side(card: dict, qb, rest_days) -> dict:
        return {**card, "rest_days": None if rest_days is None or pd.isna(rest_days) else int(rest_days),
                "injuries": (injuries or {}).get(card["name"], []), "injuries_unavailable": injuries is None,
                "starter": _starter(h if card is hc else a, qb, m)}

    home_blk = side(hc, x["hq"], row.home_rest if row is not None else None)
    away_blk = side(ac, x["aq"], row.away_rest if row is not None else None)
    adjustments = [
        {"key": "home_field", "label": "Home field", "value": round(x["hfa"], 2), "unit": "pts", "basis": "fitted", "applies_to": "margin"},
        {"key": "quarterback", "label": "Quarterback gap", "value": round(x["qh"] - x["qa"], 2), "unit": "pts", "basis": "fitted", "applies_to": "margin"},
        {"key": "rest", "label": "Rest edge", "value": round(x["rest_pts"], 2), "unit": "pts", "basis": "fitted", "applies_to": "margin"},
        {"key": "roof", "label": "Roof", "value": round(x["roof_pts"], 2), "unit": "pts", "basis": "fitted", "applies_to": "total"},
    ]
    gust = weather.get("gust")
    ctx = m["context"]["wind_under"]
    windy = bool(gust and gust >= 15 and not x["indoor"])
    rating_gap = m["r"].get(h, 0.0) - m["r"].get(a, 0.0)
    model_spread = f"{(hc if x['model_mu'] >= 0 else ac)['abbr']} -{abs(x['model_mu']):.1f}"
    factors = [
        analysis.factor("rating", "Team ratings", f"{hname} {_rating_text(m['r'].get(h, 0.0))}, {aname} {_rating_text(m['r'].get(a, 0.0))} against an average team",
                        "home" if rating_gap >= 0 else "away", analysis.sized(rating_gap, 2, 5), "fitted", rating_gap, "pts"),
        analysis.factor("quarterback", "Quarterbacks",
                        (f"{x['hq'][1]} ({x['qh']:+.1f}) against {x['aq'][1]} ({x['qa']:+.1f})" if x["hq"] and x["aq"] else "Starting quarterbacks are not known"),
                        "home" if x["qh"] >= x["qa"] else "away", analysis.sized(x["qh"] - x["qa"], 1, 3), "fitted", x["qh"] - x["qa"], "pts"),
        analysis.factor("home_field", "Home field", "Neutral site: no home edge" if x["neutral"] else f"Worth {x['hfa']:.1f} points this season, and falling over the years",
                        "neutral" if x["neutral"] else "home", analysis.sized(x["hfa"], 1, 2.5), "fitted", x["hfa"], "pts"),
    ]
    if abs(x["rest_pts"]) >= 0.05:
        factors.append(analysis.factor("rest", "Rest", f"{abs(x['rest']):.0f} more days of rest for {hname if x['rest'] > 0 else aname}",
                                       "home" if x["rest"] > 0 else "away", analysis.sized(x["rest_pts"], 0.5, 1.5), "fitted", x["rest_pts"], "pts"))
    if windy and ctx["n"]:
        factors.append(analysis.factor("wind", "Wind", f"Gusts of {gust:.0f} mph forecast. Outdoor games with 15+ mph wind went under the closing total in "
                                       f"{ctx['wins'] / ctx['n']:.1%} of {ctx['n']} games; this is context, not part of the number",
                                       "under", "medium", "measured"))
    for blk in (home_blk, away_blk):
        if blk["starter"] and blk["starter"]["is_backup"]:
            factors.append(analysis.factor("backup_qb", "Quarterback change", f"{blk['starter']['name']} is not the regular starter for {blk['name']} this season",
                                           "away" if blk is home_blk else "home", "medium", "reported"))
    good, bad = [], []
    (good if row is not None else bad).append("the game is on the schedule, with its line and projected starters" if row is not None
                                              else "this pairing is not on the schedule, so rest, starters and the line are unknown")
    (good if injuries is not None else bad).append("injury report read from ESPN" if injuries is not None else "injury report unavailable")
    if int(row.week) <= 3 if row is not None else False:
        bad.append("early in the season, ratings still lean on last year")
    views = [analysis.market_view("spread", model_spread, market["text"] if market and line is not None else None,
                                  None if line is None else x["model_mu"] - line, "pts", ev["noise"],
                                  pick=None if line is None else f"{(hname if x['model_mu'] > line else aname)} {(-line if x['model_mu'] > line else line):+g}"),
             analysis.market_view("total", f"{x['model_total']:.1f}", None if tline is None else f"{tline:g}",
                                  None if tline is None else x["model_total"] - tline, "pts", ev["noise_total"],
                                  pick=None if tline is None else f"{'Over' if x['model_total'] > tline else 'Under'} {tline:g}")]
    read = analysis.build(
        f"{(hname if x['model_mu'] >= 0 else aname)} by {abs(x['model_mu']):.1f} on our ratings", factors,
        ["Ratings are built from final scores only: an injury away from quarterback is not in the number.",
         "Projected starters can change before kick-off."],
        good, bad, views, record=margin.record_text(ev["gap_wins"], ev["gap_losses"], GAP_FLAG),
        model_beats_market=m["model_weight"] > 0.25)
    priced_from = ("the market line, moved toward our ratings by the weight their record has earned "
                   f"({m['model_weight']:.0%})" if line is not None else "our ratings, because no market line is posted")
    explain = [
        {"title": "Ratings", "text": f"Each team and each quarterback carries a rating in points, updated after every game by how far the result was from "
                                     f"expected. {hname} {_rating_text(m['r'].get(h, 0.0))} with {x['hq'][1] if x['hq'] else 'an unknown starter'} "
                                     f"({x['qh']:+.1f}); {aname} {_rating_text(m['r'].get(a, 0.0))} with {x['aq'][1] if x['aq'] else 'an unknown starter'} ({x['qa']:+.1f})."},
        {"title": "Home field and rest", "text": f"Home field is worth {x['hfa']:.1f} points here (it is fitted and has fallen from about three points to under two), "
                                                 f"and the rest difference {x['rest_pts']:+.1f}. Our ratings make it {model_spread}."},
        {"title": "The market", "text": (f"The books have {market['text']}" + (f" with a total of {tline:g}" if tline is not None else "") + ". " if market else "No line is posted for this pairing. ")
                                        + f"Replayed since {EVAL_FROM}, the closing spread missed by {ev['mae_market']:.1f} points on average and our ratings by {ev['mae']:.1f}; "
                                          f"beside the line our number earned a weight of {ev['model_weight']:.2f}. So this page prices from {priced_from}."},
        {"title": "From a number to chances", "text": f"Results scatter around the number by about {sigma:.1f} points, and they land on 3 and 7 far more often than a smooth curve says. "
                                                      f"The curve is reweighted by how often each margin has really occurred over the last {WINDOW} seasons: here the game ends exactly 3 apart "
                                                      f"{fields['key_numbers'][0]['prob']:.1%} of the time and 7 apart {fields['key_numbers'][1]['prob']:.1%}. "
                                                      f"Summing that curve gives {fields['win_prob']['home']:.1%} for {hname} and every spread and band on this page."},
        {"title": "The total", "text": f"Each side's scoring tendency and the roof give {x['model_total']:.1f} points on our numbers"
                                       + (f"; the books' total is {tline:g}, and totals scatter around it by about {total_sigma:.1f} points." if tline is not None else f", scattering by about {total_sigma:.1f} points.")},
        {"title": "How good is this?", "text": f"Over {ev['n']:,} games replayed without peeking ({ev['window']}), our ratings picked {ev['accuracy']:.1%} of winners and the closing line "
                                               f"{ev['accuracy_market']:.1%}. The model is a sound description of the teams, not a way to beat the closing number."},
    ]
    caveats = []
    if row is None:
        caveats.append("This pairing is not on the schedule: the numbers use current ratings, each side's latest starter and no rest difference.")
    if weather:
        caveats.append("Weather is shown as context; wind and temperature are not part of the projected total because no forecast history exists to fit them on.")
    out = {
        "sport": "nfl", "league": "NFL", "market": market, "home": home_blk, "away": away_blk,
        "neutral_venue": x["neutral"], "date": row.gameday if row is not None else None,
        **fields, "half_time": None, "basis": "market" if line is not None else "model",
        "model_view": {"margin": round(x["model_mu"], 1), "total": round(x["model_total"], 1), "home_win": round(model_p, 4), "spread": model_spread},
        "adjustments": adjustments,
        "inputs": {"rating_gap": round(rating_gap, 2), "home_field_pts": round(x["hfa"], 2), "rest_adjust": round(x["rest_pts"], 2),
                   "qb_adjust": round(x["qh"] - x["qa"], 2), "sd_margin": round(sigma, 1), "sd_total": round(total_sigma, 1),
                   "model_weight": round(m["model_weight"], 3), "seasons": m["season"] - FIT_FROM + 1, "games": m["n_games"]},
        "explain": explain, "analysis": read, "weather": weather or None,
        "teaser": _teaser(row, stats.margin_pmf(anchored, f["sigma_market"], w, True) if anchored is not None else {}, (hname, aname), m),
        "elo_history": {"home": m["hist"].get(h, [])[-40:], "away": m["hist"].get(a, [])[-40:]},
        "h2h": h2h(h, a), "caveats": caveats,
    }
    if out["teaser"] is None:
        del out["teaser"]
    return out


# ------------------------------------------------------------------ market and reports
def grade_odds(key: str | None = None) -> dict:
    """The NFL Edge board: every posted moneyline, spread and total against the
    sharp-weighted fair price, with the model as a second opinion."""
    m = model()
    f = m["fit"]
    weight = {"h2h": 1.0 - m["model_weight"], "spreads": 1.0 - m["model_weight"], "totals": 1.0 - m["total_weight"], "*": 1.0}

    def per_event(ev: dict) -> dict | None:
        try:
            h, a = _resolve(ev.get("home_team"), m), _resolve(ev.get("away_team"), m)
        except KeyError:
            return None
        x = _numbers(h, a, False, m)
        pmf = stats.margin_pmf(x["model_mu"], f["sigma_model"], f["weights"], True)
        tpmf = stats.total_pmf(x["model_total"], f["sigma_total_model"])
        return margin.edge_spec(ev["home_team"], ev["away_team"], pmf, tpmf, sigma=f["sigma_market"],
                                total_sigma=f["sigma_total_market"], market_weight=weight, key_weights=f["weights"],
                                allow_zero=True, extra={"home_id": m["cards"][h]["id"], "away_id": m["cards"][a]["id"]})

    return edge.edges("nfl", ["americanfootball_nfl"], "h2h,spreads,totals", key, per_event=per_event, window_h=7 * 24)


# ------------------------------------------------------------------ player props
# stat -> (column label, usage field that makes a game count, least usage, ESPN prop type id, sportsbook market key)
PROPS = {"passing_yards": ("PASS", "passingAttempts", 10, "8", "player_pass_yds"),
         "rushing_yards": ("RUSH", "rushingAttempts", 1, "12", "player_rush_yds"),
         "receiving_yards": ("REC YDS", "receivingTargets", 1, "13", "player_reception_yds"),
         "receptions": ("REC", "receivingTargets", 1, "14", "player_receptions")}
WIND_GUST = 25       # forecast gust (mph) treated as a 15+ mph wind game: the one assumption here, ESPN's forecast gives gusts only
ESPN_FIELD = {"passing_yards": "passingYards", "rushing_yards": "rushingYards", "receiving_yards": "receivingYards", "receptions": "receptions"}
_QS = [i / 100 for i in range(1, 100)]


def _ew(values: list[float], half_life: float) -> float:
    n = len(values)
    w = 0.5 ** ((n - 1 - np.arange(n)) / half_life)
    return float((w * np.array(values)).sum() / w.sum())


def _project(cur: list[float], prev: list[float], f: dict, min_games: int) -> float | None:
    """This season's weighted mean shrunk toward last season's: the projection
    the props study measured, with its fitted half-life and prior."""
    if len(cur) + len(prev) < min_games:
        return None
    if cur and prev:
        w = len(cur) / (len(cur) + f["prior_games"])
        return w * _ew(cur, f["half_life"]) + (1 - w) * _ew(prev, f["half_life"])
    return _ew(cur or prev, f["half_life"])


def _prop_grid(mean: float, f: dict) -> list[float]:
    """The measured spread of actual / projection for a projection of this size."""
    return f["ratio_quantiles"][0 if mean < f["bucket_cuts"][0] else 1 if mean < f["bucket_cuts"][1] else 2]


def _prop_over(mean: float, line: float, f: dict) -> float:
    """P(over the line), read from the measured ratio distribution."""
    return 1 - float(np.interp(line / mean, _prop_grid(mean, f), _QS, left=0.0, right=1.0))


def player_props(home: str, away: str, date=None) -> dict:
    """Passing, rushing and receiving yards and receptions for each side's
    quarterback and leading runners and receivers, from their game logs, each
    priced at the sportsbook's line when ESPN lists one."""
    m = model()
    h, a = _resolve(home, m), _resolve(away, m)
    p = predict(home, away)
    fit = m["props_fit"]
    nums = _numbers(h, a, False, m)
    row = nums["row"]
    gust = (p.get("weather") or {}).get("gust")
    windy = bool(gust and gust >= WIND_GUST and not nums["indoor"])
    book = espn.prop_lines("football/leagues/nfl", str(int(row.espn)), {v[3]: k for k, v in PROPS.items()}) if row is not None and not pd.isna(row.espn) else {}
    mk = p["market"]
    implied = {}
    if mk and mk["line"] is not None and mk["total"] is not None:
        implied = {h: mk["total"] / 2 + mk["line"] / 2, a: mk["total"] / 2 - mk["line"] / 2}

    def side(team: str, block: dict) -> dict:
        tid = m["cards"][team].get("espn_id")
        roster = espn.nfl_roster(tid) if tid else None
        lead = espn.nfl_leaders(tid, m["season"]) if tid else None
        if not roster or not lead:
            return {"name": block["name"], "players": [], "problem": "the roster or the season leaders could not be read from ESPN"}
        status = {i["player"]: i.get("status") or "" for i in block.get("injuries") or []}
        starter = (block.get("starter") or {}).get("name")
        qb = next((i for i, x in roster.items() if x["name"] == starter and x["pos"] == "QB"), None) or next(iter(lead.get("passingYards") or []), None)
        ids = list(dict.fromkeys([qb] + (lead.get("rushingYards") or [])[:2] + (lead.get("receivingYards") or [])[:5]))
        ids = [i for i in ids if i in roster and status.get(roster[i]["name"], "").lower() != "out"
               and (roster[i]["pos"] != "QB" or i == qb)]          # a quarterback who is not starting is not expected to play
        with ThreadPoolExecutor(max_workers=8) as ex:
            logs = list(ex.map(lambda i: (espn.nfl_gamelog(i, m["season"]), espn.nfl_gamelog(i, m["season"] - 1)), ids))
        scale = implied.get(team, 0) / m["rate_prev"].get(team, 0) if implied and m["rate_prev"].get(team) else 1.0
        scale = min(max(scale, 0.8), 1.25)
        players = []
        for i, (cur, prev) in zip(ids, logs):
            if cur is None:
                continue                                  # ESPN could not be reached for this player
            stats_ = {}
            for stat, (_label, usage, least, _tid, _mkt) in PROPS.items():
                if stat == "passing_yards" and i != qb:
                    continue
                f = fit["stats"][stat]
                played = lambda logs_: [g.get(ESPN_FIELD[stat], 0.0) for g in logs_ or [] if g.get(usage, 0.0) >= least]
                mean = _project(played(cur), played(prev), f, fit["min_games"])
                if mean is None:
                    continue
                mean *= scale ** f["matchup_exponent"] * (f["wind_15"]["factor"] if windy else 1.0)
                if mean < f["floor"]:
                    continue                              # too small a role for a line to mean anything
                line = book.get((i, stat))
                grid = _prop_grid(mean, f)
                use = line if line is not None else math.floor(mean) + 0.5
                over = _prop_over(mean, use, f)
                stats_[stat] = {"mean": round(mean, 1), "line": use, "line_source": "book" if line is not None else "model",
                                "over": round(over, 4), "under": round(1 - over, 4),
                                "low": round(mean * grid[24], 1), "high": round(mean * grid[74], 1)}
            if stats_:
                players.append({"name": roster[i]["name"], "pos": roster[i]["pos"], "headshot": roster[i]["img"], "games": len(cur) + len(prev or []),
                                "games_this_season": len(cur), "status": status.get(roster[i]["name"]) or None, "stats": stats_})
        return {"name": block["name"], "players": players, "problem": None, "factors": {"team_points": round(scale, 3)}}

    sides = {"home": side(h, p["home"]), "away": side(a, p["away"])}
    tested = {k: v["test"] for k, v in fit["stats"].items()}
    caveats = [
        f"A projection is this season's weighted mean of the player's games shrunk toward last season's. On {sum(t['player_games'] for t in tested.values()):,} "
        f"player-games from {fit['tested_from']} on that it never saw, it beat a plain season average only narrowly (passing yards missed by "
        f"{tested['passing_yards']['mae']:.0f} against {tested['passing_yards']['mae_season_mean']:.0f}).",
        "The over and under chances are read from how far players have really finished from such a projection, by size of role. On the same "
        "unseen games a chance it called near 47% happened 50% of the time for passing yards; the other stats were within a point or two.",
        "No history of sportsbook prop prices is stored, so these have not been measured against the market. In the NBA the book's line beat "
        "our projection; expect the same here and treat a chance as a second opinion.",
        "Players listed Out are left off. A Questionable tag is shown and changes nothing. Weather, a new play-caller or a change of quarterback "
        "for the receivers is not in the number.",
    ]
    w_pass, w_rec = fit["stats"]["passing_yards"]["wind_15"], fit["stats"]["receiving_yards"]["wind_15"]
    if windy:
        caveats.insert(0, f"Gusts of {gust:.0f} mph are forecast. In past outdoor games with 15+ mph wind, passing yards came in at {w_pass['factor']:.0%} of "
                          f"projection and receiving yards at {w_rec['factor']:.0%} ({w_pass['player_games'] + w_rec['player_games']:,} player-games, steady across "
                          f"two periods), and that is applied here. Treating a forecast gust of {WIND_GUST}+ mph as such a game is an assumption.")
    elif gust and gust >= 15 and not nums["indoor"]:
        caveats.insert(0, f"Gusts of {gust:.0f} mph are forecast. Strong wind has cut passing and receiving yards in the past; it is not applied below {WIND_GUST} mph.")
    qb = fit["stats"]["receiving_yards"]["backup_qb"]
    for block in (p["home"], p["away"]):
        if (block.get("starter") or {}).get("is_backup"):
            caveats.insert(0, f"{block['starter']['name']} starts at quarterback for {block['name']} in place of the regular starter. In past games like that, "
                              f"receivers finished at {min(qb['ratio_before_split'], qb['ratio_after_split']):.0%} to {max(qb['ratio_before_split'], qb['ratio_after_split']):.0%} "
                              f"of projection ({qb['player_games']:,} player-games): small and not steady, so nothing is changed. A sportsbook's line already reflects it.")
    return {"home": sides["home"], "away": sides["away"], "date": p["date"], "book_lines": bool(book),
            "columns": [[k, v[0]] for k, v in PROPS.items()],
            "note": ("Lines marked book are the sportsbook's own, read from ESPN; the rest are the half-point nearest our mean. Over and under "
                     "are our chances at that line." if book else
                     "No sportsbook prop lines are listed for this game yet, so each line is the half-point nearest our mean."),
            "caveats": caveats,
            "sources": ["ESPN game logs (per player, this season and last)", "ESPN team leaders and rosters", "ESPN injury report",
                        "ESPN's sportsbook prop lines", "data/nfl/props_fit.json for the measured spreads"]}


def grade_props(home: str, away: str, key: str | None = None) -> dict:
    """Player props for one game against the sportsbooks: a free schedule call
    to find the game, then one shared per-game scan of the four markets."""
    m = model()
    h, a = _resolve(home, m), _resolve(away, m)
    empty = {"sport": "nfl", "bets": [], "watch": [], "fixtures": 0, "all_evaluated": 0}
    key = edge.api_key(key)
    if not key:
        return {**empty, "error": "no_key", "detail": edge.ERROR_TEXT["no_key"]}
    events, err, left = edge.odds_get("/sports/americanfootball_nfl/events", {}, key)
    if err:
        return {**empty, "error": err, "detail": edge.ERROR_TEXT[err], "remaining_credits": left}

    def side_of(name):
        try:
            return _resolve(name, m)
        except KeyError:
            return None

    hit = next((e for e in sorted(events, key=lambda e: e.get("commence_time") or "")
                if {side_of(e.get("home_team")), side_of(e.get("away_team"))} == {h, a}), None)
    if not hit:
        return {**empty, "remaining_credits": left, "note": "No sportsbook lists this game yet, so no credits were spent."}
    props = player_props(hit["home_team"], hit["away_team"])
    fit = m["props_fit"]["stats"]
    by_market = {v[4]: k for k, v in PROPS.items()}
    idx = {pl["name"].lower(): pl for s_ in (props["home"], props["away"]) for pl in s_["players"]}

    def model_prob(market, _line, subject, name, point):
        stat, pl = by_market.get(market), idx.get((subject or "").lower())
        if not stat or not pl or point is None or stat not in pl["stats"] or name not in ("Over", "Under"):
            return None
        over = _prop_over(pl["stats"][stat]["mean"], float(point), fit[stat])
        return over if name == "Over" else 1 - over

    # not measured against prop prices, so the market stands alone (weight 1) and the bar is the wider prop bar
    spec = {"model_prob": model_prob, "market_weight": {"*": 1.0}, "policy": {**edge.POLICY, "min_edge_pct": 5.0},
            "extra": {"home_id": m["cards"][h]["id"], "away_id": m["cards"][a]["id"]}}
    out = edge.edges("nfl", ["americanfootball_nfl"], ",".join(by_market), key, per_event=lambda _ev: dict(spec),
                     window_h=10 * 24, event_id=hit["id"], top=40)
    return {**out, "match": f"{hit['home_team']} vs {hit['away_team']}", "commence": hit.get("commence_time"), "caveats": props["caveats"]}


def meta() -> dict:
    m = model()
    f, ev = m["fit"], m["eval"]
    return {
        "games": m["n_games"], "data_from": m["data_from"], "data_to": m["data_to"], "season": str(m["season"]),
        "eval": {"window": ev["window"], "games": ev["n"], "accuracy": round(ev["accuracy"], 4), "brier": round(ev["brier"], 4),
                 "spread_mae": round(ev["mae"], 2), "method": "parameters fitted on the seasons before each evaluated season"},
        "fit": {"home_field_pts": round(m["hfa"], 2), "rest_pts_per_day": round(f["rest_coef"], 3), "sd_margin": round(f["sigma_market"], 2),
                "sd_total": round(f["sigma_total_market"], 2), "model_weight": round(m["model_weight"], 3),
                "key_weights": {str(k): round(f["weights"][k], 2) for k in KEY_MARGINS}, "seasons": list(range(FIT_FROM, m["season"] + 1)),
                "games": f["n_train"], "window": list(f["window"]), "fitted": f["fitted"]},
    }


def report() -> dict:
    m = model()
    ev, ctx = m["eval"], m["context"]
    n_gap = ev["gap_wins"] + ev["gap_losses"]
    return {
        "sport": "nfl", "window": ev["window"], "n": ev["n"],
        "headline": [{"label": "Winners picked", "value": f"{ev['accuracy']:.1%}"},
                     {"label": "Closing line picked", "value": f"{ev['accuracy_market']:.1%}"},
                     {"label": "Our spread error", "value": f"{ev['mae']:.1f} pts"},
                     {"label": "Closing line error", "value": f"{ev['mae_market']:.1f} pts"}],
        "calibration": ev["calibration"],
        "vs_market": {"available": True,
                      "note": "The closing line is the better number. The model is a second opinion and the price when no line exists.",
                      "rows": [{"label": "Weight the model earns beside the closing spread", "value": f"{ev['model_weight'] + 0.0:.2f}".replace("-0.00", "0.00")},
                               {"label": f"Our side when {GAP_FLAG:g}+ points from the close", "value": f"{ev['gap_wins']}-{ev['gap_losses']} ({ev['gap_wins'] / n_gap:.1%})"},
                               {"label": "Total error, ours and the closing total", "value": f"{ev['total_mae']:.1f} and {ev['total_mae_market']:.1f} pts"},
                               {"label": "Teaser legs crossing 3 and 7", "value": f"{ctx['wong']['wins'] / ctx['wong']['n']:.1%} of {ctx['wong']['n']:,}"},
                               {"label": "All other teaser legs", "value": f"{ctx['other_legs']['wins'] / ctx['other_legs']['n']:.1%} of {ctx['other_legs']['n']:,}"}]},
        "method": "Every season is predicted with ratings, parameters, spreads and key-number weights fitted only on earlier seasons.",
        "notes": [f"Assumptions that cannot be fitted from the file: ratings start in {FIT_FROM}, the spread of results and the key-number weights use the "
                  f"last {WINDOW} seasons, rest differences are capped at {REST_CAP} days.",
                  "The closing line in the file is the last value its source stored, not a timestamped close.",
                  f"Constants were fitted and this card was graded on {m['fit']['fitted']}; ratings move with every result."],
    }
