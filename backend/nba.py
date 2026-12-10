"""Basketball (NBA): Elo ratings for the margin, scoring rates for the total,
priced from the market when a line exists.

A game is a point margin and a point total. Everything that turns ratings
into points is fitted on data/nba/games.csv at build, and checked walk-forward
against the closing lines in data/nba/lines.csv:

  margin = slope x Elo gap + home court + back-to-back term
  total  = a + b x (the two sides' recent scoring and conceding rates), with a
           playoff offset

What the evidence says (docs/research/nba-market-study.md), and so what this
module does:
  - The closing line beats the model and the model earns about zero weight
    beside it. When ESPN shows a line the page prices from it, moved toward
    the model by the weight the model's walk-forward record has earned; the
    model is the price when no line exists and a second opinion otherwise.
  - Wins and losses fit a tighter spread than margins do (blowouts fatten the
    tails), so the win probability has its own fitted spread.
  - An absent player costs far less than his scoring average suggests: the
    measured constants below come from 2,417 games and are stated as measured.
  - Player props: points follow a skew-corrected normal curve, rebounds,
    assists and threes a negative binomial, with parameters measured on two
    seasons of game logs (data/nba/props_fit.json). Each prop is priced at the
    sportsbook's own line when ESPN lists one.

Dates are US Eastern calendar days (the day a game is played in the US), so
rest days and back-to-backs are counted the way the schedule is.
Sign convention: margin = home minus away; a market `line` is the home margin
the books imply (the negative of the home handicap).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import requests

from . import analysis, edge, espn, margin, stats
from .data_store import norm_key

DATA = Path(__file__).resolve().parent.parent / "data" / "nba"
GAMES, LINES = DATA / "games.csv", DATA / "lines.csv"
TEAMS_FILE = DATA / "teams.json"          # last good ESPN franchise list (fallback if ESPN is down)
SCAN_FILE = DATA / "scanned_to.txt"       # last US calendar day the scoreboard scan has finished
PROPS_FIT = DATA / "props_fit.json"       # measured prop distributions (docs/research/nba_props_constants.py)
FIT_FILE = DATA / "fit.json"              # the walk-forward record and the win spread: written offline by `python -m backend.fit`
COLS = ["date", "season", "stype", "espn_id", "home", "home_abbr", "away", "away_abbr",
        "hs", "as_", "neutral", "h_q1", "h_q2", "h_q3", "h_q4", "a_q1", "a_q2", "a_q3", "a_q4", "ot"]
EASTERN = ZoneInfo("America/New_York")
ESPN_ODDS = f"{espn.CORE}/basketball/leagues/nba/events/{{e}}/competitions/{{e}}/odds"

# Rating constants (the standard published Elo design; not refitted here).
K = 20.0
SEASON_REGRESS = 0.25          # pull a quarter of the way back to 1505 each summer
RATE_DECAY = 0.5 ** (1 / 22.0)  # team scoring and conceding rates: half-life 22 games
MIN_FIT_GAMES = 200
HOME_SEASONS = 3               # home court is fitted on the latest three seasons (it has been falling)
# Measured on 2,417 games of 2024-25 and 2025-26, absences read from box scores
# (docs/research/nba_injury_fit.py). ESPN keeps no injury history, so these
# cannot be refitted at build; they are stated as measured constants.
INJURY_MARGIN = 0.085          # points of margin per point of an absent player's scoring average (se 0.009)
INJURY_TOTAL = 0.035           # points off the game total per point of absent scoring (se 0.011)
# Player props (measured in the same study unless marked as a choice).
PROP_HALF_LIFE = 15.0          # games, for a player's weighted averages
PRIOR_GAMES = 6.0              # last season counts as this many games beside this season's log
ROTATION = 8                   # players priced per side (a choice)
FACTOR_CAP = 0.10              # matchup scaling is held within 10 percent (a choice)
MIN_PROP_MEAN = 0.5            # below this a stat line is not offered (books do not list it)
STATS = ("points", "rebounds", "assists", "threes")
ESPN_PROP_TYPE = {"1": "points", "2": "assists", "3": "rebounds", "4": "threes"}
PROP_MARKETS = {"player_points": "points", "player_rebounds": "rebounds", "player_assists": "assists", "player_threes": "threes"}
# Weight of the market beside our projection, fitted on 54,392 sportsbook prop lines.
PROP_MARKET_WEIGHT = {"player_points": 1.0, "player_rebounds": 0.90, "player_threes": 0.90, "player_assists": 0.95, "*": 1.0}
BANDS = [(1, 5), (6, 10), (11, None)]
GAP_FLAG = 3.0

_lock = threading.Lock()
_model: dict | None = None
_built_at = 0.0
_TEAM_INFO: dict | None = None
_prop_lines: dict[str, tuple[float, dict]] = {}


def season_of(day: dt.date) -> int:
    """ESPN convention: a season is named by the year it ends (Oct 2026 -> 2027)."""
    return day.year + 1 if day.month >= 9 else day.year


def season_label(season: int) -> str:
    return f"{season - 1}-{str(season)[2:]}"


def us_day(value) -> dt.date | None:
    """The US Eastern calendar day of a tip-off time (ISO, UTC) or a plain date."""
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        return value.astimezone(EASTERN).date()
    if isinstance(value, dt.date):
        return value
    s = str(value)
    if len(s) > 10:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(EASTERN).date()
    return dt.date.fromisoformat(s)


# ------------------------------------------------------------------ teams
def _team_info() -> dict:
    """name -> ESPN team record for the 30 franchises. Fetched from ESPN and
    mirrored to disk; the disk copy serves when ESPN is down. An empty answer
    is never cached."""
    global _TEAM_INFO
    if _TEAM_INFO:
        return _TEAM_INFO
    teams = espn.nba_teams()
    if len(teams) >= 30:
        try:
            TEAMS_FILE.parent.mkdir(parents=True, exist_ok=True)
            TEAMS_FILE.write_text(json.dumps(teams))
        except OSError:
            pass
    else:
        try:
            teams = json.loads(TEAMS_FILE.read_text())
        except (OSError, ValueError):
            teams = []
    info = {t["name"]: t for t in teams}
    if info:
        _TEAM_INFO = info
    return info


def _team_card(name: str, elo: float | None) -> dict:
    info = _team_info().get(name, {})
    return {"id": name, "name": name, "abbr": info.get("abbr"), "logo": info.get("logo"),
            "color": ("#" + info["color"]) if info.get("color") else None,
            "alt": ("#" + info["alt"]) if info.get("alt") else None,
            "elo": round(elo) if elo is not None else None}


def teams() -> list[dict]:
    """Registry: name, abbreviation, colours, logo, current Elo."""
    m = model()
    out = [_team_card(name, m["elo"][name]) for name in m["teams"]]
    out.sort(key=lambda t: -t["elo"])
    return out


def resolve(name: str) -> str | None:
    """Bookmaker/ESPN name -> our team key (ESPN display name)."""
    m = model()
    k = norm_key(name)
    for t in m["teams"]:
        if norm_key(t) == k:
            return t
    for t in m["teams"]:
        tk = norm_key(t)
        if k in tk or tk in k or norm_key(t.split()[-1]) == norm_key(name.split()[-1]):
            return t
    return None


# ------------------------------------------------------------------ games file
def _read_csv() -> list[dict]:
    if not GAMES.exists():
        return []
    with GAMES.open() as fh:
        return list(csv.DictReader(fh))


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_games(raw: list[dict] | None = None) -> list[dict]:
    """Stored games with franchise names canonicalised to ESPN's current display
    names (ESPN renamed e.g. the Clippers mid-history). Sides that are not one
    of the 30 franchises (All-Star exhibitions) are dropped."""
    raw = _read_csv() if raw is None else raw
    current = set(_team_info())
    if not current:
        # neither ESPN nor the disk mirror: a franchise is a side that plays a
        # season's worth of games, an exhibition side plays one or two
        n: dict[str, int] = {}
        for r in raw:
            for k in ("home", "away"):
                n[r[k]] = n.get(r[k], 0) + 1
        current = {t for t, c in n.items() if c >= 50}
    by_nick: dict[str, list] = {}
    for t in current:
        by_nick.setdefault(t.split()[-1].lower(), []).append(t)

    def canon(name: str) -> str | None:
        if name in current:
            return name
        hits = by_nick.get(name.split()[-1].lower()) or []
        return hits[0] if len(hits) == 1 else None

    rows = []
    for r in raw:
        home, away = canon(r["home"]), canon(r["away"])
        if not home or not away:
            continue
        try:
            hq = [_num(r.get(k)) for k in ("h_q1", "h_q2")]
            aq = [_num(r.get(k)) for k in ("a_q1", "a_q2")]
            rows.append({"id": r.get("espn_id"), "date": dt.date.fromisoformat(r["date"]), "season": int(r["season"]),
                         "stype": int(r["stype"]), "home": home, "away": away,
                         "hs": int(float(r["hs"])), "as": int(float(r["as_"])),
                         "neutral": r.get("neutral") == "1",
                         "h1": sum(hq) if None not in hq else None,
                         "a1": sum(aq) if None not in aq else None})
        except (KeyError, ValueError):
            continue
    rows.sort(key=lambda r: r["date"])
    return rows


# ------------------------------------------------------------------ ratings and fits
def _passes(games: list[dict], home_elo: float) -> dict:
    """The one walk through the games: Elo with `home_elo` rating points of
    home court, and each side's running scoring and conceding rates. Returns
    the final state plus, per game, the PRE-game inputs every fit needs."""
    elo: dict[str, float] = {}
    last_season: dict[str, int] = {}
    last_played: dict[str, dt.date] = {}
    hist: dict[str, list] = {}
    rate: dict[str, list] = {}           # team -> [points for (weighted sum), points against, weight, games]
    recs = []
    for g in games:
        h, a = g["home"], g["away"]
        for t in (h, a):
            elo.setdefault(t, 1500.0)
            if t in last_season and last_season[t] != g["season"]:
                elo[t] += SEASON_REGRESS * (1505.0 - elo[t])
            last_season[t] = g["season"]
        gap = elo[h] - elo[a]
        tired_h = h in last_played and (g["date"] - last_played[h]).days == 1
        tired_a = a in last_played and (g["date"] - last_played[a]).days == 1
        margin_ = g["hs"] - g["as"]
        rh, ra = rate.get(h), rate.get(a)
        raw = None
        if rh and ra and rh[3] >= 10 and ra[3] >= 10:
            raw = (rh[0] / rh[2] + ra[1] / ra[2]) / 2 + (ra[0] / ra[2] + rh[1] / rh[2]) / 2
        recs.append({"id": g["id"], "season": g["season"], "playoff": g["stype"] == 3, "neutral": g["neutral"], "gap": gap,
                     "tired": float(tired_a) - float(tired_h), "margin": margin_, "total": g["hs"] + g["as"], "raw": raw,
                     "h1": g["h1"], "a1": g["a1"]})
        d = gap + (0.0 if g["neutral"] else home_elo)
        exp_h = 1.0 / (1.0 + 10 ** (-d / 400.0))
        mult = math.log(abs(margin_) + 1.0) * (2.2 / (2.2 + 0.001 * (d if margin_ > 0 else -d)))
        delta = K * mult * ((1.0 if margin_ > 0 else 0.0) - exp_h)
        elo[h] += delta
        elo[a] -= delta
        for t in (h, a):
            hist.setdefault(t, []).append((g["date"].isoformat(), round(elo[t])))
            last_played[t] = g["date"]
        if g["stype"] == 2:                      # scoring rates: regular season only (playoff games are slower)
            for t, pf, pa in ((h, g["hs"], g["as"]), (a, g["as"], g["hs"])):
                r = rate.setdefault(t, [0.0, 0.0, 0.0, 0])
                r[0], r[1], r[2], r[3] = r[0] * RATE_DECAY + pf, r[1] * RATE_DECAY + pa, r[2] * RATE_DECAY + 1.0, r[3] + 1
    return {"elo": elo, "last_season": last_season, "last_played": last_played, "hist": hist, "rate": rate, "recs": recs}


def _fit_margin(recs: list[dict]) -> dict | None:
    """margin = slope x Elo gap + home court + b2b x (away tired - home tired),
    on non-neutral games. Home court is then re-centred on the latest seasons."""
    rows = [r for r in recs if not r["neutral"]]
    if len(rows) < MIN_FIT_GAMES:
        return None
    X = np.array([[r["gap"], 1.0, r["tired"]] for r in rows])
    y = np.array([r["margin"] for r in rows], dtype=float)
    slope, hca, b2b = np.linalg.lstsq(X, y, rcond=None)[0]
    latest = max(r["season"] for r in rows) - HOME_SEASONS
    keep = np.array([r["season"] > latest for r in rows])
    if keep.sum() >= MIN_FIT_GAMES:
        hca = float((y - slope * X[:, 0] - b2b * X[:, 2])[keep].mean())
    resid = y - (slope * X[:, 0] + hca + b2b * X[:, 2])
    return {"slope": float(slope), "hca": float(hca), "b2b": float(b2b), "sd": float(resid.std())}


def _fit_total(recs: list[dict]) -> dict | None:
    """total = a + b x raw rate projection on regular-season games (the raw
    projection averages offence with defence, which halves every team's
    deviation; b undoes that), plus the mean playoff shortfall."""
    reg = [r for r in recs if r["raw"] is not None and not r["playoff"]]
    if len(reg) < MIN_FIT_GAMES:
        return None
    x = np.array([r["raw"] for r in reg])
    y = np.array([r["total"] for r in reg], dtype=float)
    b, a = np.polyfit(x, y, 1)
    po = [r["total"] - (a + b * r["raw"]) for r in recs if r["raw"] is not None and r["playoff"]]
    return {"a": float(a), "b": float(b), "playoff": float(np.mean(po)) if len(po) >= 50 else 0.0,
            "sd": float((y - (a + b * x)).std())}


def _mu(r: dict, f: dict) -> float:
    return f["slope"] * r["gap"] + (0.0 if r["neutral"] else f["hca"]) + f["b2b"] * r["tired"]


def _tot(r: dict, f: dict) -> float:
    return f["a"] + f["b"] * r["raw"] + (f["playoff"] if r["playoff"] else 0.0)


def _fit_sd_win(mus, won) -> float:
    """The normal spread that turns a margin into a win probability with the least log loss."""
    return min((x / 4 for x in range(36, 69)), key=lambda sd: stats.log_loss([stats.ncdf(m / sd) for m in mus], won))


def _read_lines() -> dict[str, tuple[float | None, float | None]]:
    """espn id -> (home margin the closing spread implied, closing total)."""
    out = {}
    try:
        with LINES.open() as fh:
            for r in csv.DictReader(fh):
                sp, tl = _num(r.get("spread_home")), _num(r.get("total"))
                out[r["espn_id"]] = (None if sp is None else -sp, tl)
    except OSError:
        pass
    return out


def _season_rows(games: list[dict], s: int, lines: dict) -> list[tuple]:
    """Season `s` predicted from earlier seasons only: the Elo home bonus,
    slope, home court, back-to-back, totals and the win spread are all fitted
    on games before it. One tuple a game: (margin, model margin, model win
    probability, total, model total, closing line, closing total)."""
    first = _fit_margin(_passes([g for g in games if g["season"] < s], 0.0)["recs"])
    if not first:
        return []
    recs = _passes([g for g in games if g["season"] <= s], first["hca"] / first["slope"])["recs"]
    train = [r for r in recs if r["season"] < s]
    fm, ft = _fit_margin(train), _fit_total(train)
    sd_win = _fit_sd_win([_mu(r, fm) for r in train], [int(r["margin"] > 0) for r in train])
    rows = []
    for r in recs:
        if r["season"] == s:
            line, tline = lines.get(r["id"], (None, None))
            mu = _mu(r, fm)
            rows.append((r["margin"], mu, stats.ncdf(mu / sd_win), r["total"],
                         _tot(r, ft) if ft and r["raw"] is not None else None, line, tline))
    return rows


def _evaluate(games: list[dict], lines: dict) -> dict:
    """Walk-forward record of every season after the first, beside the closing
    line of the same games."""
    seasons = sorted({g["season"] for g in games})
    rows = [row for s in seasons[1:] for row in _season_rows(games, s, lines)]
    out = {"season": f"{season_label(seasons[1])} to {season_label(seasons[-1])}" if len(seasons) > 1 else None, "games": len(rows),
           "accuracy": None, "brier": None, "spread_mae": None, "method": "parameters fitted on the seasons before each evaluated season"}
    if len(rows) < MIN_FIT_GAMES:
        return out
    won = [int(r[0] > 0) for r in rows]
    probs = [r[2] for r in rows]
    out.update(accuracy=sum((p > 0.5) == bool(w) for p, w in zip(probs, won)) / len(rows), brier=stats.brier(probs, won),
               spread_mae=sum(abs(r[0] - r[1]) for r in rows) / len(rows), calibration=stats.calibration(probs, won))
    k = [r for r in rows if r[5] is not None]
    if len(k) >= MIN_FIT_GAMES:
        res, mm, cl = [r[0] for r in k], [r[1] for r in k], [r[5] for r in k]
        side = [(m - c) * (x - c) for x, m, c in zip(res, mm, cl) if abs(m - c) >= GAP_FLAG]
        out.update(n_lines=len(k), spread_mae_same=sum(abs(x - m) for x, m in zip(res, mm)) / len(k),
                   spread_mae_market=sum(abs(x - c) for x, c in zip(res, cl)) / len(k),
                   accuracy_market=sum((c > 0) == (x > 0) for x, c in zip(res, cl) if c != 0) / sum(1 for c in cl if c != 0),
                   model_weight=stats.ols_two(res, mm, cl)[0], gap_wins=sum(1 for v in side if v > 0), gap_losses=sum(1 for v in side if v < 0),
                   noise=float(np.median(np.abs(np.array(mm) - np.array(cl)))),
                   sd_market=float(np.sqrt(np.mean((np.array(res) - np.array(cl)) ** 2))),
                   sd_win_market=_fit_sd_win(cl, [int(x > 0) for x in res]))
    t = [r for r in rows if r[4] is not None and r[6] is not None]
    if len(t) >= MIN_FIT_GAMES:
        tot, mt, ct = [r[3] for r in t], [r[4] for r in t], [r[6] for r in t]
        out.update(total_mae=sum(abs(x - m) for x, m in zip(tot, mt)) / len(t), total_mae_market=sum(abs(x - c) for x, c in zip(tot, ct)) / len(t),
                   total_weight=stats.ols_two(tot, mt, ct)[0], noise_total=float(np.median(np.abs(np.array(mt) - np.array(ct)))),
                   sd_total_market=float(np.sqrt(np.mean((np.array(tot) - np.array(ct)) ** 2))))
    return out


def _rated(games: list[dict]) -> tuple[dict, dict, dict]:
    """(state of the rating walk, margin fit, total fit) on all stored games: two fast walks and two regressions."""
    first = _fit_margin(_passes(games, 0.0)["recs"])
    if first is None:
        raise RuntimeError(f"fewer than {MIN_FIT_GAMES} stored NBA games: nothing can be fitted yet")
    state = _passes(games, first["hca"] / first["slope"])      # the Elo home bonus that agrees with the fitted home court
    return state, _fit_margin(state["recs"]), _fit_total(state["recs"])


def fit_all() -> dict:
    """Everything slow: the walk-forward record against closing lines and the
    win-probability spread. Runs offline; its result ships as FIT_FILE."""
    games = load_games()
    state, fm, _ft = _rated(games)
    recs = state["recs"]
    return {"ev": _evaluate(games, _read_lines()), "fitted": dt.date.today().isoformat(),
            "sd_win": _fit_sd_win([_mu(r, fm) for r in recs], [int(r["margin"] > 0) for r in recs])}


def build() -> dict:
    """The live model: slope, home court, back-to-back and totals refitted on
    the stored games (cheap), ratings replayed through every game, and the
    stored walk-forward record."""
    games = load_games()
    cur_season = season_of(dt.date.today())
    state, fm, ft = _rated(games)
    recs = state["recs"]
    try:
        stored = json.loads(FIT_FILE.read_text())
    except (OSError, ValueError):
        stored = fit_all()                           # a fresh checkout without the shipped file
    ev = stored["ev"]
    elo = state["elo"]
    for t, s in state["last_season"].items():       # a side yet to play this season gets its summer regression now
        if s < cur_season:
            elo[t] += SEASON_REGRESS * (1505.0 - elo[t])
    sd_win = stored["sd_win"]
    with_half = [r for r in recs if r["h1"] is not None and r["a1"] is not None]
    hm = np.array([r["h1"] - r["a1"] for r in with_half])
    full = np.array([r["margin"] for r in with_half], dtype=float)
    half_ratio = float(np.clip(np.polyfit(full, hm, 1)[0], 0.3, 0.7))
    games_this_season: dict[str, int] = {}
    for g in games:
        if g["season"] == cur_season:
            for t in (g["home"], g["away"]):
                games_this_season[t] = games_this_season.get(t, 0) + 1
    lg = float(np.mean([r["total"] for r in recs if not r["playoff"] and r["season"] >= cur_season - 1]))
    seasons = sorted({g["season"] for g in games})
    return {"elo": elo, "hist": state["hist"], "last_played": state["last_played"], "games_this_season": games_this_season,
            "off": {t: r[0] / r[2] for t, r in state["rate"].items()}, "def": {t: r[1] / r[2] for t, r in state["rate"].items()},
            "fm": fm, "ft": ft, "sd_win": sd_win, "ev": ev, "lg_total": lg, "fitted": stored["fitted"],
            "model_weight": max(0.0, min(1.0, ev.get("model_weight", 1.0))), "total_weight": max(0.0, min(1.0, ev.get("total_weight", 1.0))),
            "half_share": float(sum(r["h1"] + r["a1"] for r in with_half) / sum(r["total"] for r in with_half)),
            "half_ratio": half_ratio, "sd_half": float(np.std(hm - half_ratio * full)),
            "games": games, "n_games": len(games), "seasons": seasons, "season_year": cur_season, "season": season_label(cur_season),
            "data_from": games[0]["date"].isoformat(), "data_to": games[-1]["date"].isoformat(), "teams": sorted(elo),
            "props_fit": json.loads(PROPS_FIT.read_text())}


def model(force: bool = False) -> dict:
    global _model, _built_at, _TEAM_INFO
    with _lock:
        if _model is None or force or time.time() - _built_at > 6 * 3600:
            if force:
                _TEAM_INFO = None
            _model = build()
            _built_at = time.time()
        return _model


def meta() -> dict:
    m = model()
    fm, ft, ev = m["fm"], m["ft"], m["ev"]
    r4 = lambda v: None if v is None else round(v, 4)
    return {"games": m["n_games"], "data_from": m["data_from"], "data_to": m["data_to"], "season": m["season"],
            "eval": {"season": ev["season"], "games": ev["games"], "accuracy": r4(ev["accuracy"]), "brier": r4(ev["brier"]),
                     "spread_mae": None if ev["spread_mae"] is None else round(ev["spread_mae"], 2), "method": ev["method"]},
            "fit": {"points_per_elo": round(fm["slope"], 4), "home_court_pts": round(fm["hca"], 2), "b2b_pts": round(fm["b2b"], 2),
                    "sd_margin": round(fm["sd"], 2), "sd_win": m["sd_win"], "sd_total": round(ft["sd"], 2), "total_slope": round(ft["b"], 3),
                    "playoff_total_pts": round(ft["playoff"], 1), "half_share": round(m["half_share"], 4), "league_total": round(m["lg_total"], 1),
                    "model_weight": round(m["model_weight"], 3), "injury_margin_share": INJURY_MARGIN, "seasons": m["seasons"], "games": m["n_games"],
                    "method": ("Margin regressed on the Elo gap, home court and a back-to-back term over every stored game; home court "
                               f"re-centred on the latest {HOME_SEASONS} seasons. Totals regressed on the two sides' scoring and conceding rates, "
                               "with a playoff offset. All of it is refitted at every build and checked walk-forward against closing lines.")}}


# ------------------------------------------------------------------ refresh
def _close_line(event_id: str, tip: str) -> dict | None:
    """The line ESPN kept for a finished game, as a row of lines.csv."""
    d = espn.get(ESPN_ODDS.format(e=event_id), ttl=24 * 3600, params={"limit": 100})
    it = ((d or {}).get("items") or [None])[0]
    if not it or it.get("spread") is None:
        return None
    prov = it.get("provider") or {}
    return {"espn_id": event_id, "tip_utc": tip, "provider": f"{prov.get('name')} ({prov.get('id')})", "spread_home": it["spread"],
            "total": it.get("overUnder") or "", "ml_home": (it.get("homeTeamOdds") or {}).get("moneyLine") or "",
            "ml_away": (it.get("awayTeamOdds") or {}).get("moneyLine") or ""}


def refresh() -> bool:
    """Append every finished regular-season and playoff game ESPN lists since
    the last scanned day, with per-quarter scores and the closing line. The
    scan position is persisted so a refresh re-reads only the last two days.
    True if anything was added."""
    raw = _read_csv()
    have = {r["espn_id"] for r in raw}
    today = dt.datetime.now(EASTERN).date()
    try:
        start = dt.date.fromisoformat(SCAN_FILE.read_text().strip()) + dt.timedelta(days=1)
    except (OSError, ValueError):
        start = max(dt.date.fromisoformat(r["date"]) for r in raw) - dt.timedelta(days=1) if raw else dt.date(2021, 10, 1)
    franchises = set(_team_info())
    new, tips = [], {}
    day, ok_through = start, None
    while day <= today:
        board = espn.nba_scoreboard(day, ttl=600)
        if board is None:
            break                             # ESPN unreachable: resume from this day next time
        ok_through = day
        for g in board:
            if not g["final"] or g["stype"] not in (2, 3) or g["id"] in have:
                continue
            if franchises and (g["home"] not in franchises or g["away"] not in franchises):
                continue                      # All-Star and other exhibition sides
            hq, aq = (g["h_periods"] + [None] * 4)[:4], (g["a_periods"] + [None] * 4)[:4]
            row = {"date": day.isoformat(), "season": g["season_year"] or season_of(day), "stype": g["stype"], "espn_id": g["id"],
                   "home": g["home"], "home_abbr": g["home_abbr"], "away": g["away"], "away_abbr": g["away_abbr"],
                   "hs": g["hs"], "as_": g["as"], "neutral": int(g["neutral"]), "ot": max(0, len(g["h_periods"]) - 4)}
            for i in range(4):
                row[f"h_q{i + 1}"] = "" if hq[i] is None else hq[i]
                row[f"a_q{i + 1}"] = "" if aq[i] is None else aq[i]
            new.append(row)
            have.add(g["id"])
            tips[g["id"]] = g["date"]
        day += dt.timedelta(days=1)
    if ok_through:                            # today and yesterday are re-read next time (late games may not be final)
        SCAN_FILE.write_text(min(ok_through, today - dt.timedelta(days=2)).isoformat())
    if not new:
        return False
    with GAMES.open("a", newline="") as fh:
        csv.DictWriter(fh, fieldnames=COLS).writerows(new)
    with ThreadPoolExecutor(max_workers=6) as ex:
        closes = [c for c in ex.map(lambda r: _close_line(r["espn_id"], tips[r["espn_id"]]), new) if c]
    if closes:
        with LINES.open() as fh:
            cols = next(csv.reader(fh))
        with LINES.open("a", newline="") as fh:
            csv.DictWriter(fh, fieldnames=cols, restval="").writerows(closes)
    global _model, _TEAM_INFO
    with _lock:
        _model, _TEAM_INFO = None, None       # rebuilt on the next request
    return True


# ------------------------------------------------------------------ injuries
def _team_id(team: str) -> str | None:
    return (_team_info().get(team) or {}).get("id")


def _leaders(team: str, stat: str) -> dict | None:
    """athlete id -> per-game value, this season if it has stats, else last.
    None when ESPN could not be reached for either."""
    tid = _team_id(team)
    if not tid:
        return None
    season = model()["season_year"]
    failed = True
    for s in (season, season - 1):
        lead = espn.nba_leaders(tid, s, stat)
        if lead:
            return lead
        failed &= lead is None
    return None if failed else {}


def _injuries(team: str) -> tuple[float, list, bool]:
    """(scoring average of the players listed Out, every listed player,
    unavailable). Only a player listed Out is priced: the measured cost is for
    players who did not play, and nothing is assumed about a Questionable tag.
    `unavailable` is True when ESPN's report or the scoring averages could not
    be read, so the page can say so instead of 'nobody listed'."""
    report = espn.nba_injuries()
    if report is None:
        return 0.0, [], True
    inj = report.get(team) or []
    if not inj:
        return 0.0, [], False
    tid = _team_id(team)
    roster = espn.nba_roster(tid) if tid else None
    lead = _leaders(team, "pointsPerGame")
    if roster is None or lead is None:
        return 0.0, [{**i, "ppg": None} for i in inj], True
    ppg = {p["name"]: lead.get(p["id"], 0.0) for p in roster}
    out_ppg = sum(ppg.get(i["player"], 0.0) for i in inj if (i.get("status") or "").lower() == "out")
    return out_ppg, [{**i, "ppg": round(ppg.get(i["player"], 0.0), 1) or None} for i in inj], False


# ------------------------------------------------------------------ prediction
def _listed(home: str, away: str, day: dt.date | None) -> dict | None:
    """The scoreboard entry of this game on its US day, or None."""
    if day is None:
        return None
    for g in espn.nba_scoreboard(day, ttl=1800) or []:
        if resolve(g["home"]) == home and resolve(g["away"]) == away:
            return g
    return None


def _market(g: dict | None, home: str) -> dict | None:
    """The line ESPN shows for a listed game: {line (home margin implied), total, text, provider}."""
    if not g:
        return None
    text, total, line = g.get("odds"), g.get("ou"), None
    if text and " " in text:
        fav, num = text.rsplit(" ", 1)
        try:
            line = abs(float(num)) * (1 if fav == _team_card(home, None)["abbr"] else -1)
        except ValueError:
            line = None
    elif text and text.upper() in ("EVEN", "PK"):
        line = 0.0
    if line is None and total is None:
        return None
    return {"line": line, "total": total, "text": text, "provider": "ESPN's listed sportsbook line"}


def _team(name: str, m: dict) -> str:
    """A team id or any name for it -> our key. KeyError if unknown."""
    if name in m["elo"]:
        return name
    hit = resolve(name or "")
    if not hit:
        raise KeyError(name)
    return hit


def _numbers(home: str, away: str, neutral: bool, day: dt.date | None, m: dict) -> dict:
    """The model's own margin and total for a pairing on a US day."""
    fm, ft = m["fm"], m["ft"]

    def rest(team):
        return (day - m["last_played"][team]).days if day is not None and team in m["last_played"] else None

    rest_h, rest_a = rest(home), rest(away)
    tired = float(rest_a is not None and rest_a <= 1) - float(rest_h is not None and rest_h <= 1)
    out_h, inj_h, unav_h = _injuries(home)
    out_a, inj_a, unav_a = _injuries(away)
    g = _listed(home, away, day)
    gap = m["elo"][home] - m["elo"][away]
    hca = 0.0 if neutral else fm["hca"]
    inj_pts = INJURY_MARGIN * (out_a - out_h)
    lg = m["lg_total"] / 2
    raw = (m["off"].get(home, lg) + m["def"].get(away, lg)) / 2 + (m["off"].get(away, lg) + m["def"].get(home, lg)) / 2
    playoff = bool(g and g["stype"] == 3)
    inj_total = -INJURY_TOTAL * (out_h + out_a)
    return {"rest_h": rest_h, "rest_a": rest_a, "tired": tired, "inj": {home: (inj_h, unav_h), away: (inj_a, unav_a)},
            "gap": gap, "hca": hca, "rest_pts": fm["b2b"] * tired, "inj_pts": inj_pts, "inj_total": inj_total, "playoff": playoff,
            "playoff_pts": ft["playoff"] if playoff else 0.0, "listed": g,
            "model_mu": float(fm["slope"] * gap + hca + fm["b2b"] * tired + inj_pts),
            "model_total": float(ft["a"] + ft["b"] * raw + (ft["playoff"] if playoff else 0.0) + inj_total)}


