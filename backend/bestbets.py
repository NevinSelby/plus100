"""Soccer on the market engine: the league table, sportsbook-name matching
and the soccer Edge board.

The evidence (docs/research/soccer-market-study.md, 33,306 recent matches):
the closing price beats the model in every league and the best weight on the
market is 1.00 in every tier and season. So a price is called value only when
it beats the sharp-weighted fair price (backend/edge.py); the model's own
probability rides along as a second opinion and sets the grade.
"""
from __future__ import annotations

import difflib
import re

import numpy as np

from . import edge
from .data_store import Store, norm_key
from .model import MAX_GOALS, expected_goals, score_matrix

MARKET_WEIGHT = {"*": 1.0}      # fitted: the market's best weight was 1.00 in every tier, 2019 to 2026

# The Odds API sport key -> (scope, is_neutral_venue)
SPORT_META = {
    "soccer_epl": ("club", False), "soccer_uefa_champs_league": ("club", False),
    "soccer_spain_la_liga": ("club", False), "soccer_germany_bundesliga": ("club", False),
    "soccer_italy_serie_a": ("club", False), "soccer_france_ligue_one": ("club", False),
    "soccer_usa_mls": ("club", False), "soccer_mexico_ligamx": ("club", False),
    "soccer_brazil_campeonato": ("club", False),
    "soccer_fifa_world_cup": ("intl", True),
    "soccer_uefa_european_championship": ("intl", True),
}

# The one league table: registry code -> (Odds API sport key, display name, country, rank).
# Rank is the display order in fixture rails (1 = first).
LEAGUE_TO_SPORT = {
    "E0": ("soccer_epl", "Premier League", "England", 1),
    "SP1": ("soccer_spain_la_liga", "La Liga", "Spain", 2),
    "I1": ("soccer_italy_serie_a", "Serie A", "Italy", 3),
    "D1": ("soccer_germany_bundesliga", "Bundesliga", "Germany", 4),
    "F1": ("soccer_france_ligue_one", "Ligue 1", "France", 5),
    "P1": ("soccer_portugal_primeira_liga", "Primeira Liga", "Portugal", 8),
    "T1": ("soccer_turkey_super_league", "Super Lig", "Turkey", 9),
    "USA": ("soccer_usa_mls", "MLS", "USA", 10),
    "BRA": ("soccer_brazil_campeonato", "Serie A (Brazil)", "Brazil", 11),
    "MEX": ("soccer_mexico_ligamx", "Liga MX", "Mexico", 12),
}


def sport_key(code: str) -> str | None:
    return LEAGUE_TO_SPORT[code][0] if code in LEAGUE_TO_SPORT else None


def candidate_sports(store: Store, sel_home: str, sel_away: str) -> list[str]:
    """Narrow the query to the competition(s) this matchup could appear in."""
    rh = store.registry.get(sel_home)
    ra = store.registry.get(sel_away)
    if not rh or not ra:
        return list(SPORT_META)
    if rh["scope"] == "intl" and ra["scope"] == "intl":
        return ["soccer_fifa_world_cup", "soccer_uefa_european_championship"]
    if rh["scope"] == "club" and ra["scope"] == "club":
        lh, la = rh["league"], ra["league"]
        if lh == la and sport_key(lh):
            return [sport_key(lh), "soccer_uefa_champs_league"]
        keys = {sport_key(lh), sport_key(la)} - {None}
        return ["soccer_uefa_champs_league", *sorted(keys)]
    return list(SPORT_META)


