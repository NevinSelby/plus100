"""Unified data store: loads every data source, normalizes team names,
computes Elo ratings and time-weighted attack/defence strengths.

All heavy computation happens once, when the store is built at startup.
"""
from __future__ import annotations

import datetime as dt
import gc
import json
import math
import os
import re
import unicodedata
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd
import requests

# Small hosts can skip the oldest seasons entirely (they are never read).
MIN_YEAR = int(os.environ.get("PLUS100_MIN_YEAR", "0") or 0)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# Elo home advantage, in rating points. compute_elo builds pre_elo_diff with
# these, so the model must use the same numbers when it reads that diff back.
ELO_HOME_ADV_CLUB = 60.0
ELO_HOME_ADV_INTL = 55.0

LEAGUE_NAMES = {
    "E0": ("Premier League", "England"), "E1": ("Championship", "England"),
    "SC0": ("Scottish Premiership", "Scotland"),
    "SP1": ("La Liga", "Spain"), "SP2": ("La Liga 2", "Spain"),
    "D1": ("Bundesliga", "Germany"), "D2": ("2. Bundesliga", "Germany"),
    "I1": ("Serie A", "Italy"), "I2": ("Serie B", "Italy"),
    "F1": ("Ligue 1", "France"), "F2": ("Ligue 2", "France"),
    "N1": ("Eredivisie", "Netherlands"), "P1": ("Primeira Liga", "Portugal"),
    "B1": ("Pro League", "Belgium"), "T1": ("Süper Lig", "Turkey"),
    "G1": ("Super League", "Greece"),
    "USA": ("MLS", "USA"), "BRA": ("Série A", "Brazil"),
    "ARG": ("Primera División", "Argentina"), "MEX": ("Liga MX", "Mexico"),
    "JPN": ("J1 League", "Japan"), "CHN": ("Super League", "China"),
    "DNK": ("Superliga", "Denmark"), "NOR": ("Eliteserien", "Norway"),
    "SWE": ("Allsvenskan", "Sweden"), "FIN": ("Veikkausliiga", "Finland"),
    "IRL": ("Premier Division", "Ireland"), "POL": ("Ekstraklasa", "Poland"),
    "ROU": ("Liga I", "Romania"), "RUS": ("Premier League", "Russia"),
    "AUT": ("Bundesliga", "Austria"), "SWZ": ("Super League", "Switzerland"),
    "INTL": ("International", "World"),
}

# division codes in rough order of interest (fixture rail ordering)
DIV_RANK = {"E0": 0, "SP1": 1, "I1": 2, "D1": 3, "F1": 4, "N1": 5, "P1": 6,
            "B1": 7, "T1": 8, "SC0": 9, "E1": 10}

# Absolute Elo anchors (ClubElo scale) for leagues ClubElo does not cover.
# Rough consensus estimates of average squad strength; documented approximations.
NON_EURO_LEAGUE_ANCHOR = {
    "BRA": 1720, "ARG": 1650, "MEX": 1600, "USA": 1530, "JPN": 1550, "CHN": 1420,
}

# Understat team name -> football-data.co.uk name, where normalization fails
UNDERSTAT_ALIASES = {
    "manchester united": "man united", "manchester city": "man city",
    "wolverhampton wanderers": "wolves", "newcastle united": "newcastle",
    "west bromwich albion": "west brom", "nottingham forest": "nott'm forest",
    "queens park rangers": "qpr",
    "atletico madrid": "ath madrid", "athletic club": "ath bilbao",
    "real sociedad": "sociedad", "rayo vallecano": "vallecano",
    "celta vigo": "celta", "espanyol": "espanol", "real betis": "betis",
    "deportivo la coruna": "la coruna", "sporting gijon": "sp gijon",
    "borussia m.gladbach": "m'gladbach", "borussia monchengladbach": "m'gladbach",
    "bayer leverkusen": "leverkusen", "eintracht frankfurt": "ein frankfurt",
    "fortuna duesseldorf": "fortuna dusseldorf", "vfb stuttgart": "stuttgart",
    "hertha berlin": "hertha", "fc cologne": "fc koln",
    "paris saint germain": "paris sg", "saint-etienne": "st etienne",
    "ac milan": "milan", "as roma": "roma",
    "parma calcio 1913": "parma", "spal 2013": "spal",
    "borussia dortmund": "dortmund", "hannover 96": "hannover",
    "hamburger sv": "hamburg", "mainz 05": "mainz",
    "rasenballsport leipzig": "rb leipzig", "nuernberg": "nurnberg",
    "arminia bielefeld": "bielefeld", "greuther fuerth": "greuther furth",
    "fc heidenheim": "heidenheim", "real valladolid": "valladolid",
    "sd huesca": "huesca", "real oviedo": "oviedo",
    "clermont foot": "clermont", "gfc ajaccio": "ajaccio gfco", "sc bastia": "bastia",
    "zenit st. petersburg": "zenit", "dinamo moscow": "dynamo moscow",
    "fc krasnodar": "krasnodar", "fc ufa": "ufa",
    "fc orenburg": "orenburg", "fk akhmat": "akhmat grozny",
    "krylya sovetov samara": "krylya sovetov",
    "anzhi makhachkala": "fk anzi makhackala", "pfc sochi": "sochi",
    "nizhny novgorod": "pari nn", "fc rostov": "fk rostov",
    "fakel": "fakel voronezh", "akron": "akron togliatti",
    "kuban krasnodar": "kuban", "tom tomsk": "tomsk",
    "fc tambov": "tambov", "mordovya": "m. saransk",
    "fc yenisey krasnoyarsk": "yenisey", "fc rotor volgograd": "r. volgograd",
}