def predict(home: str, away: str, neutral: bool = False, date=None) -> dict:
    """`date` is the fixture's tip-off time or US date; rest days are counted
    to it. Without one the schedule is unknown: rest is None and no
    back-to-back term is applied."""
    m = model()
    home, away = _team(home, m), _team(away, m)
    fm, ft, ev = m["fm"], m["ft"], m["ev"]
    day = us_day(date)
    x = _numbers(home, away, neutral, day, m)
    mk = _market(x["listed"], home)
    line = mk["line"] if mk else None
    tline = mk["total"] if mk else None
    if line is not None:
        mu, sigma, win_sigma = line + m["model_weight"] * (x["model_mu"] - line), ev.get("sd_market", fm["sd"]), ev.get("sd_win_market", m["sd_win"])
    else:
        mu, sigma, win_sigma = x["model_mu"], fm["sd"], m["sd_win"]
    total_mu = margin.best_estimate(x["model_total"], tline, m["total_weight"])
    total_sigma = ev.get("sd_total_market", ft["sd"]) if tline is not None else ft["sd"]
    fields, pmf, _tpmf = margin.tables(home, away, mu, sigma, total_mu, total_sigma, band_edges=BANDS, spread_step=3,
                                       total_step=4, close_within=5, win_sigma=win_sigma)
    hc, ac = _team_card(home, m["elo"][home]), _team_card(away, m["elo"][away])
    blocks = {}
    for team, card, rest_days in ((home, hc, x["rest_h"]), (away, ac, x["rest_a"])):
        inj, unav = x["inj"][team]
        blocks[team] = {**card, "rest_days": rest_days, "injuries": inj, "injuries_unavailable": unav,
                        "games_this_season": m["games_this_season"].get(team, 0)}
    mu_h = m["half_ratio"] * mu
    p_half = stats.ncdf(mu_h / m["sd_half"])
    band = {b["key"]: b["prob"] for b in fields["margin_bands"]}
    adjustments = [
        {"key": "home_court", "label": "Home court", "value": round(x["hca"], 2), "unit": "pts", "basis": "fitted", "applies_to": "margin"},
        {"key": "rest", "label": "Back-to-back", "value": round(x["rest_pts"], 2), "unit": "pts", "basis": "fitted", "applies_to": "margin"},
        {"key": "injuries", "label": "Players listed out", "value": round(x["inj_pts"], 2), "unit": "pts", "basis": "measured", "applies_to": "margin"},
        {"key": "injuries_total", "label": "Players listed out", "value": round(x["inj_total"], 2), "unit": "pts", "basis": "measured", "applies_to": "total"},
        {"key": "playoffs", "label": "Playoff pace", "value": round(x["playoff_pts"], 2), "unit": "pts", "basis": "fitted", "applies_to": "total"},
    ]
    rating_pts = fm["slope"] * x["gap"]
    model_spread = f"{(hc if x['model_mu'] >= 0 else ac)['abbr']} -{abs(x['model_mu']):.1f}"
    factors = [
        analysis.factor("rating", "Team ratings", f"{home} {hc['elo']}, {away} {ac['elo']}: worth {abs(rating_pts):.1f} points to {home if rating_pts >= 0 else away}",
                        "home" if rating_pts >= 0 else "away", analysis.sized(rating_pts, 3, 7), "fitted", rating_pts, "pts"),
        analysis.factor("home_court", "Home court", "Neutral site: no home edge" if neutral else f"Worth {x['hca']:.1f} points over the latest {HOME_SEASONS} seasons",
                        "neutral" if neutral else "home", analysis.sized(x["hca"], 1.5, 3), "fitted", x["hca"], "pts"),
    ]
    if x["tired"]:
        tired_team = home if x["tired"] < 0 else away
        factors.append(analysis.factor("rest", "Back-to-back", f"{tired_team} played yesterday: worth {abs(x['rest_pts']):.1f} points to the other side on the fitted record",
                                       "away" if x["tired"] < 0 else "home", analysis.sized(x["rest_pts"], 1.5, 3), "fitted", x["rest_pts"], "pts"))
    for team, side_ in ((home, "away"), (away, "home")):
        outs = [i for i in x["inj"][team][0] if (i.get("status") or "").lower() == "out" and i.get("ppg")]
        if outs:
            lost = sum(i["ppg"] for i in outs)
            factors.append(analysis.factor("injuries", "Players out", f"{team} are without {', '.join(i['player'] for i in outs[:3])}"
                                           f"{' and others' if len(outs) > 3 else ''} ({lost:.0f} points a game between them): {INJURY_MARGIN * lost:.1f} points on the measured rate",
                                           side_, analysis.sized(INJURY_MARGIN * lost, 1, 2.5), "measured", INJURY_MARGIN * lost, "pts"))
    good, bad = [], []
    (good if day else bad).append("the game date is known, so rest is counted" if day else "no game date, so rest and back-to-backs are unknown")
    few = min(blocks[home]["games_this_season"], blocks[away]["games_this_season"])
    (good if few >= 10 else bad).append(f"both sides have played {few} or more games this season" if few >= 10
                                        else f"a side has played only {few} games this season, so its rating leans on last year")
    if any(x["inj"][t][1] for t in (home, away)):
        bad.append("ESPN's injury report could not be read")
    views = [analysis.market_view("spread", model_spread, mk["text"] if mk and line is not None else None,
                                  None if line is None else x["model_mu"] - line, "pts", ev.get("noise", 2.0),
                                  pick=None if line is None else f"{(home if x['model_mu'] > line else away)} {(-line if x['model_mu'] > line else line):+g}"),
             analysis.market_view("total", f"{x['model_total']:.1f}", None if tline is None else f"{tline:g}",
                                  None if tline is None else x["model_total"] - tline, "pts", ev.get("noise_total", 3.0),
                                  pick=None if tline is None else f"{'Over' if x['model_total'] > tline else 'Under'} {tline:g}")]
    read = analysis.build(
        f"{(home if x['model_mu'] >= 0 else away)} by {abs(x['model_mu']):.1f} on our ratings", factors,
        ["Ratings move a little after every game, so a trade or a long-term injury takes weeks to show.",
         "Late scratches and rest days announced after the injury report are not in the number."],
        good, bad, views, record=margin.record_text(ev.get("gap_wins", 0), ev.get("gap_losses", 0), GAP_FLAG),
        model_beats_market=m["model_weight"] > 0.25)
    priced_from = (f"the market line, moved toward our ratings by the weight their record has earned ({m['model_weight']:.0%})"
                   if line is not None else "our ratings, because no market line is posted")
    explain = [
        {"title": "Rating gap", "text": f"{home} are rated {hc['elo']} and {away} {ac['elo']}. Each Elo point is worth {fm['slope']:.4f} points of margin, "
                                        f"fitted on {m['n_games']:,} games, so the gap is worth {rating_pts:+.1f} to the home side."},
        {"title": "Home court, rest and absences", "text": f"Home court adds {x['hca']:.1f} points. A side on the second night of a back-to-back gives up {fm['b2b']:.1f} "
                                                           f"(fitted; here {x['rest_pts']:+.1f}). A player listed Out costs {INJURY_MARGIN:.1%} of his scoring average, the rate measured "
                                                           f"on 2,417 games (here {x['inj_pts']:+.1f}). Our ratings make it {model_spread}."},
        {"title": "The market", "text": (f"The books have {mk['text']}" + (f" with a total of {tline:g}" if tline is not None else "") + ". " if mk else "No line is posted for this game yet. ")
                                        + (f"Replayed on {ev['n_lines']:,} games, the closing spread missed by {ev['spread_mae_market']:.1f} points on average and our ratings by "
                                           f"{ev['spread_mae_same']:.1f}; beside the line our number earned a weight of {ev['model_weight'] + 0.0:.2f}. " if "model_weight" in ev else "")
                                        + f"So this page prices from {priced_from}."},
        {"title": "From a number to chances", "text": f"Margins scatter around the number by about {sigma:.1f} points, which gives every spread on this page. Wins and losses fit a "
                                                      f"tighter spread of {win_sigma:.1f} (blowouts stretch the margins, not the results), which gives {fields['win_prob']['home']:.1%} for {home}."},
        {"title": "The total", "text": f"The two sides' recent scoring and conceding rates project {x['model_total']:.1f} points, after the fitted correction that stops the rates "
                                       f"shrinking every game toward the league average" + (f" and {abs(ft['playoff']):.1f} points off for playoff pace" if x["playoff"] else "")
                                       + (f"; the books' total is {tline:g}." if tline is not None else ".") + f" Totals scatter by about {total_sigma:.1f} points."},
        {"title": "How good is this?", "text": f"Over {ev['games']:,} games replayed without peeking ({ev['season']}), our ratings picked {ev['accuracy']:.1%} of winners"
                                               + (f" and the closing line {ev['accuracy_market']:.1%}" if "accuracy_market" in ev else "")
                                               + ". The model is a sound description of the teams, not a way to beat the closing number."},
    ]
    caveats = []
    if day is None:
        caveats.append("No game date given, so rest days are unknown and no back-to-back term is applied.")
    for team in (home, away):
        if x["inj"][team][1]:
            caveats.append(f"ESPN's injury report for {team} could not be read; no absences are priced.")
        elif any((i.get("status") or "").lower() != "out" for i in x["inj"][team][0]):
            caveats.append(f"{team} have players listed Questionable, Doubtful or Day-To-Day. Only players listed Out are priced.")
    if day and (day - dt.date.fromisoformat(m["data_to"])).days > 3 and day.month not in (7, 8, 9):
        caveats.append(f"Stored results run to {m['data_to']}; newer games are being fetched and the ratings will update within a few minutes.")
    return {
        "sport": "nba", "league": "NBA Playoffs" if x["playoff"] else "NBA", "market": mk, "home": blocks[home], "away": blocks[away],
        "neutral_venue": neutral, "date": day.isoformat() if day else None,
        **fields, "basis": "market" if line is not None else "model",
        "model_view": {"margin": round(x["model_mu"], 1), "total": round(x["model_total"], 1),
                       "home_win": round(stats.ncdf(x["model_mu"] / m["sd_win"]), 4), "spread": model_spread},
        # the six fixed keys older app builds read; margin_bands carries the same numbers
        "margins": {"home_by_11_plus": band["home_11+"], "home_by_6_10": band["home_6-10"], "home_by_1_5": band["home_1-5"],
                    "away_by_1_5": band["away_1-5"], "away_by_6_10": band["away_6-10"], "away_by_11_plus": band["away_11+"]},
        "half_time": {"home": round(p_half, 4), "away": round(1 - p_half, 4),
                      "proj_home": round((total_mu + mu) / 2 * m["half_share"], 1), "proj_away": round((total_mu - mu) / 2 * m["half_share"], 1)},
        "adjustments": adjustments,
        "inputs": {"elo_gap": round(x["gap"], 1), "points_per_elo": round(fm["slope"], 4), "rating_pts": round(rating_pts, 1),
                   "home_court_pts": round(x["hca"], 2), "rest_adjust": round(x["rest_pts"], 1), "injury_adjust": round(x["inj_pts"], 1),
                   "b2b_pts": round(fm["b2b"], 2), "sd_margin": round(sigma, 1), "sd_win": round(win_sigma, 1), "sd_total": round(total_sigma, 1),
                   "half_share": round(m["half_share"], 4), "model_weight": round(m["model_weight"], 3),
                   "seasons": len(m["seasons"]), "games": m["n_games"]},
        "explain": explain, "analysis": read,
        "elo_history": {"home": m["hist"].get(home, [])[-40:], "away": m["hist"].get(away, [])[-40:]},
        "h2h": h2h(home, away), "caveats": caveats,
    }