ODDSAPI_ALIASES = {
    "manchesterunited": "man-united", "manchestercity": "man-city",
    "hullcity": "hull", "ipswichtown": "ipswich", "leicestercity": "leicester",
    "norwichcity": "norwich", "coventrycity": "coventry", "derbycounty": "derby",
    "stokecity": "stoke", "swanseacity": "swansea", "cardiffcity": "cardiff",
    "westbromwichalbion": "west-brom", "sheffieldwednesday": "sheffield-weds",
    "queensparkrangers": "qpr", "prestonnorthend": "preston",
    "blackburnrovers": "blackburn", "bristolcity": "bristol-city",
    "newcastleunited": "newcastle", "wolverhamptonwanderers": "wolves",
    "tottenhamhotspur": "tottenham", "westhamunited": "west-ham",
    "brightonandhovealbion": "brighton", "nottinghamforest": "nott-m-forest",
    "leedsunited": "leeds", "parissaintgermain": "paris-sg",
    "atleticomadrid": "ath-madrid", "athleticbilbao": "ath-bilbao",
    "realsociedad": "sociedad", "realbetis": "betis",
    "bayernmunich": "bayern-munich", "borussiadortmund": "dortmund",
    "borussiamonchengladbach": "m-gladbach", "bayerleverkusen": "leverkusen",
    "eintrachtfrankfurt": "ein-frankfurt", "internazionale": "inter",
    "intermilan": "inter", "acmilan": "milan", "asroma": "roma",
    "sportinglisbon": "sp-lisbon", "psveindhoven": "psv-eindhoven",
    "losangelesgalaxy": "los-angeles-galaxy", "lagalaxy": "los-angeles-galaxy",
    "losangelesfc": "los-angeles-fc", "atlantaunited": "atlanta-utd",
    "stlouiscity": "st-louis-city", "intermiamicf": "inter-miami",
    "atleticosanluis": "atl-san-luis", "atleticomineiro": "atletico-mg",
    "atleticoparanaense": "athletico-pr", "fortunasittard": "for-sittard",
    "vitoriasc": "guimaraes", "vitoriaguimaraes": "guimaraes", "tigres": "tigres-uanl",
    "amedsk": "amedspor", "erzurumbb": "erzurumspor", "basaksehir": "buyuksehyr",
    "istanbulbasaksehir": "buyuksehyr", "atlantaunitedfc": "atlanta-utd",
}


_CLUB_TOKENS = {"fc", "cf", "sc", "ac", "as", "rc", "ca", "cs", "cp", "bc", "jk", "sk", "afc",
                "fsv", "vfb", "sv", "tsg", "ud", "sd", "us", "fk", "club", "cd", "de", "deportivo",
                "1", "04", "05", "09", "1899", "enschede"}


def _bare(name: str) -> str:
    """A club name without its legal-form furniture: '1. FC Köln' -> 'koln'."""
    toks = [t for t in re.split(r"[\s.\-]+", str(name).lower()) if t and t not in _CLUB_TOKENS]
    return norm_key(" ".join(toks)) or norm_key(name)


def _match_in_pool(pool: dict, name: str) -> str | None:
    """Exact, then bare-name exact, then containment, then a close fuzzy match —
    all inside ONE pool (a scope, optionally narrowed to one league)."""
    k = norm_key(name)
    for tid, (nk, _bk) in pool.items():
        if nk == k:
            return tid
    bk = _bare(name)
    hits = [tid for tid, (_nk, pb) in pool.items() if pb == bk]
    if len(hits) == 1:
        return hits[0]
    if len(bk) >= 5:
        cont = [(tid, pb) for tid, (_nk, pb) in pool.items()
                if len(pb) >= 5 and (bk in pb or pb in bk)]
        if len(cont) == 1:
            return cont[0][0]
        if len(cont) > 1:          # 'atletico' is in many names: keep the tightest fit
            cont.sort(key=lambda t: abs(len(t[1]) - len(bk)))
            if abs(len(cont[0][1]) - len(bk)) < abs(len(cont[1][1]) - len(bk)):
                return cont[0][0]
    close = difflib.get_close_matches(k, [nk for nk, _ in pool.values()], n=1, cutoff=0.86)
    if close:
        return next(tid for tid, (nk, _) in pool.items() if nk == close[0])
    return None


def resolve_team(store: Store, name: str, scope: str, league: str | None = None) -> str | None:
    """Map a bookmaker/schedule team name onto our registry id. When the source
    says which league the match belongs to, resolution is confined to that
    league's clubs first, and never falls back to a fuzzy guess outside it:
    that is how Liga MX 'Tigres' once became Argentina's Tigre."""
    k = norm_key(name)
    if k in ODDSAPI_ALIASES:
        tid = ODDSAPI_ALIASES[k]
        return tid if tid in store.registry else None
    pools = store.__dict__.setdefault("_name_pools", {})

    def pool_for(lg):
        key = (scope, lg)
        if key not in pools:       # built once per store; rebuilt with each refresh
            pools[key] = {tid: (norm_key(r["name"]), _bare(r["name"]))
                          for tid, r in store.registry.items()
                          if r["scope"] == scope and r["active"]
                          and (lg is None or r["league"] == lg)}
        return pools[key]

    if league:
        hit = _match_in_pool(pool_for(league), name)
        if hit:
            return hit
        return next((tid for tid, (nk, _) in pool_for(None).items() if nk == k), None)
    hit = _match_in_pool(pool_for(None), name)
    if hit:
        return hit
    if scope == "intl" and (slugged := name.lower().replace(" ", "-") + "@intl") in store.registry:
        return slugged
    return None


