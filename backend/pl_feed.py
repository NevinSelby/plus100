"""The Premier League's official data feed, as soccer predictions use it: each
club's current squad (transfer-aware, with minutes and photos) and the
availability flags the league publishes daily. Other leagues get the same from
ESPN and TheSportsDB (backend/espn.py, backend/app.py).
"""
from __future__ import annotations

import time

import requests

from .bestbets import resolve_team
from .data_store import Store, norm_key

BASE = "https://fantasy.premierleague.com/api"
UA = {"User-Agent": "Mozilla/5.0 (Plus100)"}
_cache: dict = {}
TTL = 1800  # 30 min
# the feed's short names -> our registry ids where normalization differs
TEAM_ALIASES = {
    "manutd": "man-united", "mancity": "man-city", "spurs": "tottenham",
    "nottmforest": "nott-m-forest", "sheffieldutd": "sheffield-united",
}
POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def get(url: str):
    key = url
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    data = r.json()
    _cache[key] = (time.time(), data)
    return data


def team_map(store: Store, teams: list) -> dict:
    """The feed's team id -> our registry id (None when a club cannot be placed)."""
    return {t["id"]: TEAM_ALIASES.get(norm_key(t["name"])) or resolve_team(store, t["name"], "club", "E0") for t in teams}


def _club(store: Store, registry_id: str):
    """(feed payload, the feed's team id) for a Premier League club, else None."""
    try:
        boot = get(f"{BASE}/bootstrap-static/")
    except Exception:  # noqa: BLE001
        return None
    team_id = next((fid for fid, rid in team_map(store, boot["teams"]).items() if rid == registry_id), None)
    return None if team_id is None else (boot, team_id)


def club_squad(store: Store, registry_id: str) -> list[dict]:
    """Full CURRENT squad for a Premier League club from the league's feed: complete,
    transfer-aware, with availability flags and photos. Empty list for non-PL teams."""
    hit = _club(store, registry_id)
    if not hit:
        return []
    boot, team_id = hit
    out = []
    for e in boot["elements"]:
        if e["team"] != team_id:
            continue
        if e["status"] in ("i", "s", "u", "n"):     # injured / suspended / gone
            continue
        out.append({
            "name": e["web_name"],
            "bucket": POS[e["element_type"]],
            "pos": {"GK": "Goalkeeper", "DEF": "Defender",
                    "MID": "Midfielder", "FWD": "Forward"}[POS[e["element_type"]]],
            "minutes": e["minutes"],
            "sel": float(e["selected_by_percent"] or 0),     # how widely he is picked in the league's own game: breaks ties for who starts
            "img": f"https://resources.premierleague.com/premierleague/photos/players/250x250/p{e['code']}.png",
        })
    return out


def club_unavailable(store: Store, registry_id: str) -> list[str]:
    """Names the official live feed flags unavailable or doubtful for a Premier
    League club: injured/suspended/unavailable status, or a stated chance of
    playing at 50% or less. Updated daily by the league itself."""
    hit = _club(store, registry_id)
    if not hit:
        return []
    boot, team_id = hit
    return [e["web_name"] for e in boot["elements"] if e["team"] == team_id and (
        e["status"] in ("i", "s", "u") or (e.get("chance_of_playing_next_round") or 100) <= 50)]