def upcoming(days: int = 7) -> list[dict]:
    """Scheduled games from ESPN over the next days, with our names."""
    m = model()
    out = []
    today = dt.datetime.now(EASTERN).date()
    for k in range(days + 1):
        day = today + dt.timedelta(days=k)
        for g in espn.nba_scoreboard(day, ttl=1800) or []:
            if g["final"] or g["stype"] not in (2, 3):
                continue
            h, a = resolve(g["home"]), resolve(g["away"])
            if not h or not a:
                continue
            out.append({"home_id": h, "away_id": a, "home": h, "away": a,
                        "home_team": _team_card(h, m["elo"].get(h)), "away_team": _team_card(a, m["elo"].get(a)),
                        "kickoff": g["date"], "date": day.isoformat(), "live": g["live"], "neutral": bool(g["neutral"]),
                        "book_line": g["odds"], "book_total": g["ou"], "league": "NBA" if g["stype"] == 2 else "NBA Playoffs"})
    return out


def h2h(home: str, away: str, n: int = 8) -> list[dict]:
    games = [g for g in model()["games"] if {g["home"], g["away"]} == {home, away}]
    return [{"date": g["date"].isoformat(), "home": g["home"], "away": g["away"], "score": f"{g['hs']}-{g['as']}"} for g in games[-n:]][::-1]


