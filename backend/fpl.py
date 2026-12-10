"""Fantasy Premier League integration.

Expected FPL points (xPts) per player for the next gameweek, built on the same
match model as everything else:
  - our Dixon-Coles model supplies each fixture's expected goals and clean-sheet
    probability against the SPECIFIC opponent
  - the FPL API supplies each player's price, role, availability, minutes and
    per-90 expected stats (xG, xA)
  - a player's expected output = his share of his team's attacking pool, scaled
    by what our model expects his team to produce in this exact fixture

Honest limits: player-vs-player marking data does not exist publicly; xPts is
opponent-adjusted, not man-marking-adjusted. The FPL feed resets every player's
minutes and expected stats at the start of a season, so early-season shares
lean on a price prior (what the game charges for a player) that fades out over
roughly five gameweeks of real minutes.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from .data_store import Store, norm_key
from .model import expected_goals, score_matrix

BASE = "https://fantasy.premierleague.com/api"
UA = {"User-Agent": "Mozilla/5.0 (Plus100)"}

_cache: dict = {}
TTL = 1800  # 30 min
CACHE_MAX = 200     # entries; element summaries are fetched per player, so cap the growth

# FPL short names -> our registry ids where normalization differs
FPL_TEAM_ALIASES = {
    "manutd": "man-united", "mancity": "man-city", "spurs": "tottenham",
    "nottmforest": "nott-m-forest", "sheffieldutd": "sheffield-united",
}
POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
GOAL_PTS = {1: 10, 2: 6, 3: 5, 4: 4}
CS_PTS = {1: 4, 2: 4, 3: 1, 4: 0}

# Out-of-sample quality of the projection (scripts/fpl_quality2.py): rank
# correlation with what players actually scored the FOLLOWING season, on 734
# real season-to-season player pairs. Shown on the About page.
FANTASY_EVAL = {
    "pairs": 734,
    "xg_only": 0.384, "record_only": 0.525, "blended": 0.543,
    "measured": "2026-09-16",
    "note": "Rank correlation with what players actually scored the FOLLOWING "
            "season, measured on 734 real season-to-season pairs. Projecting from "
            "shot quality alone ranks players at 0.38; a player's own scoring "
            "record alone at 0.53; the shipped blend of both at 0.54.",
}


def _get(url: str):
    key = ("http", url)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    data = r.json()
    _cache[key] = (time.time(), data)
    while len(_cache) > CACHE_MAX:
        del _cache[min(_cache, key=lambda k: _cache[k][0])]      # drop the oldest
    return data


def _team_map(store: Store, teams: list) -> dict:
    out = {}
    for t in teams:
        k = norm_key(t["name"])
        tid = FPL_TEAM_ALIASES.get(k)
        if not tid:
            for rid, r in store.registry.items():
                if r["scope"] == "club" and r["active"] and norm_key(r["name"]) == k:
                    tid = rid
                    break
        out[t["id"]] = {"fpl": t, "registry_id": tid}
    return out


def _fixture_model(store: Store, hid: str, aid: str) -> dict:
    eg = expected_goals(store, hid, aid, neutral=False)
    mat = score_matrix(eg["lambda_home"], eg["lambda_away"])
    return {
        "xg_home": round(eg["lambda_home"], 2), "xg_away": round(eg["lambda_away"], 2),
        "cs_home": round(float(mat[:, 0].sum()), 3),   # away scores 0
        "cs_away": round(float(mat[0, :].sum()), 3),   # home scores 0
    }


def next_gameweek(store: Store) -> dict:
    boot = _get(f"{BASE}/bootstrap-static/")
    events = boot["events"]
    nxt = next((e for e in events if e.get("is_next")), None) or \
          next((e for e in events if not e.get("finished")), None)
    if not nxt:
        return {"error": "season_over", "detail": "No upcoming gameweek found."}
    gw = nxt["id"]
    fixtures = [f for f in _get(f"{BASE}/fixtures/?event={gw}") if not f.get("finished")]
    tmap = _team_map(store, boot["teams"])

    # per-fixture model numbers (team goals + clean sheets vs the actual opponent).
    # A LIST per team: in a double gameweek a team has two fixtures and its
    # players earn points in both, so every fixture must be priced, not just
    # whichever one happened to be parsed last.
    fixture_ctx: dict[int, list] = {}   # fpl team id -> [context, ...]
    fixtures_out = []
    for f in fixtures:
        th, ta = tmap.get(f["team_h"]), tmap.get(f["team_a"])
        if not th or not ta or not th["registry_id"] or not ta["registry_id"]:
            continue
        fm = _fixture_model(store, th["registry_id"], ta["registry_id"])
        fixture_ctx.setdefault(f["team_h"], []).append(
            {"team_xg": fm["xg_home"], "opp_xg": fm["xg_away"],
             "p_cs": fm["cs_home"], "opp": ta["fpl"]["short_name"], "home": True})
        fixture_ctx.setdefault(f["team_a"], []).append(
            {"team_xg": fm["xg_away"], "opp_xg": fm["xg_home"],
             "p_cs": fm["cs_away"], "opp": th["fpl"]["short_name"], "home": False})
        fixtures_out.append({
            "home": th["fpl"]["name"], "away": ta["fpl"]["name"],
            "kickoff": f.get("kickoff_time"), **fm,
        })

    # attacking pools per team (top players by minutes define the XI-ish pool).
    # Early in a season everyone's rates are one game old, so shares also lean on
    # a price prior (what the market thinks of the player) that fades out as real
    # minutes arrive — about five full gameweeks to fully trust the rates.
    els = boot["elements"]
    gws_played = max(0, (gw or 1) - 1)
    max_mins = max((e["minutes"] for e in els), default=0)
    maturity = min(max_mins / (90.0 * 5), 1.0)
    # the gameweek's own average team xG and clean-sheet chance anchor the
    # fixture factor in _xpts (an "average fixture" is this week's average)
    ctx_all = [c for cs in fixture_ctx.values() for c in cs]
    gw_xg = sum(c["team_xg"] for c in ctx_all) / max(len(ctx_all), 1)
    gw_cs = sum(c["p_cs"] for c in ctx_all) / max(len(ctx_all), 1)
    pools: dict[int, dict] = {}
    for team_id in fixture_ctx:
        squad = [e for e in els if e["team"] == team_id]
        squad.sort(key=lambda e: (-e["minutes"], -e["now_cost"]))
        xi = [e for e in squad[:14] if e["minutes"] > 0] or squad[:11]
        pool_g = sum(_per90(e, "expected_goals") for e in xi) or 1e-9
        pool_a = sum(_per90(e, "expected_assists") for e in xi) or 1e-9
        outf = [e for e in xi if e["element_type"] != 1]
        minp = min((e["now_cost"] for e in outf), default=40)
        pr = {e["id"]: max(e["now_cost"] - minp, 0) ** 1.3 for e in outf}
        pools[team_id] = {"g": pool_g, "a": pool_a, "pr": pr,
                          "prsum": sum(pr.values()) or 1e-9,
                          "maturity": maturity, "gws": gws_played,
                          "gw_xg": gw_xg, "gw_cs": gw_cs}

    players = []
    xp_all: dict[int, float] = {}       # EVERY playable player, not just the top 250
    for e in els:
        ctxs = fixture_ctx.get(e["team"])
        if not ctxs:
            continue
        xps = [_xpts(e, c, pools[e["team"]]) for c in ctxs]
        if any(x is None for x in xps):
            continue
        total = round(sum(x["total"] for x in xps), 2)
        parts = {k: round(sum(x["parts"][k] for x in xps), 2)
                 for k in xps[0]["parts"]}
        xp_all[e["id"]] = total
        players.append({
            "id": e["id"], "name": e["web_name"],
            "photo": f"https://resources.premierleague.com/premierleague/photos/players/250x250/p{e['code']}.png",
            "team": tmap[e["team"]]["fpl"]["short_name"],
            "opp": " + ".join(c["opp"] for c in ctxs),
            "home": ctxs[0]["home"], "pos": POS[e["element_type"]],
            "price": e["now_cost"] / 10, "owned_pct": float(e["selected_by_percent"] or 0),
            "status": e["status"], "news": (e.get("news") or "")[:90],
            "xpts": total, "breakdown": parts,
        })
    players.sort(key=lambda p: -p["xpts"])

    return {
        "gameweek": gw, "name": nxt["name"], "deadline": nxt["deadline_time"],
        "fixtures": fixtures_out,
        "players": players[:250],
        "xp_all": xp_all,
        "teams_with_fixture": list(fixture_ctx.keys()),
        "preseason": gw == 1 and all(e["minutes"] == 0 for e in els[:50]),
        "note": ("Expected points for the next gameweek, adjusted for each player's actual "
                 "opponent using the match model. Early in the season a player's share of his "
                 "team's attack leans on his price as a prior; it shifts to his real minutes and "
                 "expected stats over about five gameweeks."),
    }


def _club_fpl(store: Store, registry_id: str):
    """(bootstrap payload, FPL team id) for a Premier League club, else None."""
    try:
        boot = _get(f"{BASE}/bootstrap-static/")
    except Exception:  # noqa: BLE001
        return None
    tmap = _team_map(store, boot["teams"])
    fpl_id = next((fid for fid, v in tmap.items() if v["registry_id"] == registry_id), None)
    return None if fpl_id is None else (boot, fpl_id)


def club_squad(store: Store, registry_id: str) -> list[dict]:
    """Full CURRENT squad for a Premier League club from the FPL API — complete,
    transfer-aware, with availability flags and photos. Empty list for non-PL teams."""
    hit = _club_fpl(store, registry_id)
    if not hit:
        return []
    boot, fpl_id = hit
    out = []
    for e in boot["elements"]:
        if e["team"] != fpl_id:
            continue
        if e["status"] in ("i", "s", "u", "n"):     # injured / suspended / gone
            continue
        out.append({
            "name": e["web_name"],
            "bucket": POS[e["element_type"]],
            "pos": {"GK": "Goalkeeper", "DEF": "Defender",
                    "MID": "Midfielder", "FWD": "Forward"}[POS[e["element_type"]]],
            "minutes": e["minutes"], "price": e["now_cost"] / 10,
            "sel": float(e["selected_by_percent"] or 0),
            "img": f"https://resources.premierleague.com/premierleague/photos/players/250x250/p{e['code']}.png",
        })
    return out


def club_unavailable(store: Store, registry_id: str) -> list[dict]:
    """Players flagged unavailable or doubtful by the OFFICIAL live FPL feed for a
    Premier League club: injured/suspended/unavailable status, or a stated chance
    of playing at 50% or less. Updated daily by the league itself."""
    hit = _club_fpl(store, registry_id)
    if not hit:
        return []
    boot, fpl_id = hit
    out = []
    for e in boot["elements"]:
        if e["team"] != fpl_id:
            continue
        chance = e.get("chance_of_playing_next_round")
        if e["status"] in ("i", "s", "u") or (chance is not None and chance <= 50):
            why = {"i": "injured", "s": "suspended", "u": "unavailable"}.get(
                e["status"], f"{chance}% chance of playing")
            out.append({"name": e["web_name"], "why": why,
                        "news": (e.get("news") or "")[:80]})
    return out


def _per90(e: dict, field: str) -> float:
    """Per-90 rate, shrunk toward zero on thin samples instead of zeroed out —
    vital in the first weeks of a season when everyone has one game played."""
    mins = e["minutes"]
    if mins <= 0:
        return 0.0
    try:
        v = float(e.get(field) or 0) / mins * 90
    except (TypeError, ValueError):
        return 0.0
    return v * min(mins / 400.0, 1.0)


def _num(x, d: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


# Fitted on 734 real season-to-season player pairs (scripts/fpl_quality2.py):
# predicting a player's NEXT season from the one before, the xG-driven projection
# alone ranks players at 0.38, his realised points rate alone at 0.53, and this
# blend at 0.54 — the best of the three. Weights swept, not guessed.
FORM_WEIGHT = 0.60
FORM_CONF_MINUTES = 900.0         # minutes before the realised rate is fully trusted


def _xpts(e: dict, ctx: dict, pool: dict):
    """Expected FPL points for one player in one fixture."""
    mins = e["minutes"]
    status = e["status"]
    if status in ("i", "s", "u", "n"):        # injured / suspended / unavailable
        return None
    # chance of featuring: starts matter more than raw minutes (a regular starter
    # who missed a month still starts; a super-sub with many minutes may not)
    starts = e.get("starts") or 0
    gws = max(pool.get("gws", 1), 1)
    if mins > 0:
        p_play = min(0.95, max(0.15, 0.7 * min(starts / gws, 1.0)
                               + 0.3 * min(mins / (90.0 * gws), 1.0)))
    else:
        p_play = 0.2
    chance = e.get("chance_of_playing_next_round")
    if chance is not None:                    # respect flags on every status, not just "doubtful"
        p_play *= chance / 100
    p60 = p_play * 0.85

    pos = e["element_type"]
    mat = pool.get("maturity", 1.0)
    prior = min(pool.get("pr", {}).get(e["id"], 0.0) / pool.get("prsum", 1e-9), 0.45)
    share_g = mat * min(_per90(e, "expected_goals") / pool["g"], 0.45) + (1 - mat) * prior
    share_a = mat * min(_per90(e, "expected_assists") / pool["a"], 0.45) + (1 - mat) * prior
    e_goals = ctx["team_xg"] * share_g * p_play
    e_assists = ctx["team_xg"] * 0.72 * share_a * p_play   # ~72% of goals are assisted

    appearance = p_play + p60
    goals_pts = e_goals * GOAL_PTS[pos]
    assist_pts = e_assists * 3
    cs_pts = CS_PTS[pos] * ctx["p_cs"] * p60
    conceded_pen = -(ctx["opp_xg"] / 2) * p60 if pos in (1, 2) else 0.0
    games = max(mins / 90, 1)
    bonus = (e.get("bonus", 0) / games) * p_play
    saves = (e.get("saves", 0) / games) / 3 * p60 if pos == 1 else 0.0
    cards = -0.12 * p_play

    # 2025/26 rule: 2 pts for reaching the defensive-contribution threshold
    # (10 actions for defenders, 12 for everyone else). Probability of reaching
    # it approximated from the player's own per-90 rate.
    dc90 = _num(e.get("defensive_contribution_per_90"))
    thr = 10.0 if pos == 2 else 12.0
    p_dc = min(max((dc90 - 0.55 * thr) / (0.9 * thr), 0.0), 0.92) if pos != 1 else 0.0
    dc_pts = 2.0 * p_dc * p60

    total = (appearance + goals_pts + assist_pts + cs_pts + conceded_pen + bonus
             + saves + cards + dc_pts)

    # Anchor on what the player has actually scored, adjusted for this fixture.
    # Attackers ride their team's expected goals; keepers and defenders ride the
    # clean-sheet chance. Both are expressed relative to an average fixture.
    ppg = _num(e.get("points_per_game"))
    form_pts = 0.0
    if ppg > 0 and mins > 0:
        if pos in (1, 2):
            fixture = 0.55 + 0.45 * (ctx["p_cs"] / max(pool["gw_cs"], 1e-9))
        else:
            fixture = 0.55 + 0.45 * (ctx["team_xg"] / max(pool["gw_xg"], 1e-9))
        fixture = max(0.55, min(1.6, fixture))
        form_pts = ppg * p_play * fixture
        w = FORM_WEIGHT * min(mins / FORM_CONF_MINUTES, 1.0)
        blended = (1 - w) * total + w * form_pts
    else:
        w, blended = 0.0, total

    return {
        "total": round(blended, 2),
        "parts": {
            "appearance": round(appearance * (1 - w), 2),
            "goals": round(goals_pts * (1 - w), 2),
            "assists": round(assist_pts * (1 - w), 2),
            "clean_sheet": round(cs_pts * (1 - w), 2),
            "bonus": round((bonus + saves) * (1 - w), 2),
            "defending": round(dc_pts * (1 - w), 2),
            "other": round((conceded_pen + cards) * (1 - w), 2),
            "his_scoring_record": round(form_pts * w, 2),
        },
    }


def entry_analysis(store: Store, entry_id: int) -> dict:
    """Analyze a user's actual FPL squad (works once the season has started)."""
    gw_data = next_gameweek(store)
    if gw_data.get("error"):
        return gw_data
    gw = gw_data["gameweek"]
    try:
        entry = _get(f"{BASE}/entry/{entry_id}/")
    except requests.HTTPError:
        return {"error": "entry_not_found",
                "detail": "Couldn't find that FPL team ID. It's the number in your team's "
                          "URL on fantasy.premierleague.com."}
    picks = None
    for g in (gw - 1, gw):     # last saved squad
        try:
            picks = _get(f"{BASE}/entry/{entry_id}/event/{g}/picks/")
            break
        except requests.HTTPError:
            continue
    if not picks:
        return {"error": "no_picks",
                "detail": "Your squad isn't visible yet. FPL publishes squads once the "
                          "season starts, so check back after Gameweek 1 kicks off.",
                "entry_name": entry.get("name")}

    # Build the squad from the FULL element table, never the truncated top-250
    # list: an injured player, a cheap bench player, or a blank-gameweek player
    # must still count toward the club rule and stay visible as a sell candidate.
    boot = _get(f"{BASE}/bootstrap-static/")
    els = {e["id"]: e for e in boot["elements"]}
    short = {t["id"]: t["short_name"] for t in boot["teams"]}
    with_fixture = set(gw_data.get("teams_with_fixture") or [])
    by_id = {p["id"]: p for p in gw_data["players"]}
    xp_all = gw_data.get("xp_all") or {}
    squad = []
    for pk in picks["picks"]:
        e = els.get(pk["element"])
        if not e:
            continue
        pl = by_id.get(pk["element"]) or {
            "id": e["id"], "name": e["web_name"],
            "photo": f"https://resources.premierleague.com/premierleague/photos/players/250x250/p{e['code']}.png",
            "team": short.get(e["team"], "?"), "opp": None, "home": None,
            "pos": POS[e["element_type"]], "price": e["now_cost"] / 10,
            "owned_pct": float(e["selected_by_percent"] or 0),
            "status": e["status"], "news": (e.get("news") or "")[:90],
            "xpts": round(xp_all.get(e["id"], 0.0), 2), "breakdown": None,
            "value": 0.0,
        }
        squad.append({**pl, "team_id": e["team"], "is_captain": pk["is_captain"],
                      "multiplier": pk["multiplier"]})
    squad.sort(key=lambda p: -p["xpts"])
    # best legal XI, not just the 11 highest scorers regardless of position
    xi, cap_id, _vice_id = (_best_xi(squad, {p["id"]: p["xpts"] for p in squad})
                            if len(squad) >= 11 else (squad, None, None))
    starters = xi
    best_captain = next((p for p in starters if p["id"] == cap_id),
                        starters[0] if starters else None)
    xi_total = round(sum(p["xpts"] for p in starters) +
                     (best_captain["xpts"] if best_captain else 0), 1)
    weakest = min(starters, key=lambda p: p["xpts"]) if starters else None
    upgrades = []
    if weakest:
        upgrades = [p for p in gw_data["players"]
                    if p["pos"] == weakest["pos"] and p["price"] <= weakest["price"] + 0.5
                    and p["xpts"] > weakest["xpts"] + 0.5
                    and p["id"] not in {q["id"] for q in squad}][:3]
    # The advice engine scans every legal, affordable swap and recommends AT MOST
    # one, and only when the projected gain clearly beats doing nothing.
    bank = (picks.get("entry_history") or {}).get("bank", 0) / 10.0
    squad_ids = {p["id"] for p in squad}
    best = None
    for out_p in squad:
        # a player whose club simply has no fixture this week keeps his value
        # beyond the blank; don't sell him for a one-week rental
        if out_p["team_id"] not in with_fixture and out_p["status"] == "a" and with_fixture:
            continue
        for cand in gw_data["players"]:
            if cand["pos"] != out_p["pos"] or cand["id"] in squad_ids:
                continue
            if cand["price"] > out_p["price"] + bank + 1e-9:     # money restriction
                continue
            others = [q for q in squad if q["id"] != out_p["id"]]
            club = els.get(cand["id"], {}).get("team")
            if sum(1 for q in others if q["team_id"] == club) >= 3:
                continue                                          # 3-per-club rule
            gain = cand["xpts"] - out_p["xpts"]
            if best is None or gain > best["gain"]:
                best = {"out": out_p["name"], "out_xpts": out_p["xpts"],
                        "in": cand["name"], "in_xpts": cand["xpts"],
                        "gain": round(gain, 2),
                        "cost_delta": round(cand["price"] - out_p["price"], 1)}
    if best and best["gain"] >= GAIN_BAR:
        advice = {"action": "transfer", **best,
                  "reason": (f"Use a free transfer: {best['out']} "
                             f"({best['out_xpts']} xPts) out, {best['in']} "
                             f"({best['in_xpts']} xPts) in: {best['gain']} more projected "
                             f"points this week, within your budget (£{bank:.1f}m banked). "
                             "We only ever suggest one move at a time; you may have "
                             "more free transfers banked (the game lets you keep up "
                             "to five), so check your count in the official app.")}
    else:
        advice = {"action": "hold",
                  "reason": ((f"The best affordable swap gains only "
                              f"{best['gain']:.1f} projected points, inside projection "
                              "noise. ") if best else
                             "No affordable, rule-legal upgrade exists this week. ")
                            + "Bank the free transfer; it rolls over."}
    return {
        "entry_name": entry.get("name"), "manager": f'{entry.get("player_first_name", "")} {entry.get("player_last_name", "")}'.strip(),
        "gameweek": gw, "squad": squad,
        "best_captain": best_captain["name"] if best_captain else None,
        "projected_points": xi_total,
        "weakest_starter": weakest["name"] if weakest else None,
        "upgrade_ideas": upgrades,
        "bank": bank,
        "transfer_advice": advice,
        "advice_note": ("Prices here are current buy prices; your personal selling "
                        "prices can differ by up to £0.5m, so double-check in the "
                        "official app before confirming."),
    }