# football-data.co.uk name (lowercase) -> ClubElo name, where normalization fails
CLUBELO_ALIASES = {
    "man united": "manunited", "man city": "mancity",
    "nott'm forest": "forest", "nottm forest": "forest",
    "sheffield united": "sheffieldunited", "sheffield weds": "sheffieldweds",
    "ath madrid": "atletico", "ath bilbao": "bilbao", "espanol": "espanyol",
    "sociedad": "realsociedad", "vallecano": "rayovallecano",
    "ein frankfurt": "frankfurt",
    "m'gladbach": "gladbach", "mgladbach": "gladbach", "fc koln": "koeln",
    "st pauli": "stpauli",
    "paris sg": "parissg", "st etienne": "saintetienne",
    "sp lisbon": "sporting", "sp braga": "braga",
    "psv eindhoven": "psv", "for sittard": "fortunasittard",
    "waregem": "zultewaregem",
}


def season_start(d) -> int:
    """Calendar year a football season started in: July onwards is the new season."""
    return d.year if d.month >= 7 else d.year - 1


def season_code(start_year: int) -> str:
    """football-data.co.uk season code: 2025 -> "2526"."""
    return f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"


def norm_key(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _read_csv(path: Path, **kw) -> pd.DataFrame:
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(path, encoding=enc, on_bad_lines="skip",
                               engine="python", **kw)
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"cannot read {path}")



# The raw match files carry a column per bookmaker (about 100 in recent seasons).
# Reading only what the model uses keeps peak memory small enough for modest hosts.
_CLUB_COLS = {
    "div", "date", "time", "hometeam", "awayteam", "fthg", "ftag", "hthg", "htag", "hst", "ast",
    "psh", "psd", "psa", "b365h", "b365d", "b365a", "whh", "whd", "wha",
    "avgh", "avgd", "avga",
}
_EXTRA_COLS = {
    "country", "league", "season", "date", "time", "home", "away", "hg", "ag",
    "psch", "pscd", "psca", "avgch", "avgcd", "avgca",
}


# the league files the model is built on: bootstrapped at first boot and
# re-downloaded by the refresher (current + previous season)
MAIN_LEAGUES = ["E0", "E1", "SC0", "SP1", "SP2", "D1", "D2", "I1", "I2",
               "F1", "F2", "N1", "P1", "B1", "T1", "G1"]
EXTRA_LEAGUES = ["USA", "BRA", "ARG", "MEX", "JPN", "CHN", "DNK", "NOR",
                "SWE", "FIN", "IRL", "POL", "ROU", "RUS", "AUT", "SWZ"]


def _wanted(cols: set):
    return lambda c: str(c).strip().lower() in cols