def report() -> dict:
    m = model()
    ev = m["ev"]
    rows = []
    if "model_weight" in ev:
        n_gap = ev["gap_wins"] + ev["gap_losses"]
        rows = [{"label": "Weight the model earns beside the closing spread", "value": f"{ev['model_weight'] + 0.0:.2f}".replace("-0.00", "0.00")},
                {"label": f"Our side when {GAP_FLAG:g}+ points from the close", "value": f"{ev['gap_wins']}-{ev['gap_losses']} ({ev['gap_wins'] / n_gap:.1%})"},
                {"label": "Spread error, ours and the closing line", "value": f"{ev['spread_mae_same']:.1f} and {ev['spread_mae_market']:.1f} pts"}]
    if "total_weight" in ev:
        rows.append({"label": "Total error, ours and the closing total", "value": f"{ev['total_mae']:.1f} and {ev['total_mae_market']:.1f} pts"})
    return {
        "sport": "nba", "window": f"{ev['season']}, walk-forward", "n": ev["games"],
        "headline": [{"label": "Winners picked", "value": f"{ev['accuracy']:.1%}"},
                     {"label": "Closing line picked", "value": f"{ev['accuracy_market']:.1%}" if "accuracy_market" in ev else "no lines"},
                     {"label": "Our spread error", "value": f"{ev['spread_mae']:.1f} pts"},
                     {"label": "Brier score", "value": f"{ev['brier']:.3f}"}],
        "calibration": ev["calibration"],
        "vs_market": {"available": bool(rows), "rows": rows,
                      "note": "The closing line is the better number. The model is a second opinion and the price when no line exists."},
        "method": "Every season after the first is predicted with parameters fitted only on earlier seasons, and compared with ESPN's closing lines.",
        "notes": [f"An absent player's cost ({INJURY_MARGIN:.1%} of his scoring average) was measured on 2,417 games of 2024-25 and 2025-26 and cannot be "
                  "refitted here because no injury history is stored.",
                  "Player props were measured on 31,535 player-games; against 54,392 sportsbook prop lines the book's number was the better one.",
                  f"This card was graded on {m['fitted']}; ratings and the fitted slope, home court and rest term move with every result."],
    }