# ---------------- the persistent model team ----------------
# One shared squad that PLAYS BY THE RULES: built once a season from that
# gameweek's expected points, then at most the banked free transfers each
# gameweek (never a hit), selling-price simplification noted. Scoring starts at
# the gameweek the squad was created; nothing is back-scored.
# State lives in Supabase (fpl_state) so it survives restarts; local file fallback.

_MODEL_LOCK = threading.Lock()
STATE_FILE = Path(__file__).resolve().parent.parent / "data" / "fpl_state.json"
GAIN_BAR = 0.7        # below this a swap is projection noise: bank the transfer
SQUAD_SLOTS = {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
BUDGET = 100.0
FORMATIONS_XI = [(3, 4, 3), (3, 5, 2), (4, 3, 3), (4, 4, 2), (4, 5, 1),
                 (5, 2, 3), (5, 3, 2), (5, 4, 1)]


def _sb_conf():
    u = os.environ.get("SUPABASE_URL", "").rstrip("/")
    k = os.environ.get("SUPABASE_SERVICE_KEY", "")
    return (u, k) if u and k else None


def _sb_h(k):
    return {"apikey": k, "Authorization": f"Bearer {k}", "Content-Type": "application/json"}


UNAVAILABLE = object()   # the record store answered with an error or not at all


def state_get(key: str):
    """The stored value, None when the store says there is none, UNAVAILABLE when
    it could not be asked. Callers must never treat UNAVAILABLE as "no state":
    that is how a real squad gets overwritten by a fresh seed."""
    conf = _sb_conf()
    if conf:
        u, k = conf
        try:
            r = requests.get(f"{u}/rest/v1/fpl_state", headers=_sb_h(k), timeout=10,
                             params={"key": f"eq.{key}", "select": "value"})
            if r.status_code == 200:
                rows = r.json()
                return rows[0]["value"] if rows else None
            return UNAVAILABLE
        except Exception:  # noqa: BLE001
            return UNAVAILABLE
    try:
        return json.loads(STATE_FILE.read_text()).get(key)
    except Exception:  # noqa: BLE001
        return None


def state_probe(key: str = "model_squad") -> dict:
    """What the record store answers right now (status and a short body), for the admin page.
    Never includes the key."""
    conf = _sb_conf()
    if not conf:
        return {"configured": False}
    u, k = conf
    try:
        r = requests.get(f"{u}/rest/v1/fpl_state", headers=_sb_h(k), timeout=10,
                         params={"key": f"eq.{key}", "select": "key"})
        return {"configured": True, "status": r.status_code, "body": r.text[:160]}
    except Exception as e:  # noqa: BLE001
        return {"configured": True, "status": None, "body": f"{type(e).__name__}: {str(e)[:120]}"}


def state_put(key: str, value, insert_only: bool = False) -> bool:
    """Save a value. insert_only never replaces an existing row (used for seeds)."""
    saved = False
    conf = _sb_conf()
    if conf:
        u, k = conf
        try:
            res = "ignore-duplicates" if insert_only else "merge-duplicates"
            r = requests.post(f"{u}/rest/v1/fpl_state", json=[{"key": key, "value": value}],
                              headers=_sb_h(k) | {"Prefer": f"resolution={res},return=minimal"},
                              timeout=10)
            saved = r.status_code in (200, 201, 204)
        except Exception:  # noqa: BLE001
            pass
    try:
        d = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
        d[key] = value
        STATE_FILE.write_text(json.dumps(d))
    except Exception:  # noqa: BLE001
        pass
    return saved


def _last_saved() -> dict | None:
    """The record as last written to the repository copy. Shown while the
    record store is unreachable; never advanced from there."""
    try:
        st = json.loads(STATE_FILE.read_text())["model_squad"]
    except (OSError, ValueError, KeyError):
        return None
    return {"season": st.get("season"), "created_gw": st["created_gw"],
            "through_gw": max((sc["gw"] for sc in st["scores"]), default=None),
            "points": sum(sc["points"] for sc in st["scores"]), "scores": st["scores"],
            "squad": [{"name": pl["name"], "pos": pl["pos"]} for pl in st["squad"]], "transfers": st["transfers"][-5:]}


def _round_points(pid: int, rnd: int):
    """(points, minutes) one player scored in one finished round, or None."""
    try:
        hist = _get(f"{BASE}/element-summary/{pid}/").get("history") or []
    except requests.HTTPError as ex:
        if ex.response is not None and ex.response.status_code == 404:
            return (0, 0)               # element removed from the game entirely
        return None
    except Exception:  # noqa: BLE001
        return None
    rows = [h for h in hist if h.get("round") == rnd]
    if not rows:
        return (0, 0)
    return (sum(h.get("total_points", 0) for h in rows),
            sum(h.get("minutes", 0) for h in rows))


_MIN_XI = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}