def load_club_matches() -> pd.DataFrame:
    frames = []
    for f in sorted((DATA / "club").glob("*.csv")):
        lg, season = f.stem.split("_")
        if MIN_YEAR and len(season) == 4 and season.isdigit():
            start = 2000 + int(season[:2])          # "1011" -> 2010/11 season
            if start < MIN_YEAR:
                continue                            # never read it at all
        df = _read_csv(f, usecols=_wanted(_CLUB_COLS))
        df.columns = [c.strip() for c in df.columns]
        need = {"Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG"}
        if not need.issubset(df.columns):
            continue
        odds_h = next((c for c in ("PSH", "B365H", "WHH", "AvgH") if c in df.columns), None)
        sub = pd.DataFrame({
            "date": pd.to_datetime(df["Date"], format="mixed", dayfirst=True, errors="coerce"),
            "home": df["HomeTeam"].astype(str).str.strip(),
            "away": df["AwayTeam"].astype(str).str.strip(),
            "hg": pd.to_numeric(df["FTHG"], errors="coerce"),
            "ag": pd.to_numeric(df["FTAG"], errors="coerce"),
        })
        # half-time goals (the measured first-half share for HT markets) and shots on target (a rating input)
        for src, col in (("HTHG", "hthg"), ("HTAG", "htag"), ("HST", "hst"), ("AST", "ast")):
            sub[col] = (pd.to_numeric(df[src], errors="coerce").astype("float32")
                        if src in df.columns else np.float32("nan"))
        if odds_h:
            base = odds_h[:-1]
            sub["oddsH"] = pd.to_numeric(df.get(base + "H"), errors="coerce")
            sub["oddsD"] = pd.to_numeric(df.get(base + "D"), errors="coerce")
            sub["oddsA"] = pd.to_numeric(df.get(base + "A"), errors="coerce")
        sub["league"] = lg
        sub["season"] = season
        for c in ("home", "away"):
            sub[c] = sub[c].astype("category")
        for c in ("oddsH", "oddsD", "oddsA"):
            if c in sub.columns:
                sub[c] = sub[c].astype("float32")
        frames.append(sub)
        del df
    for f in sorted((DATA / "extra").glob("*.csv")):
        lg = f.stem
        df = _read_csv(f, usecols=_wanted(_EXTRA_COLS))
        df.columns = [c.strip() for c in df.columns]
        if not {"Date", "Home", "Away", "HG", "AG"}.issubset(df.columns):
            continue
        sub = pd.DataFrame({
            "date": pd.to_datetime(df["Date"], format="mixed", dayfirst=True, errors="coerce"),
            "home": df["Home"].astype(str).str.strip(),
            "away": df["Away"].astype(str).str.strip(),
            "hg": pd.to_numeric(df["HG"], errors="coerce"),
            "ag": pd.to_numeric(df["AG"], errors="coerce"),
            "oddsH": pd.to_numeric(df.get("PSCH", df.get("AvgCH")), errors="coerce"),
            "oddsD": pd.to_numeric(df.get("PSCD", df.get("AvgCD")), errors="coerce"),
            "oddsA": pd.to_numeric(df.get("PSCA", df.get("AvgCA")), errors="coerce"),
        })
        sub["league"] = lg
        sub["season"] = df.get("Season", "").astype(str)
        frames.append(sub)
    out = pd.concat(frames, ignore_index=True)
    out = out.dropna(subset=["date", "hg", "ag"])
    out = out[(out.home != "nan") & (out.away != "nan") & (out.home != "") & (out.away != "")]
    out["hg"] = out.hg.astype(int)
    out["ag"] = out.ag.astype(int)
    out["scope"] = "club"
    out["neutral"] = False
    out["tournament"] = ""
    return out.sort_values("date").reset_index(drop=True)


def load_intl_matches() -> pd.DataFrame:
    df = _read_csv(DATA / "international" / "results.csv")
    out = pd.DataFrame({
        "date": pd.to_datetime(df["date"], errors="coerce"),
        "home": df["home_team"].astype(str).str.strip(),
        "away": df["away_team"].astype(str).str.strip(),
        "hg": pd.to_numeric(df["home_score"], errors="coerce"),
        "ag": pd.to_numeric(df["away_score"], errors="coerce"),
        "tournament": df["tournament"].astype(str),
        "neutral": df["neutral"].astype(str).str.upper() == "TRUE",
    })
    out = out.dropna(subset=["date", "hg", "ag"])
    out["hg"] = out.hg.astype(int)
    out["ag"] = out.ag.astype(int)
    out["league"] = "INTL"
    out["season"] = out.date.dt.year.astype(str)
    out["scope"] = "intl"
    return out.sort_values("date").reset_index(drop=True)


def intl_k(tournament: str) -> float:
    t = tournament.lower()
    if "world cup" in t and "qualification" not in t:
        return 60.0
    if any(x in t for x in ("euro", "copa américa", "copa america", "afc asian cup",
                            "african cup", "africa cup", "gold cup")) and "qualification" not in t:
        return 50.0
    if "qualification" in t or "nations league" in t:
        return 40.0
    if "friendly" in t:
        return 20.0
    return 30.0