# ------------------------------------------------------------------ market
def grade_odds(key: str | None = None) -> dict:
    """The NBA Edge board: every posted moneyline, spread and total against
    the sharp-weighted fair price, with the model as a second opinion."""
    m = model()
    fm, ft, ev = m["fm"], m["ft"], m["ev"]
    weight = {"h2h": 1.0 - m["model_weight"], "spreads": 1.0 - m["model_weight"], "totals": 1.0 - m["total_weight"], "*": 1.0}

    def per_event(event: dict) -> dict | None:
        try:
            h, a = _team(event.get("home_team"), m), _team(event.get("away_team"), m)
        except KeyError:
            return None
        x = _numbers(h, a, False, us_day(event.get("commence_time")), m)
        return margin.edge_spec(event["home_team"], event["away_team"], stats.margin_pmf(x["model_mu"], fm["sd"]),
                                stats.total_pmf(x["model_total"], ft["sd"]), sigma=ev.get("sd_market", fm["sd"]),
                                total_sigma=ev.get("sd_total_market", ft["sd"]), market_weight=weight, extra={"home_id": h, "away_id": a})

    return edge.edges("nba", ["basketball_nba"], "h2h,spreads,totals", key, per_event=per_event, window_h=48)


# ------------------------------------------------------------------ player props
def _ew_means(logs: list[dict]) -> dict:
    """Exponentially weighted mean of each stat and of minutes, the latest game weighted 1."""
    n = len(logs)
    w = 0.5 ** ((n - 1 - np.arange(n)) / PROP_HALF_LIFE)
    return {k: float((w * np.array([g[k] for g in logs], dtype=float)).sum() / w.sum()) for k in STATS + ("minutes",)}


