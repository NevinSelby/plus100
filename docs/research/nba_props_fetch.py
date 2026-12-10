"""Fetch the player sample and slim game logs from ESPN for the props study.

Research prototype (docs/research/nba-market-study.md). Resumable: a log that is
already on disk is not asked for again.

  python docs/research/nba_props_fetch.py <logs_dir>

Writes leaders_<season>.json (per franchise: ESPN's minutes and points leaders,
regular season) and log_<athlete>_<season>.json (one row per game) for the
twelve minutes leaders of every franchise in 2025-26 and 2024-25, each with the
season before it. About 1,100 calls at roughly four a second. No key.

  https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/seasons/{season}/types/2/teams/{team}/leaders
  https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{athlete}/gamelog?season={season}
"""
import json, time, sys, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
UA = {"User-Agent": "Mozilla/5.0 (research)"}
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent.parent / "data" / "nba" / "props_logs"
OUT.mkdir(parents=True, exist_ok=True)
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba"
WEB = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba"
TEAM_IDS = [str(i) for i in range(1, 31)]

def get(url, params=None):
    for a in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=25)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return {}
        except (requests.RequestException, ValueError):
            pass
        time.sleep(2 + 2 * a)
    return None

def leaders(season):
    f = OUT / f"leaders_{season}.json"
    if f.exists():
        return json.loads(f.read_text())
    out = {}
    for tid in TEAM_IDS:
        d = get(f"{CORE}/seasons/{season}/types/2/teams/{tid}/leaders")
        if d is None:
            raise SystemExit(f"leaders failed {season} {tid}")
        cats = {}
        for c in d.get("categories") or []:
            if c.get("name") in ("minutesPerGame", "pointsPerGame"):
                cats[c["name"]] = [((l.get("athlete") or {}).get("$ref", "").rsplit("/", 1)[-1].split("?")[0],
                                    float(l.get("value") or 0)) for l in c.get("leaders") or []]
        out[tid] = cats
        time.sleep(0.3)
    f.write_text(json.dumps(out))
    return out

def slim_log(d):
    names = d.get("names") or []
    idx = {n: i for i, n in enumerate(names)}
    evs = d.get("events") or {}
    out = []
    for st in d.get("seasonTypes") or []:
        nm = (st.get("displayName") or "").lower()
        kind = "pre" if "preseason" in nm else "post" if ("postseason" in nm or "playoff" in nm) else "reg" if "regular" in nm else nm
        for cat in st.get("categories") or []:
            if cat.get("type") != "event":
                continue
            for e in cat.get("events") or []:
                s = e.get("stats") or []
                ev = evs.get(e.get("eventId")) or {}
                def g(k):
                    try: return s[idx[k]]
                    except (KeyError, IndexError): return None
                def pair(k):
                    v = g(k)
                    try:
                        a, b = v.split("-"); return float(a), float(b)
                    except Exception: return None, None
                fgm, fga = pair("fieldGoalsMade-fieldGoalsAttempted")
                tpm, tpa = pair("threePointFieldGoalsMade-threePointFieldGoalsAttempted")
                ftm, fta = pair("freeThrowsMade-freeThrowsAttempted")
                def f(k):
                    try: return float(g(k))
                    except (TypeError, ValueError): return None
                home = ev.get("atVs") == "vs"
                out.append({"eid": e.get("eventId"), "date": (ev.get("gameDate") or "")[:10], "dt": ev.get("gameDate"),
                            "kind": kind, "cat": cat.get("displayName"), "home": home,
                            "team": ev.get("homeTeamId") if home else ev.get("awayTeamId"),
                            "opp": (ev.get("opponent") or {}).get("id"),
                            "min": f("minutes"), "pts": f("points"), "reb": f("totalRebounds"), "ast": f("assists"),
                            "tpm": tpm, "tpa": tpa, "fgm": fgm, "fga": fga, "ftm": ftm, "fta": fta,
                            "stl": f("steals"), "blk": f("blocks"), "to": f("turnovers"), "pf": f("fouls")})
    out.sort(key=lambda r: r["dt"] or "")
    return out

def main():
    jobs = set()
    for season in (2026, 2025):
        L = leaders(season)
        for tid, cats in L.items():
            for aid, v in sorted(cats.get("minutesPerGame", []), key=lambda x: -x[1])[:12]:
                if aid:
                    jobs.add((aid, season)); jobs.add((aid, season - 1))
    todo = [(a, s) for a, s in sorted(jobs) if not (OUT / f"log_{a}_{s}.json").exists()]
    print(len(jobs), "logs wanted,", len(todo), "to fetch", flush=True)
    done = [0]; lock = threading.Lock()
    def one(job):
        a, s = job
        d = get(f"{WEB}/athletes/{a}/gamelog", {"season": s})
        if d is not None:
            (OUT / f"log_{a}_{s}.json").write_text(json.dumps(slim_log(d), separators=(",", ":")))
        time.sleep(0.45)
        with lock:
            done[0] += 1
            if done[0] % 100 == 0: print(done[0], flush=True)
    with ThreadPoolExecutor(max_workers=2) as ex:
        list(ex.map(one, todo))
    print("done", flush=True)
main()