def compute_elo(matches: pd.DataFrame):
    """Chronological Elo pass. Clubs and national teams use separate pools.
    Returns final ratings dict and per-match pre-game elo diff arrays
    (used to fit the elo -> expected-goals mapping).
    """
    ratings: dict[str, float] = {}
    # only the recent tail is ever displayed; a bounded deque keeps this from
    # growing to millions of points on a full history rebuild
    hist: dict[str, deque] = defaultdict(lambda: deque(maxlen=90))
    n = len(matches)
    pre_diff = np.zeros(n)
    dates = matches.date.to_numpy()
    homes = matches.home_id.to_numpy()
    aways = matches.away_id.to_numpy()
    hgs = matches.hg.to_numpy()
    ags = matches.ag.to_numpy()
    scopes = matches.scope.to_numpy()
    neutrals = matches.neutral.to_numpy()
    tours = matches.tournament.to_numpy()

    for i in range(n):
        h, a = homes[i], aways[i]
        rh = ratings.get(h, 1500.0)
        ra = ratings.get(a, 1500.0)
        ha = 0.0 if neutrals[i] else (ELO_HOME_ADV_INTL if scopes[i] == "intl" else ELO_HOME_ADV_CLUB)
        d = rh + ha - ra
        pre_diff[i] = d
        exp_h = 1.0 / (1.0 + 10 ** (-d / 400.0))
        gd = hgs[i] - ags[i]
        score_h = 1.0 if gd > 0 else (0.0 if gd < 0 else 0.5)
        k = intl_k(tours[i]) if scopes[i] == "intl" else 20.0
        k *= math.sqrt(max(abs(gd), 1))  # margin-of-victory multiplier
        delta = k * (score_h - exp_h)
        ratings[h] = rh + delta
        ratings[a] = ra - delta
        hist[h].append((dates[i], ratings[h]))
        hist[a].append((dates[i], ratings[a]))
    return ratings, pre_diff, {k: list(v) for k, v in hist.items()}


def fit_elo_goals(diff: np.ndarray, hg: np.ndarray, ag: np.ndarray, sot: np.ndarray | None = None):
    """Poisson maximum likelihood for  log E[home goals] = a + b*d + s_h*sot,  log E[away goals] = c - e*d + s_a*sot,
    d = pre-match elo diff (incl. home advantage) / 400, sot = the shots-on-target rating gap (0 where unknown)."""
    ok = (hg >= 0) & (ag >= 0)
    X = np.column_stack([np.ones(ok.sum()), diff[ok] / 400.0] + ([sot[ok]] if sot is not None else []))

    def newton(y):
        w = np.zeros(X.shape[1]); w[0] = math.log(max(y.mean(), 0.05))
        for _ in range(25):
            mu = np.exp(X @ w)
            w += np.linalg.solve(X.T @ (X * mu[:, None]), X.T @ (y - mu))
        return w
    wh, wa = newton(hg[ok].astype(float)), newton(ag[ok].astype(float))
    return {"a": wh[0], "b": wh[1], "c": wa[0], "e": -wa[1]} | ({"s_h": wh[2], "s_a": wa[2]} if sot is not None else {})


def goal_curve(fit: dict, d, sot=0.0):
    """Expected (home, away) goals from the elo gap d (already /400) and the shots-on-target gap."""
    return (np.exp(fit["a"] + fit["b"] * d + fit.get("s_h", 0.0) * sot),
            np.exp(fit["c"] - fit["e"] * d + fit.get("s_a", 0.0) * sot))


# Shots on target carry information results alone do not (Wheatcroft 2020). Each club's rating is an
# exponentially weighted mean of (shots on target for - against); the gap enters the goal curve as a
# fitted term. Measured 2026-12-15, curve fitted on 2020-24 and scored on 16,754 matches from 2024-07:
# result log loss 1.0125 -> 1.0107 (gain 0.0018 +/- 0.0008), 49.4% -> 49.65% right.
SOT_RATE = 0.08


def sot_ratings(m: pd.DataFrame) -> tuple[np.ndarray, dict]:
    """(each match's pre-match rating gap, home minus away; each club's rating now). The gap is 0 when either
    side has no shots record: the source only has shots for the main European leagues."""
    rating, pre = {}, np.zeros(len(m), dtype="float32")
    for i, (h, a, x, y) in enumerate(zip(m.home_id.to_numpy(), m.away_id.to_numpy(), m.hst.to_numpy(), m.ast.to_numpy())):
        rh, ra = rating.get(h), rating.get(a)
        if rh is not None and ra is not None:
            pre[i] = rh - ra
        if x == x and y == y:                      # not NaN
            rating[h] = (1 - SOT_RATE) * (rh or 0.0) + SOT_RATE * (x - y)
            rating[a] = (1 - SOT_RATE) * (ra or 0.0) + SOT_RATE * (y - x)
    return pre, rating