def _score_round(squad: list, xi_ids: list, captain: int, vice: int, rnd: int):
    """Points the squad actually banked in one finished round, with the real
    autosub rules: bench players come on (keeper slot first, then squad order)
    for starters who got 0 minutes, keepers only swap with keepers, and a swap
    never breaks the 1 GK / 3 DEF / 2 MID / 1 FWD minimums. The armband passes
    to the vice when the captain didn't play."""
    pos_by_id = {p["id"]: p["pos"] for p in squad}
    stats = {}
    for p in squad:
        rp = _round_points(p["id"], rnd)
        if rp is None:
            return None
        stats[p["id"]] = rp
    xi = [pid for pid in xi_ids if pid in stats]
    bench = [p["id"] for p in squad if p["id"] not in set(xi_ids)]
    bench.sort(key=lambda pid: 0 if pos_by_id.get(pid) == "GK" else 1)

    def counts(ids):
        c = {"GK": 0, "DEF": 0, "MID": 0, "FWD": 0}
        for pid in ids:
            c[pos_by_id.get(pid, "MID")] += 1
        return c

    used = set()
    for pid in list(xi):
        if stats[pid][1] > 0:
            continue
        for b in bench:
            if b in used or stats[b][1] <= 0:
                continue
            p_out, p_in = pos_by_id.get(pid), pos_by_id.get(b)
            if (p_out == "GK") != (p_in == "GK"):
                continue
            if p_in != p_out:
                c = counts([q for q in xi if q != pid] + [b])
                if any(c[k] < _MIN_XI[k] for k in _MIN_XI):
                    continue
            xi[xi.index(pid)] = b
            used.add(b)
            break
    total = sum(stats[pid][0] for pid in xi)
    if captain in xi and stats.get(captain, (0, 0))[1] > 0:
        total += stats[captain][0]
    elif vice in xi and stats.get(vice, (0, 0))[1] > 0:
        total += stats[vice][0]                   # armband passes to the vice
    return total