def _blend(cur: list[dict], prev: list[dict]) -> dict:
    """This season's weighted averages shrunk toward last season's, with last
    season worth PRIOR_GAMES games: six games in, this season carries half."""
    sc, sp = (_ew_means(cur) if cur else None), (_ew_means(prev) if prev else None)
    w = len(cur) / (len(cur) + PRIOR_GAMES)
    return {k: w * sc[k] + (1 - w) * sp[k] if sc and sp else (sc or sp)[k] for k in STATS + ("minutes",)}


def _prop_sd(stat: str, mean: float, fit: dict) -> float:
    f = fit[stat]
    return math.sqrt(max(f["normal_var_intercept"] + f["normal_var_slope"] * mean, 1e-6) if stat == "points" else f["nb_phi"] * mean)


def _over(stat: str, mean: float, line: float, fit: dict) -> float:
    """P(over the line | no push). Points: a normal curve whose variance grows
    with the mean, with the first skewness correction. Rebounds, assists and
    threes: a negative binomial with variance = phi x mean."""
    f = fit[stat]
    if stat == "points":
        z = (line - mean) / _prop_sd(stat, mean, fit)
        cdf = stats.ncdf(z) - f["skew"] / 6 * (z * z - 1) * math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
        return min(max(1 - cdf, 0.0), 1.0)
    r, p = mean / (f["nb_phi"] - 1), 1 / f["nb_phi"]
    mass = lambda k: math.exp(math.lgamma(k + r) - math.lgamma(k + 1) - math.lgamma(r) + r * math.log(p) + k * math.log(1 - p))
    below = sum(mass(k) for k in range(math.ceil(line)))            # P(X < line)
    over = 1 - below - (mass(int(line)) if line == int(line) else 0.0)
    return over / (over + below)


