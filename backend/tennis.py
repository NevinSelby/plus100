"""Tennis (ATP and WTA singles): surface-aware Elo for who wins, and a
point-by-point match model for sets and games.

Data: data/tennis/{atp,wta}.csv (every singles match since 2007 from ESPN's
scoreboard), events.csv (surface and level of each tournament edition) and
players.csv. The files are streamed once at build; only ratings, short
per-player histories and evaluation tallies stay in memory.

How a price is made (docs/research/tennis_eval_results.json has the study):
  1. Every player carries an all-surface rating and one per surface (hard,
     clay, grass). The prediction blends them 60/40. The update gain falls as
     a player's match count grows and is reset after a long layoff.
  2. The rating gap gives a raw probability; its log-odds are multiplied by a
     slope fitted on the three seasons before the current one, so the number
     published is calibrated on best-of-three matches it has never seen.
  3. That probability is turned into two serve-point probabilities. Games,
     tiebreaks, sets and the match follow by recursion, with a "form on the
     day" spread shared by every set of the match (sets are not independent in
     the data). That gives best-of-five, set scores, first set and games.

No tennis price history is stored, so the model has not been measured against
the market here. The Edge board therefore grades prices against the sharp
fair price only and shows the model as a second opinion.
"""
from __future__ import annotations

import csv
import datetime as dt
import functools
import json
import math
import sys
import threading
import unicodedata
from collections import deque
from pathlib import Path

import numpy as np

from . import analysis, edge, espn, stats

DATA = Path(__file__).resolve().parent.parent / "data" / "tennis"
POINTS_FILE = DATA / "points_fit.json"      # serve-point level and day-form spread per tour, format and surface
FIT_FILE = DATA / "fit.json"                # ratings as of the last offline fit, the calibration slope and the report card
ESPN_TENNIS = f"{espn.SITE}/tennis"
TOURS = ("atp", "wta")
SLUG = {"atp": "mens-singles", "wta": "womens-singles"}
SURF = {"Hard": 0, "Carpet": 0, "Clay": 1, "Grass": 2}
SURF_NAME = ("hard", "clay", "grass")
ROUND = {"Qualifying 1st Round": "Q1", "Qualifying 2nd Round": "Q2", "Qualifying 3rd Round": "Q3", "Qualifying Final": "Q3",
         "Round 1": "R1", "Round 2": "R2", "Round 3": "R3", "Round 4": "R4", "Quarterfinal": "QF", "Semifinal": "SF",
         "Final": "F", "Group Stage": "RR", "Round Robin": "RR", "3rd Place": "BR", "Third Place": "BR"}
QUALI = ("Q1", "Q2", "Q3")
STATUS = {"STATUS_FINAL": "F", "STATUS_RETIRED": "R", "STATUS_WALKOVER": "W", "STATUS_DEFAULTED": "D"}
MATCH_COLS = ["date", "eid", "yr", "rnd", "bo", "st", "wid", "lid", "score"]

# Rating constants, chosen on seasons 2012 to 2019 and tested on 2020 onward
# (assumptions in the sense that the build does not refit them).
K0, K_OFF, K_SHAPE = 200.0, 20.0, 0.4     # gain = K0 / (matches + K_OFF) ** K_SHAPE
SURFACE_WEIGHT = 0.4                      # share of the surface rating in the prediction
LAYOFF_DAYS, LAYOFF_CAP = 180, 20         # after this long away the match counter is capped, so the gain rises again
STRAIGHT_SETS = 0.3                       # a straight-sets win moves ratings a little more
START_RATING = 1500.0
EVAL_FROM = 2020                          # first season not used to choose the constants above
SLOPE_WINDOW = 3                          # seasons of best-of-three matches behind each calibration slope
ACTIVE_DAYS = 365
NODES = ((-math.sqrt(3.0), 1 / 6.0), (0.0, 2 / 3.0), (math.sqrt(3.0), 1 / 6.0))   # three-point Gauss-Hermite rule

_lock = threading.Lock()
_model: dict | None = None


# ------------------------------------------------------------------ point model
def _game(p: float) -> float:
    """P(server holds) when the server wins each point with probability p."""
    q = 1 - p
    return p ** 4 * (1 + 4 * q + 10 * q * q) + 20 * p ** 3 * q ** 3 * (p * p / (1 - 2 * p * q))