def _best_xi(squad: list, xp: dict):
    """Best legal XI (+captain/vice) from the 15 by expected points."""
    by = {"GK": [], "DEF": [], "MID": [], "FWD": []}
    for p in squad:
        by[p["pos"]].append(p)
    for b in by:
        by[b].sort(key=lambda p: -xp.get(p["id"], 0))
    best = None
    for d, m, f in FORMATIONS_XI:
        if len(by["DEF"]) < d or len(by["MID"]) < m or len(by["FWD"]) < f or not by["GK"]:
            continue
        xi = by["GK"][:1] + by["DEF"][:d] + by["MID"][:m] + by["FWD"][:f]
        tot = sum(xp.get(p["id"], 0) for p in xi)
        if best is None or tot > best[0]:
            best = (tot, xi)
    xi = best[1] if best else squad[:11]
    ranked = sorted(xi, key=lambda p: -xp.get(p["id"], 0))
    return xi, ranked[0]["id"], ranked[1]["id"] if len(ranked) > 1 else ranked[0]["id"]


def _seed_squad(els: dict, xp: dict) -> list[dict] | None:
    """A legal 15 for a fresh season, chosen greedily by this gameweek's expected
    points: take the best remaining available player whose price still leaves
    enough to fill the empty slots at the cheapest price per position (2 GK,
    5 DEF, 5 MID, 3 FWD, at most three per club, 100.0 budget). None if the
    constraints cannot be met."""
    cands = [{"id": e["id"], "name": e["web_name"], "pos": POS[e["element_type"]],
              "team": e["team"], "buy": e["now_cost"] / 10, "xpts": xp.get(e["id"], 0.0)}
             for e in els.values() if e["status"] not in ("i", "s", "u", "n")]
    floor = {pos: min((c["buy"] for c in cands if c["pos"] == pos), default=None) for pos in SQUAD_SLOTS}
    if any(v is None for v in floor.values()):
        return None
    need, clubs, spent, squad = dict(SQUAD_SLOTS), {}, 0.0, []
    for c in sorted(cands, key=lambda c: (-c["xpts"], c["buy"])):
        if need[c["pos"]] == 0 or clubs.get(c["team"], 0) >= 3:
            continue
        rest = sum((need[pos] - (pos == c["pos"])) * floor[pos] for pos in need)
        if spent + c["buy"] + rest > BUDGET + 1e-9:
            continue
        squad.append({k: c[k] for k in ("id", "name", "pos", "team", "buy")})
        spent += c["buy"]
        clubs[c["team"]] = clubs.get(c["team"], 0) + 1
        need[c["pos"]] -= 1
        if not any(need.values()):
            return squad
    return None