def compute_strengths(m: pd.DataFrame, half_life_days: float = 420.0,
                      ref_date=None):
    """Time-weighted attack/defence strengths relative to league average.
    ref_date limits data to matches before it and anchors the decay weights
    (pass a cutoff to compute strengths "as of" that date, e.g. for backtests).
    """
    if ref_date is not None:
        m = m[m.date < ref_date]
        now = pd.Timestamp(ref_date)
    else:
        now = m.date.max()
    age = (now - m.date).dt.days.to_numpy()
    w = 0.5 ** (age / half_life_days)
    keep = w > 0.01
    mm, w = m[keep], w[keep]
    whg = mm.hg.to_numpy(dtype=float) * w
    wag = mm.ag.to_numpy(dtype=float) * w
    league = mm.league.to_numpy()

    # league weighted average goals (home and away)
    lg = pd.DataFrame({"league": league, "whg": whg, "wag": wag, "w": w}).groupby("league").sum()
    lg_stats = {k: {"avg_hg": float(r.whg / r.w), "avg_ag": float(r.wag / r.w)}
                for k, r in lg.iterrows()}

    # one row per team appearance (home and away), aggregated in a single pass;
    # rows keep the date-ordered index, so "last" league is the most recent one
    def appearances(team, gs, gc):
        return pd.DataFrame({"team": team.to_numpy(), "gs": gs, "gc": gc, "w": w,
                             "league": league}, index=mm.index)

    long = pd.concat([appearances(mm.home_id, whg, wag),
                      appearances(mm.away_id, wag, whg)]).sort_index(kind="stable")
    agg = long.groupby("team").agg(gs=("gs", "sum"), gc=("gc", "sum"),
                                   sw=("w", "sum"), league=("league", "last"))
    lam = agg.league.map(lambda k: (lg_stats[k]["avg_hg"] + lg_stats[k]["avg_ag"]) / 2.0).to_numpy()
    sw = np.maximum(agg.sw.to_numpy(), 1e-9)
    prior_w = 8.0   # shrink toward league average for teams with little recent data
    att = (agg.gs.to_numpy() + lam * prior_w) / (sw + prior_w) / lam
    deff = (agg.gc.to_numpy() + lam * prior_w) / (sw + prior_w) / lam
    teams = agg.index.tolist()
    return dict(zip(teams, att.tolist())), dict(zip(teams, deff.tolist())), lg_stats


def _merge_recent(m: pd.DataFrame) -> pd.DataFrame:
    """Add this week's finished matches (data/espn_recent.json, written by the
    refresher from ESPN) that the weekly history files do not carry yet, so a
    result from this afternoon moves tonight's ratings. Rows already present
    in the files (same pairing within two days) are left to the files."""
    f = DATA / "espn_recent.json"
    if not f.exists():
        return m
    try:
        rows = json.loads(f.read_text())["rows"]
    except (OSError, ValueError, KeyError, TypeError):
        return m
    if not rows:
        return m
    r = pd.DataFrame(rows)
    r["date"] = pd.to_datetime(r.date, errors="coerce")
    r = r.dropna(subset=["date"])
    r["season"] = r.date.map(lambda d: season_code(season_start(d)))
    r["scope"] = "club"
    # a NaN here would read as True downstream and strip home advantage from
    # exactly the freshest results: these are ordinary league games
    r["neutral"] = False
    r["tournament"] = ""
    club = m[m.scope == "club"]
    recent = club[club.date >= r.date.min() - pd.Timedelta(days=2)]
    have = {(str(h), str(a), d.normalize()) for h, a, d in zip(recent.home, recent.away, recent.date)}
    keep = []
    for i, row in r.iterrows():
        d0 = row.date.normalize()
        if any((row.home, row.away, d0 + pd.Timedelta(days=k)) in have for k in (-2, -1, 0, 1, 2)):
            continue
        keep.append(i)
    r = r.loc[keep]
    if r.empty:
        return m
    print(f"[recent] merged {len(r)} results from ESPN not yet in the history files")
    cols = ["date", "home", "away", "hg", "ag", "league", "season", "scope", "neutral", "tournament"]
    return pd.concat([m, r[cols]], ignore_index=True)