def _tiebreak(pa: float, pb: float) -> float:
    """P(A wins a first-to-seven tiebreak), A serving the first point."""
    memo: dict = {}

    def f(i: int, j: int) -> float:
        if i >= 7 and i - j >= 2:
            return 1.0
        if j >= 7 and j - i >= 2:
            return 0.0
        if i == 6 and j == 6:
            a, b = pa * (1 - pb), (1 - pa) * pb
            return a / (a + b)
        if (i, j) not in memo:
            k = i + j
            wpt = pa if (k == 0 or ((k - 1) // 2) % 2 == 1) else 1 - pb
            memo[(i, j)] = wpt * f(i + 1, j) + (1 - wpt) * f(i, j + 1)
        return memo[(i, j)]

    return f(0, 0)


def _set_scores(pa: float, pb: float) -> dict:
    """{(games A, games B): probability} for one tiebreak set; first server by coin flip."""
    ga, gb = _game(pa), _game(pb)
    tb = 0.5 * (_tiebreak(pa, pb) + (1 - _tiebreak(pb, pa)))
    out: dict = {}
    for first in (0, 1):
        st = {(0, 0): 1.0}
        for _ in range(12):
            nxt: dict = {}
            for (i, j), pr in st.items():
                if ((i >= 6 or j >= 6) and abs(i - j) >= 2) or i == 7 or j == 7:
                    out[(i, j)] = out.get((i, j), 0) + 0.5 * pr
                    continue
                wg = ga if ((i + j) % 2 == 0) == (first == 0) else 1 - gb
                nxt[(i + 1, j)] = nxt.get((i + 1, j), 0) + pr * wg
                nxt[(i, j + 1)] = nxt.get((i, j + 1), 0) + pr * (1 - wg)
            st = nxt
        for (i, j), pr in st.items():
            if (i, j) == (6, 6):
                out[(7, 6)] = out.get((7, 6), 0) + 0.5 * pr * tb
                out[(6, 7)] = out.get((6, 7), 0) + 0.5 * pr * (1 - tb)
            else:
                out[(i, j)] = out.get((i, j), 0) + 0.5 * pr
    return out


def _match_from_set(s: float, bo: int) -> float:
    return s * s * (3 - 2 * s) if bo == 3 else s ** 3 * (10 - 15 * s + 6 * s * s)


def _clip(x: float) -> float:
    return min(max(x, 0.02), 0.98)


def _mix_match_prob(d: float, mu: float, sigma: float, bo: int) -> float:
    tot = 0.0
    for z, wt in NODES:
        ss = _set_scores(_clip(mu + d + z * sigma), _clip(mu - d - z * sigma))
        tot += wt * _match_from_set(sum(v for (i, j), v in ss.items() if i > j), bo)
    return tot


def _solve_gap(p_bo3: float, mu: float, sigma: float) -> float:
    """The gap d between the two serve-point probabilities (mu + d, mu - d)
    that gives p_bo3 in a best-of-three match."""
    lo, hi = 0.0, 0.45
    for _ in range(24):
        d = (lo + hi) / 2
        if _mix_match_prob(d, mu, sigma, 3) < p_bo3:
            lo = d
        else:
            hi = d
    return (lo + hi) / 2


@functools.lru_cache(maxsize=512)
def _outcomes(p_bo3: float, mu: float, sigma: float, bo: int) -> dict:
    """Every market distribution for a best-of-`bo` match, given the favourite's
    probability (>= 0.5) of winning a best-of-three match against this opponent.
    A is the favourite."""
    d = _solve_gap(p_bo3, mu, sigma)
    need = bo // 2 + 1
    joint: dict = {}
    first = no_tb = 0.0
    for z, wt in NODES:
        ss = _set_scores(_clip(mu + d + z * sigma), _clip(mu - d - z * sigma))
        first += wt * sum(v for (i, j), v in ss.items() if i > j)
        a0 = sum(v for (i, j), v in ss.items() if i > j and (i, j) != (7, 6))
        b0 = sum(v for (i, j), v in ss.items() if j > i and (i, j) != (6, 7))

        @functools.lru_cache(maxsize=None)
        def clean(sa: int, sb: int) -> float:          # P(the match ends from here with no tiebreak)
            return 1.0 if need in (sa, sb) else a0 * clean(sa + 1, sb) + b0 * clean(sa, sb + 1)

        no_tb += wt * clean(0, 0)
        live = {(0, 0, 0, 0): wt}
        for _ in range(bo):
            nxt: dict = {}
            for (sa, sb, x, y), pr in live.items():
                for (i, j), q in ss.items():
                    k = (sa + (i > j), sb + (j > i), x + i, y + j)
                    if need in k[:2]:
                        joint[k] = joint.get(k, 0) + pr * q
                    else:
                        nxt[k] = nxt.get(k, 0) + pr * q
            live = nxt
    sets: dict = {}
    total: dict = {}
    spread: dict = {}
    for (sa, sb, x, y), v in joint.items():
        sets[(sa, sb)] = sets.get((sa, sb), 0) + v
        total[x + y] = total.get(x + y, 0) + v
        spread[x - y] = spread.get(x - y, 0) + v
    return {"p": sum(v for (sa, sb), v in sets.items() if sa > sb), "sets": sets, "total": total, "margin": spread,
            "first_set": first, "tb_any": 1 - no_tb, "gap": d, "joint": joint}


# ------------------------------------------------------------------ data
def _norm(name: str) -> str:
    """Accent-free lower-case key, shared by the data files and name matching."""
    s = "".join(ch for ch in unicodedata.normalize("NFKD", name or "") if not unicodedata.combining(ch))
    return " ".join(s.lower().replace("-", " ").replace("'", "").replace(".", " ").split())


def _read(name: str) -> list[dict]:
    with open(DATA / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _parse_sets(score: str) -> list[tuple[int, int]]:
    out = []
    for s in score.split():
        a, b = s.split("(")[0].split("-")
        out.append((int(a), int(b)))
    return out


def _standard(sets: list[tuple[int, int]]) -> bool:
    """Every set a tiebreak set to six games (no short sets, no long deciders)."""
    return bool(sets) and all((max(s) == 6 and min(s) <= 4) or sorted(s) in ([5, 7], [6, 7]) for s in sets)


def _fit_slope(logits: list[float]) -> float:
    """c minimising the log loss of sigmoid(c * x), x being the winner's log-odds."""
    if len(logits) < 1000:
        return 1.0
    x = np.array(logits)
    grid = np.arange(0.60, 1.2001, 0.01)
    return round(float(grid[int(np.argmin([np.log1p(np.exp(-c * x)).sum() for c in grid]))]), 2)


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def _points_fit() -> dict:
    try:
        return json.loads(POINTS_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _group(fit: dict, tour: str, bo: int, surf: int) -> tuple[float, float]:
    """(serve-point level, day-form spread) for a tour, format and surface. A
    group with no fit of its own (an unknown surface, a format the tour does
    not play) borrows the tour's hard-court best-of-three values."""
    groups = fit.get(tour, {})
    g = groups.get(f"bo{bo} {SURF_NAME[surf] if surf >= 0 else 'hard'}") or groups.get("bo3 hard")
    if not g:
        raise RuntimeError("data/tennis/points_fit.json is missing: run `python -m backend.tennis fit`")
    return g["mu"], g["sigma"]


def _walk(tour: str, on_match=None, resume: dict | None = None) -> dict:
    """Stream one tour's matches in play order through the rating update.
    on_match(row dict, pre-match raw probability of the winner, context) is
    called for every match before it is used. `resume` is a stored state (see
    fit_all): the walk then skips the rows it already covers, so a start-up
    costs only the matches played since."""
    people = {r["pid"]: r for r in _read("players.csv") if r["tour"] == tour}
    events = {(r["eid"], r["yr"]): r for r in _read("events.csv") if r["tour"] == tour}
    st = resume or {"P": {}, "info": {}, "hist": {}, "form": {}, "n": 0, "rows": 0, "first": None, "last": None}
    P = st["P"]         # player key -> [rating, [surface ratings], matches, [surface matches], last day, last date]
    info = st["info"]   # player key -> {name, country, pids}
    hist, form = st["hist"], st["form"]
    n, rows, first, last = st["n"], 0, st["first"], st["last"]
    with open(DATA / f"{tour}.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows += 1
            if rows <= st["rows"] or r["wid"] not in people or r["lid"] not in people:
                continue
            e = events.get((r["eid"], r["yr"]), {})
            s = SURF.get(e.get("surface"), -1)
            day = dt.date.fromisoformat(r["date"]).toordinal()
            ks = []
            for pid in (r["wid"], r["lid"]):
                k = people[pid]["key"]
                ks.append(k)
                if k not in P:
                    P[k] = [START_RATING, [START_RATING] * 3, 0, [0, 0, 0], 0, None]
                    info[k] = {"name": people[pid]["name"], "country": people[pid]["country"], "pids": set()}
                elif P[k][4] and day - P[k][4] > LAYOFF_DAYS:
                    P[k][2] = min(P[k][2], LAYOFF_CAP)
                    P[k][3] = [min(v, LAYOFF_CAP) for v in P[k][3]]
                info[k]["pids"].add(pid)
            a, b = P[ks[0]], P[ks[1]]
            ra, rb = a[0], b[0]
            ea = (1 - SURFACE_WEIGHT) * ra + SURFACE_WEIGHT * a[1][s] if s >= 0 else ra
            eb = (1 - SURFACE_WEIGHT) * rb + SURFACE_WEIGHT * b[1][s] if s >= 0 else rb
            sets = _parse_sets(r["score"])
            if on_match:
                on_match(r, 1 / (1 + 10 ** (-(ea - eb) / 400)), {"surf": s, "sets": sets, "a": a, "b": b, "day": day, "event": e})
            n += 1
            first, last = first or r["date"], r["date"]
            if r["st"] == "W":                           # walkover: nothing was played
                continue
            mult = 1.0
            if r["st"] == "F" and sets:
                sw = sum(1 for x, y in sets if x > y)
                mult += STRAIGHT_SETS * ((2 * sw - len(sets)) / len(sets) - 0.5)
            po = 1 / (1 + 10 ** (-(ra - rb) / 400))
            a[0] = ra + K0 / (a[2] + K_OFF) ** K_SHAPE * mult * (1 - po)
            b[0] = rb - K0 / (b[2] + K_OFF) ** K_SHAPE * mult * (1 - po)
            if s >= 0:
                sa, sb = a[1][s], b[1][s]
                ps = 1 / (1 + 10 ** (-(sa - sb) / 400))
                a[1][s] = sa + K0 / (a[3][s] + K_OFF) ** K_SHAPE * mult * (1 - ps)
                b[1][s] = sb - K0 / (b[3][s] + K_OFF) ** K_SHAPE * mult * (1 - ps)
                a[3][s] += 1
                b[3][s] += 1
            for me, other, won in ((ks[0], ks[1], True), (ks[1], ks[0], False)):
                p = P[me]
                p[2] += 1
                p[4], p[5] = day, r["date"]
                hist.setdefault(me, deque(maxlen=40)).append((r["date"], round(p[0])))
                form.setdefault(me, deque(maxlen=6)).append({"date": r["date"], "opp": info[other]["name"], "won": won, "score": r["score"],
                                 "surface": SURF_NAME[s] if s >= 0 else None})
    return {"P": P, "info": info, "hist": hist, "form": form, "n": n, "rows": rows, "first": first, "last": last, "events": events}


def _conversion(fit: dict, tour: str) -> dict[int, list[float]]:
    """Best-of-three probability -> best-of-five probability on a 0.5..0.99
    grid per surface, from the point model. Used by the walk-forward record so
    it measures the same conversion the page publishes."""
    out = {}
    for s in range(3):
        mu, sigma = _group(fit, tour, 5, s)
        out[s] = [_mix_match_prob(_solve_gap(0.5 + i / 100, mu, sigma), mu, sigma, 5) for i in range(50)]
    return out


def _to_bo5(p3: float, table: list[float]) -> float:
    if p3 < 0.5:
        return 1 - _to_bo5(1 - p3, table)
    x = min((p3 - 0.5) * 100, 48.999)
    i = int(x)
    return table[i] + (x - i) * (table[i + 1] - table[i])


def _build_tour(tour: str, fit: dict) -> dict:
    logs: dict = {}                       # season -> [(winner's raw log-odds, best_of, surface)]
    layoff = [0.0, 0, 0]                  # expected wins, actual wins, matches of the returning player

    def on_match(r, p, c):
        if r["rnd"] in QUALI or r["st"] != "F" or not _standard(c["sets"]):
            return
        p = min(max(p, 1e-9), 1 - 1e-9)
        logs.setdefault(int(r["yr"]), []).append((math.log(p / (1 - p)), int(r["bo"]), c["surf"]))
        if int(r["yr"]) >= EVAL_FROM and c["a"][4] and c["b"][4]:
            away_w, away_l = c["day"] - c["a"][4], c["day"] - c["b"][4]
            if 22 <= away_w <= LAYOFF_DAYS and away_l < 22:
                layoff[0] += p; layoff[1] += 1; layoff[2] += 1
            elif 22 <= away_l <= LAYOFF_DAYS and away_w < 22:
                layoff[0] += 1 - p; layoff[2] += 1

    w = _walk(tour, on_match)
    season = max(logs)
    slopes = {y: _fit_slope([x for yy in range(y - SLOPE_WINDOW, y) for x, bo, _s in logs.get(yy, []) if bo == 3])
              for y in range(EVAL_FROM, season + 2)}
    table = _conversion(fit, tour) if tour == "atp" else {}
    probs, raw_ll = [], 0.0
    for y in range(EVAL_FROM, season + 1):
        for x, bo, s in logs.get(y, []):
            p = _sigmoid(slopes[y] * x)
            probs.append(_to_bo5(p, table[s if s >= 0 else 0]) if bo == 5 and table else p)
            raw_ll += math.log1p(math.exp(-x))
    fav = [max(p, 1 - p) for p in probs]
    won = [1 if p > 0.5 else 0 for p in probs]            # p is the winner's probability
    n = len(probs)
    today = dt.date.today().toordinal()
    active = {k for k, p in w["P"].items() if p[4] and today - p[4] <= ACTIVE_DAYS}
    for store in ("hist", "form"):               # rating charts and recent form only for players still playing
        w[store] = {k: v for k, v in w[store].items() if k in active}
    return {**w, "slope": slopes[season + 1], "slopes": slopes, "season": season, "table": table,
            "pid_key": {pid: k for k, i in w["info"].items() for pid in i["pids"]},
            "active": active,
            "layoff": {"expected": layoff[0] / layoff[2], "actual": layoff[1] / layoff[2], "n": layoff[2]} if layoff[2] >= 200 else None,
            "eval": {"window": f"{EVAL_FROM} to {season} seasons, main-draw matches", "n": n,
                     "accuracy": sum(won) / n, "brier": stats.brier(fav, won), "log_loss": stats.log_loss(fav, won),
                     "log_loss_uncalibrated": raw_ll / n, "calibration": stats.calibration(fav, won)}}


def fit_all() -> dict:
    """Everything slow: the rating walk over every stored match, the
    calibration slopes, the best-of-five table and the record behind the
    report card. Runs offline; its result ships as FIT_FILE. Per tour it holds
    the walk's state, so the server resumes from it."""
    points = _points_fit()
    out = {"fitted": dt.date.today().isoformat()}
    for tour in TOURS:
        t = _build_tour(tour, points)
        out[tour] = {"P": t["P"], "info": {k: {**v, "pids": sorted(v["pids"])} for k, v in t["info"].items()},
                     "hist": {k: list(v) for k, v in t["hist"].items()}, "form": {k: list(v) for k, v in t["form"].items()},
                     "n": t["n"], "rows": t["rows"], "first": t["first"], "last": t["last"], "slope": t["slope"], "season": t["season"],
                     "table": {str(k): v for k, v in t["table"].items()}, "layoff": t["layoff"], "eval": t["eval"]}
    return out


def _resume(tour: str, stored: dict) -> dict:
    """A tour's live model from its stored state plus the matches played since."""
    snap = stored[tour]
    w = _walk(tour, resume={"P": snap["P"], "info": {k: {**v, "pids": set(v["pids"])} for k, v in snap["info"].items()},
                            "hist": {k: deque((tuple(x) for x in v), maxlen=40) for k, v in snap["hist"].items()},
                            "form": {k: deque(v, maxlen=6) for k, v in snap["form"].items()},
                            "n": snap["n"], "rows": snap["rows"], "first": snap["first"], "last": snap["last"]})
    today = dt.date.today().toordinal()
    return {**w, "slope": snap["slope"], "season": snap["season"], "table": {int(k): v for k, v in snap["table"].items()},
            "layoff": snap["layoff"], "eval": snap["eval"],
            "pid_key": {pid: k for k, i in w["info"].items() for pid in i["pids"]},
            "active": {k for k, p in w["P"].items() if p[4] and today - p[4] <= ACTIVE_DAYS}}


def model(force: bool = False) -> dict:
    global _model
    with _lock:
        if _model is None or force:
            fit = _points_fit()
            try:
                stored = json.loads(FIT_FILE.read_text())
                _model = {"fit": fit, "fitted": stored["fitted"], **{t: _resume(t, stored) for t in TOURS}}
            except (OSError, ValueError, KeyError):          # a fresh checkout without the shipped file
                _model = {"fit": fit, "fitted": dt.date.today().isoformat(), **{t: _build_tour(t, fit) for t in TOURS}}
            _outcomes.cache_clear()
        return _model


# ------------------------------------------------------------------ live schedule and refresh
def _scoreboard(tour: str, start: dt.date, end: dt.date, ttl: int = 900) -> list[dict]:
    d = espn.get(f"{ESPN_TENNIS}/{tour}/scoreboard", ttl=ttl, timeout=30,
                 params={"dates": f"{start:%Y%m%d}-{end:%Y%m%d}", "limit": 500}, pick=lambda page: _slim(page, tour))
    return (d or {}).get("events") or []


def _slim(page: dict, tour: str) -> dict:
    """The fields of a scoreboard page this module reads: singles only (a week of a major is megabytes)."""
    def comp(c: dict) -> dict:
        return {"date": c.get("date"), "status": {"type": {"name": (c.get("status") or {}).get("type", {}).get("name")}},
                "round": {"displayName": (c.get("round") or {}).get("displayName")},
                "competitors": [{"id": x.get("id"), "winner": x.get("winner"), "linescores": x.get("linescores"),
                                 "athlete": {"displayName": (x.get("athlete") or {}).get("displayName"),
                                             "flag": {"alt": ((x.get("athlete") or {}).get("flag") or {}).get("alt")}}}
                                for x in c.get("competitors") or []]}
    return {"events": [{"id": e.get("id"), "name": e.get("name"), "date": e.get("date"), "major": e.get("major"),
                        "venue": {"displayName": (e.get("venue") or {}).get("displayName")},
                        "groupings": [{"grouping": {"slug": SLUG[tour]}, "competitions": [comp(c) for c in g.get("competitions") or []]}
                                      for g in e.get("groupings") or [] if (g.get("grouping") or {}).get("slug") == SLUG[tour]]}
                       for e in page.get("events") or []]}


def _competitions(event: dict, tour: str):
    for g in event.get("groupings") or []:
        if (g.get("grouping") or {}).get("slug") == SLUG[tour]:
            yield from g.get("competitions") or []


def _final_row(c: dict, major: bool, tour: str) -> tuple[dict, list] | None:
    """A finished match as a row of the tour file, plus its two competitors."""
    st = STATUS.get(c["status"]["type"]["name"])
    comp = c.get("competitors") or []
    wins = [x for x in comp if x.get("winner") is True]
    if st is None or len(comp) != 2 or len(wins) != 1 or not all(str(x.get("id", "")).isdigit() and int(x["id"]) > 0 for x in comp):
        return None
    w = wins[0]
    l = comp[0] if comp[1] is w else comp[1]
    sets, wsets = [], 0
    for a, b in zip(w.get("linescores") or [], l.get("linescores") or []):
        ga, gb = int(a.get("value", 0)), int(b.get("value", 0))
        tb = "(%d)" % min(int(a.get("tiebreak", 0)), int(b.get("tiebreak", 0))) if "tiebreak" in a or "tiebreak" in b else ""
        sets.append(f"{ga}-{gb}{tb}")
        wsets += ga > gb
    if st == "F" and not sets:
        return None
    rnd = ROUND.get((c.get("round") or {}).get("displayName", ""), "R?")
    # the feed's own best-of field is wrong for men's matches, so derive it
    bo = 5 if wsets >= 3 or (st != "F" and tour == "atp" and major and rnd not in QUALI) else 3
    return ({"date": c["date"][:10], "rnd": rnd, "bo": bo, "st": st, "wid": str(int(w["id"])), "lid": str(int(l["id"])),
             "score": " ".join(sets)}, [w, l])


def refresh() -> bool:
    """Append results since the last stored match to the tour files (new
    players and tournament editions included). The files are streamed, never
    loaded whole. True when a match was added."""
    added = 0
    today = dt.date.today()
    people = _read("players.csv")
    events = _read("events.csv")
    known_p = {(r["tour"], r["pid"]) for r in people}
    known_e = {(r["tour"], r["eid"], r["yr"]) for r in events}
    for tour in TOURS:
        cutoff = (today - dt.timedelta(days=75)).isoformat()
        seen, last = set(), None
        with open(DATA / f"{tour}.csv", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                last = r["date"]
                if r["date"] >= cutoff:
                    seen.add((r["eid"], r["yr"], r["rnd"], r["wid"], r["lid"]))
        since = max(dt.date.fromisoformat(last) - dt.timedelta(days=3), today - dt.timedelta(days=60))
        new = []
        for ev in _scoreboard(tour, since, today, ttl=3600):
            eid, _, yr = str(ev["id"]).partition("-")
            for c in _competitions(ev, tour):
                got = _final_row(c, bool(ev.get("major")), tour)
                if not got or (eid, yr, got[0]["rnd"], got[0]["wid"], got[0]["lid"]) in seen:
                    continue
                row, sides = got
                new.append({**row, "eid": eid, "yr": yr})
                seen.add((eid, yr, row["rnd"], row["wid"], row["lid"]))
                for x in sides:
                    pid = str(int(x["id"]))
                    if (tour, pid) not in known_p:
                        name = (x.get("athlete") or {}).get("displayName", "") or f"Player {pid}"
                        people.append({"tour": tour, "pid": pid, "name": name, "key": _norm(name), "first": row["date"],
                                       "last": row["date"], "n": 0, "country": ((x.get("athlete") or {}).get("flag") or {}).get("alt", "")})
                        known_p.add((tour, pid))
                if (tour, eid, yr) not in known_e:           # a new edition keeps the surface of the last one
                    prev = max((e for e in events if e["tour"] == tour and e["eid"] == eid and e["surface"]),
                               key=lambda e: e["yr"], default={})
                    events.append({"tour": tour, "eid": eid, "yr": yr, "name": ev.get("name", ""),
                                   "city": (ev.get("venue") or {}).get("displayName", ""), "start": row["date"], "end": row["date"],
                                   "major": int(bool(ev.get("major"))), "surface": prev.get("surface", ""),
                                   "indoor": prev.get("indoor", ""), "level": prev.get("level", ""), "n": 0})
                    known_e.add((tour, eid, yr))
        if new:
            new.sort(key=lambda r: r["date"])
            with open(DATA / f"{tour}.csv", "a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=MATCH_COLS, extrasaction="ignore").writerows(new)
            added += len(new)
    if added:
        _write("players.csv", list(people[0].keys()), people)
        _write("events.csv", list(events[0].keys()), events)
        global _model
        with _lock:
            _model = None                      # rebuilt on the next request
    return bool(added)


def _write(name: str, cols: list[str], rows: list[dict]) -> None:
    with open(DATA / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


@functools.lru_cache(maxsize=4)
def _ranks(tour: str, day: str) -> dict:
    """ESPN athlete id -> official ranking. `day` keys the cache to one day."""
    d = espn.get(f"{ESPN_TENNIS}/{tour}/rankings", ttl=24 * 3600)
    try:
        return {str(r["athlete"]["id"]): int(r["current"]) for r in d["rankings"][0]["ranks"]}
    except (TypeError, KeyError, IndexError, ValueError):
        return {}


# ------------------------------------------------------------------ lookups
def _pid(key: str) -> str:
    return key.replace(" ", "-")


def _card(key: str, tour: str, m: dict) -> dict:
    t = m[tour]
    p, i = t["P"][key], t["info"][key]
    ranks = _ranks(tour, dt.date.today().isoformat())
    return {"id": _pid(key), "name": i["name"], "tour": tour, "country": i["country"] or None,
            "rank": next((ranks[x] for x in i["pids"] if x in ranks), None),
            "elo": round(p[0]), "elo_hard": round(p[1][0]), "elo_clay": round(p[1][1]), "elo_grass": round(p[1][2]),
            "matches": p[2], "last_played": p[5], "active": key in t["active"]}


def _resolve(name: str, tour: str, m: dict) -> str:
    """A player id or name -> the player's key on that tour. KeyError if unknown."""
    key = _norm((name or "").replace("-", " "))
    if key in m[tour]["P"]:
        return key
    raise KeyError(name)


def players(q: str = "", tour: str = "atp") -> list[dict]:
    m = model()
    t = m[tour]
    needle = _norm(q)
    keys = [k for k in t["P"] if needle in k] if needle else list(t["active"])
    keys.sort(key=lambda k: (k not in t["active"], -t["P"][k][0]))
    return [_card(k, tour, m) for k in keys[:25]]


def upcoming(days: int = 7) -> dict:
    m = model()
    today = dt.date.today()
    now = dt.datetime.now(dt.timezone.utc)
    fixtures, notes, later = [], [], []
    for tour in TOURS:
        t = m[tour]
        for ev in _scoreboard(tour, today - dt.timedelta(days=1), today + dt.timedelta(days=max(days, 21))):
            eid, _, yr = str(ev["id"]).partition("-")
            start = (ev.get("date") or "")[:10]
            if start > today.isoformat():
                later.append({"name": ev.get("name"), "start": start, "tour": tour})
            meta_e = t["events"].get((eid, yr)) or max((e for (i, _y), e in t["events"].items() if i == eid and e["surface"]),
                                                       key=lambda e: e["yr"], default={})
            if "next gen" in (ev.get("name") or "").lower():
                notes.append(f"{ev['name']} uses short sets to four games, which the match model does not price.")
                continue
            for c in _competitions(ev, tour):
                comp = c.get("competitors") or []
                if c["status"]["type"]["name"] not in ("STATUS_SCHEDULED", "STATUS_IN_PROGRESS") or len(comp) != 2:
                    continue
                keys = [t["pid_key"].get(str(x.get("id"))) for x in comp]
                when = dt.datetime.fromisoformat(c["date"].replace("Z", "+00:00"))
                if None in keys or when > now + dt.timedelta(days=days):
                    continue
                rnd = ROUND.get((c.get("round") or {}).get("displayName", ""), None)
                fixtures.append({"tour": tour, "tournament": ev.get("name"), "level": meta_e.get("level") or None,
                                 "surface": (meta_e.get("surface") or "").lower().replace("carpet", "hard") or None,
                                 "indoor": {"1": True, "0": False}.get(meta_e.get("indoor")), "round": rnd,
                                 "best_of": 5 if tour == "atp" and ev.get("major") and rnd not in QUALI else 3,
                                 "kickoff": c["date"], "date": c["date"][:10], "live": when <= now,
                                 "p1": _card(keys[0], tour, m), "p2": _card(keys[1], tour, m), "book": None})
    fixtures.sort(key=lambda f: f["kickoff"])
    nxt = min(later, key=lambda e: e["start"], default=None)
    if not fixtures:
        notes.insert(0, "No singles matches are scheduled in this window. Pick any two players to price a match.")
    return {"fixtures": fixtures, "note": " ".join(dict.fromkeys(notes)) or None, "next_event": nxt}


def h2h(k1: str, k2: str, tour: str, m: dict, n: int = 8) -> list[dict]:
    """Past meetings, newest first, read from the tour file on demand."""
    t = m[tour]
    ids1, ids2 = t["info"][k1]["pids"], t["info"][k2]["pids"]
    out = []
    with open(DATA / f"{tour}.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if (r["wid"] in ids1 and r["lid"] in ids2) or (r["wid"] in ids2 and r["lid"] in ids1):
                e = t["events"].get((r["eid"], r["yr"]), {})
                out.append({"date": r["date"], "winner": "p1" if r["wid"] in ids1 else "p2", "score": r["score"],
                            "tournament": e.get("name"), "surface": (e.get("surface") or "").lower() or None, "round": r["rnd"]})
    return out[::-1][:n]


# ------------------------------------------------------------------ prediction
def _match_prob(k1: str, k2: str, surf: int, t: dict) -> tuple[float, float, float]:
    """(calibrated best-of-three probability for player 1, blended rating 1, blended rating 2)."""
    a, b = t["P"][k1], t["P"][k2]
    ea = (1 - SURFACE_WEIGHT) * a[0] + SURFACE_WEIGHT * a[1][surf] if surf >= 0 else a[0]
    eb = (1 - SURFACE_WEIGHT) * b[0] + SURFACE_WEIGHT * b[1][surf] if surf >= 0 else b[0]
    return _sigmoid(t["slope"] * (ea - eb) / 400 * math.log(10)), ea, eb


def predict(p1: str, p2: str, surface: str = "hard", best_of: int = 3, tour: str = "atp", date=None) -> dict:
    m = model()
    t = m[tour]
    k1, k2 = _resolve(p1, tour, m), _resolve(p2, tour, m)
    surface = surface if surface in SURF_NAME else "hard"
    surf = SURF_NAME.index(surface)
    bo = 5 if int(best_of) == 5 else 3
    p3, e1, e2 = _match_prob(k1, k2, surf, t)
    mu, sigma = _group(m["fit"], tour, bo, surf)
    flip = p3 < 0.5
    o = _outcomes(round(max(p3, 1 - p3), 3), mu, sigma, bo)

    def mine(p_fav: float) -> float:                # a favourite-side probability, seen from player 1
        return 1 - p_fav if flip else p_fav

    win1 = mine(o["p"])
    c1, c2 = _card(k1, tour, m), _card(k2, tour, m)
    today = dt.date.today()

    def side(card: dict, key: str) -> dict:
        p = t["P"][key]
        return {**card, "elo_surface": round(p[1][surf]), "matches_surface": p[3][surf],
                "days_since": (today - dt.date.fromisoformat(p[5])).days if p[5] else None, "form": list(t["form"].get(key, []))[::-1]}

    s1, s2 = side(c1, k1), side(c2, k2)
    need = bo // 2 + 1
    sets = sorted(({"score": f"{(sb if flip else sa)}-{(sa if flip else sb)}",
                    "winner": "p1" if (sa > sb) != flip else "p2", "prob": round(v, 4)} for (sa, sb), v in o["sets"].items()),
                  key=lambda r: int(r["score"][2]) - int(r["score"][0]))        # player 1's widest win first, widest loss last
    exp_total = sum(k * v for k, v in o["total"].items())
    exp_margin = sum(k * v for k, v in o["margin"].items()) * (-1 if flip else 1)     # games, player 1 minus player 2
    totals = [{"line": ln, "over": round(sum(v for k, v in o["total"].items() if k > ln), 4),
               "under": round(sum(v for k, v in o["total"].items() if k < ln), 4)} for ln in stats.half_lines(exp_total, 1.0, 2)]
    handicaps = []
    for ln in stats.half_lines(-exp_margin, 1.0, 2):       # player 1's games handicap
        cover = sum(v for k, v in o["margin"].items() if (-k if flip else k) + ln > 0)
        handicaps.append({"line": ln, "p1_cover": round(cover, 4), "p2_cover": round(1 - cover, 4)})
    meetings = h2h(k1, k2, tour, m)
    n1 = sum(1 for x in meetings if x["winner"] == "p1")
    gap_all, gap_surf = t["P"][k1][0] - t["P"][k2][0], t["P"][k1][1][surf] - t["P"][k2][1][surf]
    n1name, n2name = c1["name"], c2["name"]
    factors = [
        analysis.factor("rating", "All-surface rating", f"{n1name} {c1['elo']}, {n2name} {c2['elo']}", "p1" if gap_all >= 0 else "p2",
                        analysis.sized(gap_all, 60, 150), "fitted", gap_all, "Elo"),
        analysis.factor("surface", f"{surface.capitalize()} rating", f"{n1name} {s1['elo_surface']} from {s1['matches_surface']} matches, "
                        f"{n2name} {s2['elo_surface']} from {s2['matches_surface']}", "p1" if gap_surf >= 0 else "p2",
                        analysis.sized(gap_surf, 60, 150), "fitted", gap_surf, "Elo"),
    ]
    if bo == 5:
        factors.append(analysis.factor("format", "Best of five", f"The longer format moves the favourite from {max(p3, 1 - p3):.1%} to {o['p']:.1%}",
                                       "p2" if flip else "p1", "small", "fitted"))
    lay = t["layoff"]
    for me, other, tag in ((s1, s2, "p2"), (s2, s1, "p1")):
        if lay and me["days_since"] and other["days_since"] is not None and 22 <= me["days_since"] <= LAYOFF_DAYS and other["days_since"] < 22:
            factors.append(analysis.factor("layoff", "Time away", f"{me['name']} last played {me['days_since']} days ago. Players back after three weeks or more, "
                                           f"against an opponent in rhythm, won {lay['actual']:.1%} of {lay['n']:,} matches where the ratings expected "
                                           f"{lay['expected']:.1%}. This is context, not part of the number", tag, "medium", "measured"))
    if meetings:
        factors.append(analysis.factor("h2h", "Past meetings", f"{n1name} leads {n1}-{len(meetings) - n1}" if n1 * 2 > len(meetings) else
                                       f"{n2name} leads {len(meetings) - n1}-{n1}" if n1 * 2 < len(meetings) else f"Level at {n1}-{n1}",
                                       "neutral", "small", "reported"))
    good, bad = [], []
    few = min(s1["matches"], s2["matches"])
    (good if few >= 50 else bad).append(f"both players have {few} or more rated matches" if few >= 50 else f"one player has only {few} rated matches")
    few_s = min(s1["matches_surface"], s2["matches_surface"])
    (good if few_s >= 15 else bad).append(f"both have {few_s} or more matches on {surface}" if few_s >= 15 else f"one player has only {few_s} matches on {surface}")
    for me in (s1, s2):
        if me["days_since"] is None or me["days_since"] > LAYOFF_DAYS:
            bad.append(f"{me['name']} has not played in over six months")
    fav_name = n2name if flip else n1name
    read = analysis.build(f"{fav_name} to win, {max(win1, 1 - win1):.0%}", factors,
                          ["Ratings see results only: an injury, illness or a mid-match retirement risk is invisible.",
                           "Indoor and outdoor hard courts share one rating."],
                          good, bad, [analysis.market_view("match", f"{fav_name} {max(win1, 1 - win1):.1%}", None, None, "pts", 0.03)])
    ev = t["eval"]
    hold = _game(mu)
    explain = [
        {"title": "Ratings", "text": f"Every result moves two ratings: one across all surfaces and one for the surface played. {n1name} is rated {c1['elo']} overall and "
                                     f"{s1['elo_surface']} on {surface}; {n2name} {c2['elo']} and {s2['elo_surface']}. The prediction uses 60% overall and 40% surface: "
                                     f"{e1:.0f} against {e2:.0f}."},
        {"title": "From ratings to a match", "text": f"The gap gives a raw chance, then its log-odds are multiplied by {t['slope']:.2f}, the slope that best fitted the previous "
                                                     f"{SLOPE_WINDOW} seasons of best-of-three matches. That makes {n1name} {p3:.1%} to win over three sets."},
        {"title": "Point by point", "text": f"On {surface} a typical server on this tour wins {mu:.0%} of points and holds {hold:.0%} of service games. We find the two serve-point "
                                            f"chances that reproduce the match chance, then play out games, tiebreaks and sets exactly. Form on the day moves both players together "
                                            f"for the whole match, because sets are not independent in the results."},
        {"title": "Sets and games", "text": f"That gives {n1name} {win1:.1%} over best of {bo}, the first set {mine(o['first_set']):.1%}, about {exp_total:.1f} games in total "
                                            f"and a {o['tb_any']:.0%} chance of at least one tiebreak."},
        {"title": "How good is this?", "text": f"On {ev['n']:,} matches the constants were never tuned on ({ev['window']}), the favourite on our number won {ev['accuracy']:.1%}, "
                                               f"with a Brier score of {ev['brier']:.3f}. No tennis price history is stored here, so the model has not been measured against "
                                               f"the market: treat it as a second opinion beside a sharp price."},
    ]
    caveats = ["Retirements and walkovers are not priced: most books void a bet when a match is not completed, but rules differ."]
    if tour == "wta" and bo == 5:
        caveats.append("The WTA tour does not play best of five; this uses the tour's best-of-three serve numbers.")
    return {
        "sport": "tennis", "tour": tour, "surface": surface, "indoor": None, "best_of": bo, "tournament": None, "round": None,
        "date": str(date)[:10] if date else today.isoformat(), "p1": s1, "p2": s2,
        "win_prob": {"p1": round(win1, 4), "p2": round(1 - win1, 4),
                     "fair_odds": {"p1": round(1 / max(win1, 1e-6), 2), "p2": round(1 / max(1 - win1, 1e-6), 2)}},
        "sets": sets, "first_set": {"p1": round(mine(o["first_set"]), 4), "p2": round(1 - mine(o["first_set"]), 4)},
        "games": {"expected_total": round(exp_total, 1), "expected_margin": round(exp_margin, 1), "totals": totals,
                  "handicaps": handicaps, "tiebreak_any": round(o["tb_any"], 4)},
        "straight_sets": {"p1": round(sum(r["prob"] for r in sets if r["score"] == f"{need}-0"), 4),
                          "p2": round(sum(r["prob"] for r in sets if r["score"] == f"0-{need}"), 4)},
        "basis": "model", "market": None,
        "inputs": {"rating_gap": round(e1 - e2, 1), "slope": t["slope"], "surface_weight": SURFACE_WEIGHT, "serve_point": mu,
                   "day_form_sd": sigma, "hold": round(hold, 3), "bo3_prob": round(p3, 4)},
        "explain": explain, "analysis": read, "h2h": meetings,
        "elo_history": {"p1": list(t["hist"].get(k1, [])), "p2": list(t["hist"].get(k2, []))}, "caveats": caveats,
    }


# ------------------------------------------------------------------ market and reports
def grade_odds(key: str | None = None) -> dict:
    """The tennis Edge board: match-winner prices of every tournament in play
    against the sharp fair price. The model is a second opinion only."""
    m = model()
    key = edge.api_key(key)
    listing, err, _left = edge.odds_get("/sports", {}, key) if key else (None, "no_key", None)
    if err:
        return {"sport": "tennis", "bets": [], "watch": [], "fixtures": 0, "error": err, "detail": edge.ERROR_TEXT[err]}
    keys = [s["key"] for s in listing if s.get("active") and s["key"].startswith(("tennis_atp_", "tennis_wta_"))]
    surfaces = {f["tournament"]: f["surface"] for f in upcoming(7)["fixtures"]}

    def per_event(ev: dict) -> dict | None:
        tour = "wta" if ev.get("sport_key", "").startswith("tennis_wta") else "atp"
        try:
            k1, k2 = _resolve(ev.get("home_team"), tour, m), _resolve(ev.get("away_team"), tour, m)
        except KeyError:
            return None
        title = (ev.get("sport_title") or "").lower()
        surface = next((s for name, s in surfaces.items() if s and name and any(w in title for w in name.lower().split() if len(w) > 4)), None)
        p3, _e1, _e2 = _match_prob(k1, k2, SURF_NAME.index(surface) if surface in SURF_NAME else -1, m[tour])
        home = ev["home_team"]
        return {"model_prob": lambda market, _line, subject, name, _point: (p3 if name == home else 1 - p3) if market == "h2h" and subject is None else None,
                "market_weight": {"*": 1.0}, "extra": {"tour": tour, "home_id": _pid(k1), "away_id": _pid(k2)}}

    if not keys:
        return {"sport": "tennis", "bets": [], "watch": [], "fixtures": 0, "note": "No tennis tournament has prices posted right now."}
    return edge.edges("tennis", keys, "h2h", key, per_event=per_event, window_h=48)


def meta() -> dict:
    m = model()
    return {"data_from": min(m[t]["first"] for t in TOURS), "data_to": max(m[t]["last"] for t in TOURS),
            "matches": sum(m[t]["n"] for t in TOURS), "players": sum(len(m[t]["P"]) for t in TOURS),
            "season": str(max(m[t]["season"] for t in TOURS)),
            "eval": {t: {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m[t]["eval"].items() if k != "calibration"} for t in TOURS},
            "fit": {"slope": {t: m[t]["slope"] for t in TOURS}, "surface_weight": SURFACE_WEIGHT, "points": m["fit"]}}


def report() -> dict:
    m = model()
    a, w = m["atp"]["eval"], m["wta"]["eval"]
    return {
        "sport": "tennis", "window": a["window"], "n": a["n"] + w["n"],
        "headline": [{"label": "ATP favourites won", "value": f"{a['accuracy']:.1%}"}, {"label": "WTA favourites won", "value": f"{w['accuracy']:.1%}"},
                     {"label": "ATP Brier score", "value": f"{a['brier']:.3f}"}, {"label": "WTA Brier score", "value": f"{w['brier']:.3f}"}],
        "calibration": a["calibration"], "calibration_wta": w["calibration"],
        "vs_market": {"available": False, "rows": [],
                      "note": "No tennis price history is stored, so the model has not been measured against the market here. The Edge board "
                              "grades prices against the sharp fair price and shows the model as a second opinion."},
        "method": "The rating constants were chosen on 2012 to 2019. Every match from 2020 is predicted from earlier matches only, with a "
                  "calibration slope fitted on the three seasons before it.",
        "notes": [f"Log loss {a['log_loss']:.4f} (ATP) and {w['log_loss']:.4f} (WTA) after calibration; {a['log_loss_uncalibrated']:.4f} and "
                  f"{w['log_loss_uncalibrated']:.4f} before.",
                  "Serve-point levels and the day-form spread are fitted per tour, format and surface by `python -m backend.tennis fit`.",
                  f"The calibration slope was fitted and this card graded on {m['fitted']}; ratings move with every result."],
    }


# ------------------------------------------------------------------ offline fit of the point model
def fit_points() -> dict:
    """Fit the serve-point level (mu) and day-form spread (sigma) of each tour,
    format and surface by maximum likelihood of (set score, total games) on
    main-draw matches from 2012, the favourite's calibrated probability
    grouped in bins of two points. Slow (minutes): run offline, commit the file."""
    out: dict = {"fitted": dt.date.today().isoformat(),
                 "method": "maximum likelihood of set score and total games, main-draw matches from 2012 with standard sets"}
    for tour in TOURS:
        seen: dict = {}                    # (bo, surface) -> {(bin, sets fav, sets dog, games): count}
        logs: dict = {}

        def on_match(r, p, c):
            if r["rnd"] in QUALI or r["st"] != "F" or not _standard(c["sets"]) or c["surf"] < 0:
                return
            p = min(max(p, 1e-9), 1 - 1e-9)
            logs.setdefault(int(r["yr"]), []).append((math.log(p / (1 - p)), int(r["bo"]), c["surf"], c["sets"]))

        _walk(tour, on_match)
        for y in range(2012, max(logs) + 1):
            slope = _fit_slope([x for yy in range(y - SLOPE_WINDOW, y) for x, bo, _s, _sets in logs.get(yy, []) if bo == 3])
            for x, bo, s, sets in logs.get(y, []):
                p = _sigmoid(slope * x)                       # the winner's best-of-three probability
                fav_won = p >= 0.5
                b = min(int((max(p, 1 - p) - 0.5) / 0.02), 24)
                sw = sum(1 for g, h in sets if g > h)
                k = (b, sw if fav_won else len(sets) - sw, len(sets) - sw if fav_won else sw, sum(g + h for g, h in sets))
                grp = seen.setdefault((bo, s), {})
                grp[k] = grp.get(k, 0) + 1
        out[tour] = {}
        for (bo, s), counts in sorted(seen.items()):
            n = sum(counts.values())
            if n < 500:
                continue

            def loglik(mu: float, sigma: float) -> float:
                ll, cache = 0.0, {}
                for (b, sf, sd, games), c in counts.items():
                    if b not in cache:
                        agg: dict = {}
                        for (sa, sb, gx, gy), v in _outcomes(round(0.51 + 0.02 * b, 3), mu, sigma, bo)["joint"].items():
                            agg[(sa, sb, gx + gy)] = agg.get((sa, sb, gx + gy), 0) + v
                        cache[b] = agg
                    ll += c * math.log(max(cache[b].get((sf, sd, games), 0.0), 1e-12))
                return ll

            mus, sigmas = [round(0.50 + 0.02 * i, 2) for i in range(11)], [0.0, 0.02, 0.03, 0.04, 0.05, 0.06]
            mu, sigma = 0.62, 0.03
            for _ in range(2):                                  # coordinate search over the two grids
                mu = max(mus, key=lambda v: loglik(v, sigma))
                sigma = max(sigmas, key=lambda v: loglik(mu, v))
            out[tour][f"bo{bo} {SURF_NAME[s]}"] = {"mu": mu, "sigma": sigma, "n": n}
            print(tour, bo, SURF_NAME[s], out[tour][f"bo{bo} {SURF_NAME[s]}"], flush=True)
            _outcomes.cache_clear()
    POINTS_FILE.write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__" and sys.argv[1:] == ["fit"]:
    fit_points()
