"""Soccer names: the league table and matching a sportsbook's or feed's team
name to our registry."""
from __future__ import annotations

import difflib
import re

from .data_store import Store, norm_key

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