class Store:
    def __init__(self):
        club = load_club_matches()
        intl = load_intl_matches()
        m = pd.concat([club, intl], ignore_index=True)
        del club, intl
        m = _merge_recent(m).sort_values("date").reset_index(drop=True)

        # team ids: clubs may share names across countries rarely; key by name+scope
        m["home_id"] = m.home.map(slug) + np.where(m.scope == "intl", "@intl", "")
        m["away_id"] = m.away.map(slug) + np.where(m.scope == "intl", "@intl", "")
        if MIN_YEAR:
            m = m[m.date.dt.year >= MIN_YEAR].reset_index(drop=True)
        for col in ("home", "away", "league", "season", "tournament",
                    "home_id", "away_id", "scope"):
            if col in m.columns:
                m[col] = m[col].astype("category")
        m["neutral"] = m.neutral.fillna(False).astype(bool)
        for col in ("hg", "ag"):
            m[col] = pd.to_numeric(m[col], errors="coerce").fillna(-1).astype("int16")
        for col in ("hthg", "htag"):      # -1 where the source has no half-time score
            m[col] = pd.to_numeric(m[col], errors="coerce").fillna(-1).astype("int8")
        for col in ("oddsH", "oddsD", "oddsA", "hst", "ast"):
            if col in m.columns:
                m[col] = m[col].astype("float32")
        self.matches = m
        self.first_half_share = self._first_half_share()

        self.ratings, pre_diff, self.elo_hist = compute_elo(m)
        m["pre_elo_diff"] = pre_diff
        m["pre_sot_diff"], self.sot = sot_ratings(m)

        recent = m[(m.date >= "2008-01-01") & (m.scope == "club")]
        self.goal_fit_club = fit_elo_goals(recent.pre_elo_diff.to_numpy(), recent.hg.to_numpy(),
                                           recent.ag.to_numpy(), recent.pre_sot_diff.to_numpy())
        # The curve is one shape for every club match; each league then takes its own scoring level from its
        # last 300 matches, shrunk toward 1 by 40 matches' worth. Measured 2026-12-11 on 20,000 matches from
        # 2024-12, each level taken from earlier matches only: over 2.5 goals Brier 0.2481 to 0.2443, exact-score
        # log loss 2.937 to 2.923, both beyond their 95% range; result chances unchanged.
        club = m[m.scope == "club"].sort_values("date")
        lh, la = goal_curve(self.goal_fit_club, club.pre_elo_diff.to_numpy() / 400.0, club.pre_sot_diff.to_numpy())
        lv = pd.DataFrame({"league": club.league.to_numpy(), "act": (club.hg + club.ag).to_numpy(), "n": 1,
                           "pred": lh + la}).groupby("league").tail(300).groupby("league").sum()
        prior = 40 * lv.pred / lv.n
        self.goal_level = ((lv.act + prior) / (lv.pred + prior)).to_dict()
        rintl = m[(m.date >= "1990-01-01") & (m.scope == "intl")]
        self.goal_fit_intl = fit_elo_goals(rintl.pre_elo_diff.to_numpy(),
                                           rintl.hg.to_numpy(), rintl.ag.to_numpy())

        self._build_registry()
        self._calibrate_leagues()
        self._compute_strengths()
        self._load_scorers()
        self._live_eval()
        self._load_xg()

    def _first_half_share(self) -> float | None:
        """Share of club goals scored before half-time, measured on the last three
        seasons of matches that carry a half-time score. None if none do."""
        m = self.matches
        ht = m[(m.scope == "club") & (m.hthg >= 0) & (m.htag >= 0)]
        if ht.empty:
            return None
        ht = ht[ht.date >= ht.date.max() - pd.DateOffset(years=3)]
        total = int(ht.hg.sum() + ht.ag.sum())
        if total <= 0:
            return None
        return round(float(ht.hthg.sum() + ht.htag.sum()) / total, 4)

    # ---------- registry ----------
    def _build_registry(self):
        m = self.matches
        last_date = m.date.max()
        reg: dict[str, dict] = {}
        for side in ("home", "away"):
            grp = m.groupby(f"{side}_id", observed=True).agg(
                name=(side, "last"), league=("league", "last"),
                scope=("scope", "last"), last=("date", "max"), n=("hg", "size"))
            for tid, row in grp.iterrows():
                r = reg.setdefault(tid, {"id": tid, "name": row["name"], "n": 0,
                                         "league": row["league"], "scope": row["scope"],
                                         "last": row["last"]})
                r["n"] += int(row["n"])
                if row["last"] >= r["last"]:
                    r["last"], r["league"], r["name"] = row["last"], row["league"], row["name"]
        for tid, r in reg.items():
            lg, country = LEAGUE_NAMES.get(r["league"], (r["league"], ""))
            r["league_name"], r["country"] = lg, country
            r["nk"] = norm_key(r["name"])            # search key, computed once
            r["elo"] = round(self.ratings.get(tid, 1500.0), 1)
            r["active"] = bool((last_date - r["last"]).days < 550)
            r["last"] = str(pd.Timestamp(r["last"]).date())
        self.registry = reg

    # ---------- cross-league calibration via ClubElo ----------
    def _calibrate_leagues(self):
        ce_path = DATA / "elo" / "clubelo.csv"
        if ce_path.exists() and ce_path.stat().st_size > 1000:
            ce = _read_csv(ce_path)
            ce_map = {norm_key(c): e for c, e in zip(ce.Club, ce.Elo)}
        else:
            # ClubElo unreachable: fall back to internal Elo only. Same-league
            # predictions are unaffected; European cross-league anchoring is
            # slightly weaker until the next successful refresh.
            print("WARNING: clubelo.csv missing/empty, skipping ClubElo anchoring")
            ce_map = {}
        offsets: dict[str, list] = defaultdict(list)
        self.clubelo: dict[str, float] = {}
        for tid, r in self.registry.items():
            if r["scope"] != "club" or not r["active"]:
                continue
            k = norm_key(CLUBELO_ALIASES.get(r["name"].lower(), r["name"]))
            e = ce_map.get(k)
            if e:
                self.clubelo[tid] = float(e)
                offsets[r["league"]].append(float(e) - r["elo"])
        self.league_offset: dict[str, float] = {}
        for lg, vals in offsets.items():
            if len(vals) >= 4:
                self.league_offset[lg] = float(np.median(vals))
        # leagues ClubElo doesn't cover: anchor league mean to documented estimate
        for lg, anchor in NON_EURO_LEAGUE_ANCHOR.items():
            elos = [r["elo"] for r in self.registry.values()
                    if r["league"] == lg and r["active"]]
            if elos:
                self.league_offset[lg] = anchor - float(np.mean(elos))
        # remaining leagues (incl. INTL): no offset
        for tid, r in self.registry.items():
            base = self.clubelo.get(tid)
            r["elo_global"] = round(base if base else r["elo"] + self.league_offset.get(r["league"], 0.0), 1)
            # a team placed on the European scale by a league anchor, not by data
            r["elo_basis"] = ("estimate" if not base and r["league"] in NON_EURO_LEAGUE_ANCHOR
                              else "measured")

    # ---------- attack / defence strengths ----------
    def _compute_strengths(self, half_life_days: float = 420.0):
        self.attack, self.defence, self.league_stats = compute_strengths(
            self.matches, half_life_days=half_life_days)

    # ---------- international goalscorers ----------
    def _load_scorers(self):
        """Recency-weighted goal records (half-life 18 months). Caps/appearance
        data does not exist in any free source for internationals, so the model
        uses weighted goal share; players whose last goal is >30 months old are
        treated as no longer in the squad picture."""
        df = _read_csv(DATA / "international" / "goalscorers.csv")
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date", "scorer"])
        now = df.date.max()
        df = df[df.date >= (now - pd.Timedelta(days=365 * 6))]
        df = df[(df.own_goal.astype(str).str.upper() != "TRUE")]
        df["w"] = 0.5 ** ((now - df.date).dt.days / 540.0)
        g = df.groupby(["team", "scorer"], observed=True).agg(
            goals=("w", "size"), wgoals=("w", "sum"), last=("date", "max"),
            goals_2y=("date", lambda d: int((d >= now - pd.Timedelta(days=730)).sum())),
        ).reset_index()
        g = g[g["last"] >= now - pd.Timedelta(days=913)]  # last goal within 30 months
        self.scorer_goals = g
        # matches played per team over same window (for rate denominators)
        m = self.matches
        recent = m[(m.scope == "intl") & (m.date >= (m.date.max() - pd.Timedelta(days=365 * 4)))]
        played = pd.concat([recent.home, recent.away]).value_counts()
        self.intl_matches_played = played.to_dict()

    # ---------- Understat shot-level xG ----------
    def _load_xg(self):
        """xG strengths and scorer shares from the understat-built artifact.
        backend/xg.py rebuilds it from live data on every refresh cycle."""
        self.xg_attack, self.xg_defence, self.player_rates = {}, {}, {}
        self.player_minutes, self.xg_data_to = {}, None
        self.player_xa, self.xa_per_xg = {}, None
        pre = DATA / "xg_precomputed.json.gz"
        if not pre.exists():
            return
        import gzip
        with gzip.open(pre, "rt") as fh:
            blob = json.load(fh)
        self.xg_attack, self.xg_defence = blob["xg_attack"], blob["xg_defence"]
        self.player_rates, self.xg_data_to = blob["player_rates"], blob["xg_data_to"]
        self.player_minutes = blob.get("player_minutes", {})
        # assist shares (same normalisation as scorer shares) and the league-wide
        # measured xA per xG that turns a team's expected goals into expected assists
        self.player_xa = blob.get("player_xa", {})
        self.xa_per_xg = blob.get("xa_per_xg")
        print(f"[xg] loaded strengths to {self.xg_data_to} ({len(self.player_rates)} squads)")

    # ---------- continuously re-measured accuracy ----------
    def _live_eval(self, days: int = 180):
        """Quick walk-forward evaluation on the most recent matches with odds.
        Re-runs at every store rebuild so the About page is never stale.
        Uses the Elo-based estimate (inherently walk-forward)."""
        from .model import score_matrix  # lazy: avoids circular import at load
        m = self.matches
        club = m[m.scope == "club"].dropna(subset=["oddsH", "oddsD", "oddsA"])
        club = club[(club.oddsH > 1) & (club.oddsD > 1) & (club.oddsA > 1)]
        recent = club[club.date >= club.date.max() - pd.Timedelta(days=days)]
        if len(recent) < 200:
            self.live_eval = None
            return
        lh, la = goal_curve(self.goal_fit_club, recent.pre_elo_diff.to_numpy() / 400.0, recent.pre_sot_diff.to_numpy())
        probs = np.zeros((len(recent), 3))
        for i in range(len(recent)):
            mat = score_matrix(float(lh[i]), float(la[i]))
            probs[i] = [np.tril(mat, -1).sum(), np.trace(mat), np.triu(mat, 1).sum()]
        from . import edge, stats
        book = edge.devig_matrix(np.column_stack([1 / recent.oddsH, 1 / recent.oddsD, 1 / recent.oddsA]), "power")
        gd = recent.hg.to_numpy() - recent.ag.to_numpy()
        outcome = np.where(gd > 0, 0, np.where(gd == 0, 1, 2))
        onehot = np.eye(3)[outcome]
        self.live_eval = {
            "matches": int(len(recent)),
            "from": str(recent.date.min().date()), "to": str(recent.date.max().date()),
            "model_accuracy": round(float((probs.argmax(1) == outcome).mean()), 4),
            "book_accuracy": round(float((book.argmax(1) == outcome).mean()), 4),
            "model_brier": round(float(((probs - onehot) ** 2).sum(1).mean()), 4),
            "book_brier": round(float(((book - onehot) ** 2).sum(1).mean()), 4),
            "calibration": stats.calibration(probs[:, 0].tolist(), (outcome == 0).astype(int).tolist()),
            "noise": round(float(np.median(np.abs(probs[:, 0] - book[:, 0]))), 4),
        }

    # ---------- queries ----------
    def team_matches(self, tid: str) -> pd.DataFrame:
        m = self.matches
        return m[(m.home_id == tid) | (m.away_id == tid)]

    def h2h(self, a: str, b: str) -> pd.DataFrame:
        m = self.matches
        return m[((m.home_id == a) & (m.away_id == b)) |
                 ((m.home_id == b) & (m.away_id == a))]