def _book_lines(event_id: str) -> dict:
    """(athlete id, stat) -> the sportsbook's line, from ESPN's free prop feed
    for a game. The feed labels neither side, so only the line is used. {}
    when ESPN lists nothing. Kept for half an hour (the raw pages are large)."""
    hit = _prop_lines.get(event_id)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    out: dict = {}
    try:
        base = ESPN_ODDS.format(e=event_id)
        items = requests.get(base, params={"limit": 100}, timeout=12).json().get("items") or []
        if items:
            page, pages = 1, 1
            while page <= pages:
                d = requests.get(f"{base}/{items[0]['provider']['id']}/propBets", params={"limit": 1000, "page": page}, timeout=20).json()
                pages = int(d.get("pageCount") or 1)
                for it in d.get("items") or []:
                    stat = ESPN_PROP_TYPE.get(str((it.get("type") or {}).get("id")))
                    who = re.search(r"/athletes/(\d+)", (it.get("athlete") or {}).get("$ref", ""))
                    line = ((it.get("current") or {}).get("target") or {}).get("value")
                    if stat and who and line is not None:
                        out[(who.group(1), stat)] = float(line)
                page += 1
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return {}
    _prop_lines[event_id] = (time.time(), out)
    for old in [k for k, v in _prop_lines.items() if time.time() - v[0] > 6 * 3600]:
        del _prop_lines[old]
    return out


def _rotation(team: str) -> tuple[list[dict], str | None]:
    """The ROTATION current-roster players with the most minutes per game (this
    season if it has stats, else last). (players, problem) where problem names
    what could not be fetched."""
    tid = _team_id(team)
    if not tid:
        return [], "team not known to ESPN"
    roster = espn.nba_roster(tid)
    if roster is None:
        return [], "roster could not be fetched"
    mpg = _leaders(team, "minutesPerGame")
    if mpg is None:
        return [], "minutes leaders could not be fetched"
    if not mpg:
        return [], "no minutes on record for this franchise in the last two seasons"
    return sorted((p for p in roster if p["id"] in mpg), key=lambda p: -mpg[p["id"]])[:ROTATION], None


def _player_logs(pid: str, season: int) -> tuple[list[dict], list[dict]] | None:
    """(this season's logs, last season's logs), games actually played only.
    None when ESPN could not be reached for this season."""
    cur = espn.nba_gamelog(pid, season)
    if cur is None:
        return None
    played = lambda logs: [g for g in logs or [] if g["minutes"] > 0]
    return played(cur), played(espn.nba_gamelog(pid, season - 1))