def _label(market: str, _line, _subject, name: str, point) -> str:
    if market == "h2h":
        return name if name == "Draw" else f"{name} win"
    if market == "totals":
        return f"{name} {float(point):g} goals"
    if market == "btts":
        return f"Both teams score: {name}"
    return f"{name} {float(point):+g}"


def _spec(store: Store, ev: dict) -> dict | None:
    """What the engine needs to grade one fixture: the model's probability of
    every 1X2, total, both-teams-score and handicap outcome from its score
    matrix. None when a side cannot be matched to our data."""
    scope, neutral = SPORT_META.get(ev.get("sport_key"), ("club", False))
    home, away = ev.get("home_team") or "", ev.get("away_team") or ""
    hid, aid = resolve_team(store, home, scope), resolve_team(store, away, scope)
    if not hid or not aid or hid == aid:
        return None
    eg = expected_goals(store, hid, aid, neutral)
    mat = score_matrix(eg["lambda_home"], eg["lambda_away"])
    g = np.arange(MAX_GOALS + 1)
    Hm, Am = np.meshgrid(g, g, indexing="ij")

    def model_prob(market, _line, subject, name, point):
        if subject is not None:
            return None
        if market == "h2h":
            return {home: float(mat[Hm > Am].sum()), "Draw": float(np.trace(mat)), away: float(mat[Hm < Am].sum())}.get(name)
        if market == "btts":
            yes = float(mat[(Hm > 0) & (Am > 0)].sum())
            return {"Yes": yes, "No": 1 - yes}.get(name)
        if point is None or float(point) * 2 != round(float(point) * 2):
            return None                                   # quarter lines split the stake: not priced
        pt = float(point)
        if market == "totals" and name in ("Over", "Under"):
            over, push = float(mat[(Hm + Am) > pt].sum()), float(mat[(Hm + Am) == pt].sum())
            return (over if name == "Over" else 1 - over - push, push)
        if market == "spreads" and name in (home, away):
            diff = (Hm - Am) if name == home else (Am - Hm)
            return (float(mat[diff + pt > 0].sum()), float(mat[diff + pt == 0].sum()))
        return None

    return {"model_prob": model_prob, "label": _label, "market_weight": MARKET_WEIGHT,
            "n_outcomes": lambda market: 3 if market == "h2h" else 2, "extra": {"home_id": hid, "away_id": aid}}


def edges(key: str | None, store: Store, sel_home: str = "", sel_away: str = "") -> dict:
    """The soccer Edge board. With no fixture selected: the match-winner price
    of every league that plays in the next two days (one shared scan a league).
    With a fixture: free schedule calls locate it, then one shared per-game
    scan prices 1X2, totals, both teams to score and handicaps (4 credits; 0
    if no book lists it yet)."""
    per_event = lambda ev: _spec(store, ev)
    if not (sel_home and sel_away):
        return {**edge.edges("soccer", list(SPORT_META), "h2h", key, per_event=per_event), "selected": None}
    empty = {"sport": "soccer", "bets": [], "watch": [], "fixtures": 0, "all_evaluated": 0, "selected": None, "targeted": None}
    key = edge.api_key(key)
    if not key:
        return {**empty, "error": "no_key", "detail": edge.ERROR_TEXT["no_key"]}
    left = None
    for sport in candidate_sports(store, sel_home, sel_away):
        scope = SPORT_META.get(sport, ("club", False))[0]
        listed, err, left = edge.odds_get(f"/sports/{sport}/events", {}, key)
        if err in ("invalid_key", "quota"):
            return {**empty, "error": err, "detail": edge.ERROR_TEXT[err], "remaining_credits": left}
        hit = next((e for e in listed or [] if {resolve_team(store, e.get("home_team") or "", scope),
                                                 resolve_team(store, e.get("away_team") or "", scope)} == {sel_home, sel_away}), None)
        if hit:
            out = edge.edges("soccer", [sport], "h2h,totals,btts,spreads", key, per_event=per_event,
                             window_h=14 * 24, event_id=hit["id"], top=60)
            return {**out, "targeted": sport,
                    "selected": {"match": f"{hit['home_team']} vs {hit['away_team']}", "commence": hit.get("commence_time"),
                                 "bets": out["bets"] + out["watch"]}}
    return {**empty, "remaining_credits": left, "note": "No sportsbook lists this fixture yet, so no credits were spent."}