# ---------- source files: one job list shared by first boot and every refresh ----------
FD_BASE = "https://www.football-data.co.uk"
INTL_BASE = "https://raw.githubusercontent.com/martj42/international_results/master"
INTL_FILES = ("results.csv", "goalscorers.csv")
UA = {"User-Agent": "Mozilla/5.0 (Plus100)"}
MIN_FILE_BYTES = 500      # anything smaller is an error page, not data


def source_jobs(seasons: list[str]):
    """(url, destination, timeout) for every downloadable source: the club league
    files for the given season codes, the extra leagues, the international
    results and today's ClubElo table."""
    for s in seasons:
        for lg in MAIN_LEAGUES:
            yield f"{FD_BASE}/mmz4281/{s}/{lg}.csv", DATA / "club" / f"{lg}_{s}.csv", 60
    for lg in EXTRA_LEAGUES:
        yield f"{FD_BASE}/new/{lg}.csv", DATA / "extra" / f"{lg}.csv", 60
    for f in INTL_FILES:
        yield f"{INTL_BASE}/{f}", DATA / "international" / f, 60
    yield f"http://api.clubelo.com/{dt.date.today().isoformat()}", DATA / "elo" / "clubelo.csv", 90


def fetch_file(url: str, dest: Path, timeout: int = 60) -> bool:
    """Download to a temp file and replace dest only on a good response.
    Returns True when the file on disk changed."""
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
    except requests.RequestException:
        return False
    if r.status_code != 200 or len(r.content) < MIN_FILE_BYTES:
        return False
    if dest.exists() and dest.read_bytes() == r.content:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    return True


def _bootstrap_download() -> None:
    """First boot on a fresh deployment (empty data dir): fetch the full
    historical dataset, skipping files already present."""
    import concurrent.futures as cf

    first = max(2000, MIN_YEAR)
    seasons = [season_code(y) for y in range(first, season_start(dt.date.today()) + 1)]
    jobs = [j for j in source_jobs(seasons)
            if not (j[1].exists() and j[1].stat().st_size >= MIN_FILE_BYTES)]
    print(f"[bootstrap] downloading full dataset ({len(jobs)} files)")
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(lambda j: fetch_file(*j), jobs))
    print("[bootstrap] done")


def get_store() -> Store:
    if not any((DATA / "club").glob("*.csv")):
        _bootstrap_download()
    store = Store()
    gc.collect()
    return store