def player_props(home: str, away: str, date=None) -> dict:
    """Projected points, rebounds, assists and threes for the two rotations,
    each priced at the sportsbook's line when ESPN lists one and otherwise at
    the half-point nearest our mean."""
    m = model()
    home, away = _team(home, m), _team(away, m)
    p = predict(home, away, date=date)
    fit = {k: v["pooled"] for k, v in m["props_fit"]["stats"].items()}
    role = m["props_fit"]["role_change_slope"]["pooled"]
    season = m["season_year"]
    report_ = espn.nba_injuries()
    listed = _listed(home, away, us_day(date))
    book = _book_lines(listed["id"]) if listed else {}
    clamp = lambda f: max(1 - FACTOR_CAP, min(1 + FACTOR_CAP, f))
    f_pace = clamp(p["projected"]["total"] / m["lg_total"])

    def side(team: str, proj_pts: float) -> dict:
        players, problem = _rotation(team)
        status = {i["player"]: i.get("status") or "" for i in (report_ or {}).get(team) or []}
        kept = [pl for pl in players if status.get(pl["name"], "").lower() != "out"]
        with ThreadPoolExecutor(max_workers=8) as ex:
            logs = list(ex.map(lambda pl: _player_logs(pl["id"], season), kept))
        f_team = clamp(proj_pts / (m["off"].get(team) or m["lg_total"] / 2))
        scorers = sorted((_leaders(team, "pointsPerGame") or {}).items(), key=lambda kv: -kv[1])[:3]
        names = {pl["id"]: pl["name"] for pl in espn.nba_roster(_team_id(team)) or []}
        leaders_out = [names[i] for i, _v in scorers if status.get(names.get(i, ""), "").lower() == "out"]
        rows = []
        for pl, lg in zip(kept, logs):
            if lg is None or len(lg[0]) + len(lg[1]) < 5:
                continue                     # ESPN unreachable for this player, or too few games to measure
            cur, prev = lg
            st = _blend(cur, prev)
            mins = st["minutes"]
            if len(cur) >= 3 and mins > 0:   # a role that changed in the last three games moves the projection
                mins += role * (sum(g["minutes"] for g in cur[-3:]) / 3 - mins)
            scale = mins / st["minutes"] if st["minutes"] > 0 else 1.0
            stats_ = {}
            for k in STATS:
                mean = st[k] * scale * (f_pace if k == "rebounds" else f_team) * fit[k]["level"]
                if mean < MIN_PROP_MEAN:
                    continue
                line = book.get((pl["id"], k))
                over = _over(k, mean, line if line is not None else math.floor(mean) + 0.5, fit)
                stats_[k] = {"mean": round(mean, 2), "sd": round(_prop_sd(k, mean, fit), 2),
                             "line": line if line is not None else math.floor(mean) + 0.5, "line_source": "book" if line is not None else "model",
                             "over": round(over, 4), "under": round(1 - over, 4)}
            rows.append({"name": pl["name"], "pos": pl["pos"], "headshot": pl["img"], "games": len(cur) + len(prev),
                         "games_this_season": len(cur), "minutes": round(mins, 1), "status": status.get(pl["name"]) or None, "stats": stats_})
        return {"name": team, "players": rows, "problem": problem, "leading_scorers_out": leaders_out,
                "factors": {"team_points": round(f_team, 3), "pace": round(f_pace, 3)}}

    sides = {"home": side(home, p["projected"]["home"]), "away": side(away, p["projected"]["away"])}
    sample = m["props_fit"]["sample"]
    caveats = [
        f"A player's averages are this season's weighted mean (half-life {PROP_HALF_LIFE:.0f} games) shrunk toward last season's, with last season "
        f"worth {PRIOR_GAMES:.0f} games. Minutes move {role:.0%} of the way to the last three games when a role has changed.",
        "Points, assists and threes are scaled by the team's projected points in this matchup against its own scoring rate; rebounds by the "
        f"projected total against the league average. Either factor is held within {int(FACTOR_CAP * 100)} percent.",
        f"Points follow a skew-corrected normal curve; rebounds, assists and threes a negative binomial. Both were measured on "
        f"{sum(v['player_games'] for v in sample.values()):,} player-games ({', '.join(sample)}).",
        "Against real sportsbook prop lines the book's number was the better one in that study: treat an over or under chance here as a "
        "second opinion, and use Compare with books for prices.",
        f"Rotation = the {ROTATION} current-roster players with the most minutes per game. Players listed Out are left off; a Questionable "
        "or Day-To-Day tag is shown and changes nothing. Starters resting late in blowouts are not modelled.",
    ]
    for s in sides.values():
        if s["leading_scorers_out"]:
            caveats.append(f"{s['name']} are without {' and '.join(s['leading_scorers_out'])}. With one leading scorer out, the others' points ran 6% above "
                           "this kind of projection in the study, and 16% with two or more. That lift is not applied here.")
    if report_ is None:
        caveats.append("ESPN's injury report could not be read: nobody has been left off for injury.")
    return {"home": sides["home"], "away": sides["away"], "date": p["date"], "book_lines": bool(book),
            "note": ("Lines marked book are the sportsbook's own, read from ESPN; the rest are the half-point nearest our mean. "
                     "Over and under are our chances at that line." if book else
                     "No sportsbook prop lines are listed for this game yet, so each line is the half-point nearest our mean."),
            "caveats": caveats,
            "sources": ["ESPN game logs (per athlete, this season and last)", "ESPN roster and minutes leaders", "ESPN injury report",
                        "ESPN's sportsbook prop lines", "data/nba/props_fit.json for the measured distributions"]}


def grade_props(home: str, away: str, key: str | None = None) -> dict:
    """Player props for one game against the sportsbooks: a free schedule call
    to find the game, then one shared per-game scan of points, rebounds,
    assists and threes (4 credits, reused by every visitor for hours)."""
    m = model()
    home, away = _team(home, m), _team(away, m)
    empty = {"sport": "nba", "bets": [], "watch": [], "fixtures": 0, "all_evaluated": 0}
    key = edge.api_key(key)
    if not key:
        return {**empty, "error": "no_key", "detail": edge.ERROR_TEXT["no_key"]}
    events, err, left = edge.odds_get("/sports/basketball_nba/events", {}, key)
    if err:
        return {**empty, "error": err, "detail": edge.ERROR_TEXT[err], "remaining_credits": left}
    hit = next((e for e in sorted(events, key=lambda e: e.get("commence_time") or "")
                if {resolve(e.get("home_team") or ""), resolve(e.get("away_team") or "")} == {home, away}), None)
    if not hit:
        return {**empty, "remaining_credits": left, "note": "No sportsbook lists this game yet, so no credits were spent."}
    props = player_props(resolve(hit["home_team"]), resolve(hit["away_team"]), date=hit.get("commence_time"))
    fit = {k: v["pooled"] for k, v in m["props_fit"]["stats"].items()}
    idx = {norm_key(pl["name"]): pl for s in (props["home"], props["away"]) for pl in s["players"]}

    def model_prob(market, _line, subject, name, point):
        stat, pl = PROP_MARKETS.get(market), idx.get(norm_key(subject or ""))
        if not stat or not pl or point is None or stat not in pl["stats"] or name not in ("Over", "Under"):
            return None
        over = _over(stat, pl["stats"][stat]["mean"], float(point), fit)
        return over if name == "Over" else 1 - over

    # props carry a wider sportsbook margin and a noisier fair price than sides: the bar is 5%, not 2%
    spec = {"model_prob": model_prob, "market_weight": PROP_MARKET_WEIGHT,
            "policy": {**edge.POLICY, "min_edge_pct": 5.0}, "extra": {"home_id": home, "away_id": away}}
    out = edge.edges("nba", ["basketball_nba"], ",".join(PROP_MARKETS), key, per_event=lambda _ev: dict(spec),
                     window_h=7 * 24, event_id=hit["id"], top=40)
    return {**out, "match": f"{hit['home_team']} vs {hit['away_team']}", "commence": hit.get("commence_time"), "caveats": props["caveats"]}