def _sell_price(buy: float, now: float) -> float:
    """Real FPL selling price: full price when it fell, purchase price plus half
    of any rise (rounded down to £0.1m) when it climbed."""
    if now <= buy:
        return round(now, 1)
    return round(buy + int((now - buy) * 10 + 0.5) // 2 / 10, 1)


def model_squad(store: Store) -> dict:
    with _MODEL_LOCK:
        return _model_squad_locked(store)


def _model_squad_locked(store: Store) -> dict:
    gw_data = next_gameweek(store)
    if gw_data.get("error"):
        return gw_data
    gw = gw_data["gameweek"]
    boot = _get(f"{BASE}/bootstrap-static/")
    els = {e["id"]: e for e in boot["elements"]}
    finished = {e["id"] for e in boot["events"] if e.get("finished")}
    xp = gw_data.get("xp_all") or {p["id"]: p["xpts"] for p in gw_data["players"]}
    by_pid = {p["id"]: p for p in gw_data["players"]}
    with_fixture = set(gw_data.get("teams_with_fixture") or [])
    season = str(boot["events"][0].get("deadline_time", ""))[:4] or "unknown"
    deadline_passed = False
    try:
        dl = datetime.strptime(gw_data["deadline"], "%Y-%m-%dT%H:%M:%SZ")
        deadline_passed = datetime.now(timezone.utc).replace(tzinfo=None) >= dl
    except Exception:  # noqa: BLE001
        pass

    st = state_get("model_squad")
    if st is UNAVAILABLE:
        return {"error": "state_unavailable", "last_saved": _last_saved(),
                "detail": "The model team's record store cannot be reached. The squad lives there, so nothing is "
                          "rebuilt or advanced until it is back; the last saved record is shown as it was."}
    if st and st.get("season") and st["season"] != season:
        # new season: element ids reshuffle, so last season's state would render
        # garbage. Archive it and build a fresh squad from this week's xPts.
        state_put(f"model_squad_{st['season']}", st)
        st = None
    if not st:
        squad = _seed_squad(els, xp)
        if not squad:
            return {"error": "seed_failed", "detail": "could not build a legal 15 within the budget"}
        xi, cap, vice = _best_xi(squad, xp)
        xi_ids = [p["id"] for p in xi]
        st = {"created_gw": gw, "gw": gw, "evaluated_gw": gw, "banked": 0,
              "bank": round(BUDGET - sum(p["buy"] for p in squad), 1),
              "season": season,
              "squad": squad, "xi": xi_ids, "captain": cap, "vice": vice,
              "xi_history": {str(gw): {"xi": xi_ids, "captain": cap, "vice": vice,
                                       "squad": [{"id": p["id"], "pos": p["pos"]} for p in squad]}},
              "transfers": [], "scores": []}
        state_put("model_squad", st, insert_only=True)   # a seed never overwrites a real squad
        again = state_get("model_squad")
        if isinstance(again, dict) and again.get("created_gw") != st["created_gw"]:
            st = again

    st.setdefault("xi_history", {})
    dirty = False
    if not st.get("season"):
        st["season"] = season
        dirty = True
    # the team exists from created_gw: rounds before it were never played by it
    kept = [sc for sc in st["scores"] if sc["gw"] >= st["created_gw"]]
    if len(kept) != len(st["scores"]):
        st["scores"] = kept
        dirty = True

    # ---- score every finished round not yet on the board, each with the XI and
    # squad that were actually held that week (snapshotted at evaluation time)
    for g in sorted(finished):
        if g < st["created_gw"] or any(sc["gw"] == g for sc in st["scores"]):
            continue
        snap = st["xi_history"].get(str(g))
        if snap is None:
            # no request arrived that week, so no transfer was made: the squad
            # held was the latest earlier snapshot (never the live squad)
            earlier = [int(k) for k in st["xi_history"] if int(k) < g]
            if not earlier:
                continue
            snap = st["xi_history"][str(max(earlier))]
        try:
            pts = _score_round(snap["squad"], snap["xi"], snap["captain"],
                               snap["vice"], g)
        except Exception:  # noqa: BLE001
            pts = None                  # transient upstream trouble: retry next call
        if pts is not None:
            st["scores"].append({"gw": g, "points": pts})
            dirty = True

    # ---- a new gameweek arrived: bank the earned transfer(s)
    if st["gw"] < gw:
        st["banked"] = min(5, st["banked"] + (gw - st["gw"]))
        st["gw"] = gw
        dirty = True

    # ---- evaluate this gameweek's transfer window once (skipped if the deadline
    # already passed), spending banked free transfers only on swaps that pay
    if st.get("evaluated_gw", st["gw"] - 1) < gw and not deadline_passed:
        st["evaluated_gw"] = gw
        while st["banked"] > 0:
            ids = {p["id"] for p in st["squad"]}
            best = None
            for out_p in st["squad"]:
                # current club from the live table (players can move mid-season)
                out_club = els.get(out_p["id"], {}).get("team", out_p["team"])
                out_status = els.get(out_p["id"], {}).get("status", "a")
                # a club with no fixture this week is a blank, not a bad player:
                # he keeps his value beyond this gameweek, so never sell for that
                if (with_fixture and out_club not in with_fixture
                        and out_status == "a"):
                    continue
                sell = _sell_price(out_p["buy"],
                                   els.get(out_p["id"], {}).get("now_cost",
                                                                out_p["buy"] * 10) / 10)
                for cand in gw_data["players"]:
                    if cand["pos"] != out_p["pos"] or cand["id"] in ids:
                        continue
                    if cand["price"] > sell + st["bank"] + 1e-9:
                        continue
                    others = [q for q in st["squad"] if q["id"] != out_p["id"]]
                    club = els.get(cand["id"], {}).get("team")
                    if sum(1 for q in others
                           if els.get(q["id"], {}).get("team", q["team"]) == club) >= 3:
                        continue
                    gain = cand["xpts"] - xp.get(out_p["id"], 0.0)
                    if best is None or gain > best["gain"]:
                        best = {"out": out_p, "cand": cand, "gain": round(gain, 2),
                                "sell": sell}
            if not best or best["gain"] < GAIN_BAR:
                break
            o, c = best["out"], best["cand"]
            st["bank"] = round(st["bank"] + best["sell"] - c["price"], 1)
            st["squad"] = [{"id": c["id"], "name": c["name"], "pos": c["pos"],
                            "team": els[c["id"]]["team"], "buy": c["price"]}
                           if p["id"] == o["id"] else p for p in st["squad"]]
            st["banked"] -= 1
            st["transfers"].append({"gw": gw, "out": o["name"], "in": c["name"],
                                    "gain": best["gain"]})
        dirty = True

    # ---- keep the XI and armband responsive to late team news: transfers are
    # frozen once evaluated, but who starts is re-derived on every request
    # until the deadline locks this gameweek
    if not deadline_passed:
        xi, cap, vice = _best_xi(st["squad"], xp)
        xi_ids = [p["id"] for p in xi]
        if (xi_ids != st["xi"] or cap != st["captain"] or vice != st["vice"]
                or str(gw) not in st["xi_history"]):
            st["xi"], st["captain"], st["vice"] = xi_ids, cap, vice
            st["xi_history"][str(gw)] = {"xi": xi_ids, "captain": cap, "vice": vice,
                                         "squad": [{"id": p["id"], "pos": p["pos"]}
                                                   for p in st["squad"]]}
            dirty = True
    if dirty:
        state_put("model_squad", st)

    # ---- build the live view
    def enrich(p):
        e = els.get(p["id"], {})
        live = by_pid.get(p["id"])
        return {**p,
                "price": e.get("now_cost", 0) / 10,
                "photo": f"https://resources.premierleague.com/premierleague/photos/players/250x250/p{e.get('code')}.png" if e.get("code") else None,
                "xpts": round(xp.get(p["id"], 0.0), 2),
                "status": e.get("status", "a"),
                "opp": live.get("opp") if live else None,
                "home": live.get("home") if live else None,
                "event_points": e.get("event_points", 0)}
    squad_v = [enrich(p) for p in st["squad"]]
    xi_set = set(st["xi"])
    xi_v = [p for p in squad_v if p["id"] in xi_set]
    bench_v = [p for p in squad_v if p["id"] not in xi_set]
    projected = round(sum(p["xpts"] for p in xi_v)
                      + next((p["xpts"] for p in xi_v if p["id"] == st["captain"]), 0), 1)
    # event_points belong to the CURRENT gameweek, so the live score must use the
    # XI held for that gameweek's snapshot — not the upcoming week's squad
    cur = next((e["id"] for e in boot["events"] if e.get("is_current")), None)
    live_snap = st["xi_history"].get(str(cur)) if cur is not None else None
    if live_snap:
        live_gw = (sum(els.get(pid, {}).get("event_points", 0)
                       for pid in live_snap["xi"])
                   + els.get(live_snap["captain"], {}).get("event_points", 0))
    else:
        live_gw = sum(p["event_points"] for p in xi_v) + next(
            (p["event_points"] for p in xi_v if p["id"] == st["captain"]), 0)
    this_week = [t for t in st["transfers"] if t["gw"] == gw]
    return {
        "gameweek": gw, "squad": squad_v, "xi": st["xi"],
        "captain": st["captain"], "vice": st["vice"],
        "bank": st["bank"], "banked_transfers": st["banked"],
        "projected_points": projected,
        "live_gw_points": live_gw,
        "season_points": sum(s["points"] for s in st["scores"]),
        "scores": st["scores"][-10:],
        "this_week": this_week,
        "held": not this_week,
        "durable": _sb_conf() is not None,
        "created_gw": st["created_gw"],
        "note": (f"This team has existed since gameweek {st['created_gw']} and obeys the real "
                 "rules: it changes only through free "
                 "transfers (one earned per gameweek, up to five banked, never a "
                 "points hit), inside the budget with real selling prices (half "
                 "of any price rise), max three per club. Chips like the wildcard, "
                 "free hit, bench boost and triple captain are not used. Scoring starts "
                 "from the week it was built."),
    }
