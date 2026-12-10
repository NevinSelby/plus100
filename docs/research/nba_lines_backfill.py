"""Backfill NBA closing lines from ESPN's core API into data/nba/lines.csv.

Research prototype (docs/research/nba-market-study.md). Standard library +
requests only. Resumable: every fetched event is appended to a raw JSONL cache
first, and a rerun only asks for the events it does not hold yet.

  python docs/research/nba_lines_backfill.py fetch [raw.jsonl]   # polite, about 3 requests a second
  python docs/research/nba_lines_backfill.py tips  [raw.jsonl]   # tip-off times, 360 team-schedule calls
  python docs/research/nba_lines_backfill.py build [raw.jsonl]   # raw caches -> data/nba/lines.csv

Endpoints (no key):
  https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{id}/competitions/{id}/odds?limit=100
    one call returns every provider ESPN kept for the game
  https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{team}/schedule?season={year}&seasontype={2|3}
    event id -> tip-off time (UTC), used for true rest days

The raw caches (about 25 MB) are scratch files and are not meant to be committed.
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
GAMES = ROOT / "data" / "nba" / "games.csv"
LINES = ROOT / "data" / "nba" / "lines.csv"
RAW = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "nba" / "lines_raw.jsonl"
TIPS = RAW.with_name("tips.json")
SCHED = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{tid}/schedule"
URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{id}/competitions/{id}/odds"
UA = {"User-Agent": "Mozilla/5.0 (research backfill)"}
WORKERS, PAUSE = 4, 0.6          # 4 workers each pausing 0.6 s after a call: about 4 requests a second

# which single book supplies the row (first one present with a spread and a total).
# 1004 is ESPN's own cross-book consensus (2021-22 and 2022-23 only); 40 and 100 are
# DraftKings (old and new feed); 58 is ESPN BET. In-game feeds are never used.
PRIORITY = ["1004", "40", "100", "58", "47", "45", "52", "43", "57", "48", "50", "25", "55", "53", "41", "36"]
NOT_A_BOOK = {"1001", "1002", "1005"}     # accuscore, teamrankings, betegy: prediction sites, not prices


def _num(x):
    try:
        return float(str(x).replace("+", ""))
    except (TypeError, ValueError):
        return None


def _slim(item: dict) -> dict:
    prov = item.get("provider") or {}
    h, a = item.get("homeTeamOdds") or {}, item.get("awayTeamOdds") or {}

    def stage(name):
        hs, as_, top = h.get(name) or {}, a.get(name) or {}, item.get(name) or {}
        if not (hs or as_ or top):
            return None
        return {"hsp": _num((hs.get("pointSpread") or {}).get("american")),
                "asp": _num((as_.get("pointSpread") or {}).get("american")),
                "hml": _num((hs.get("moneyLine") or {}).get("american")),
                "aml": _num((as_.get("moneyLine") or {}).get("american")),
                "tot": _num((top.get("total") or {}).get("american"))}

    return {"id": str(prov.get("id")), "name": prov.get("name"), "details": item.get("details"),
            "spread": item.get("spread"), "ou": item.get("overUnder"),
            "over": item.get("overOdds"), "under": item.get("underOdds"),
            "hml": h.get("moneyLine"), "aml": a.get("moneyLine"),
            "hfav": h.get("favorite"), "afav": a.get("favorite"),
            "hso": h.get("spreadOdds"), "aso": a.get("spreadOdds"),
            "open": stage("open"), "close": stage("close")}


def fetch() -> None:
    ids = [r["espn_id"] for r in csv.DictReader(GAMES.open())]
    have = set()
    if RAW.exists():
        for line in RAW.open():
            try:
                have.add(json.loads(line)["espn_id"])
            except ValueError:
                continue
    todo = [i for i in ids if i not in have]
    print(f"{len(ids)} games, {len(have)} cached, {len(todo)} to fetch", flush=True)
    lock = threading.Lock()
    done = [0]
    fh = RAW.open("a")

    def one(eid: str):
        rec = None
        for attempt in range(3):
            try:
                r = requests.get(URL.format(id=eid), params={"limit": 100}, headers=UA, timeout=20)
                if r.status_code == 200:
                    rec = {"espn_id": eid, "status": 200,
                           "providers": [_slim(it) for it in r.json().get("items") or []]}
                    break
                if r.status_code == 404:
                    rec = {"espn_id": eid, "status": 404, "providers": []}
                    break
            except (requests.RequestException, ValueError):
                pass
            time.sleep(2 + 3 * attempt)
        time.sleep(PAUSE)
        with lock:
            if rec is not None:              # a failed fetch is not cached: the next run retries it
                fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
                fh.flush()
            done[0] += 1
            if done[0] % 500 == 0:
                print(f"  {done[0]}/{len(todo)}", flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(one, todo))
    fh.close()
    print("fetch finished", flush=True)


def tips() -> None:
    """event id -> [tip-off UTC, city, neutral] from every team's schedule, one
    call per team, season and season type. Resumable."""
    seasons = sorted({int(r["season"]) for r in csv.DictReader(GAMES.open())})
    state = json.loads(TIPS.read_text()) if TIPS.exists() else {"done": [], "tips": {}}
    for season in seasons:
        for stype in (2, 3):
            for tid in range(1, 31):
                key = f"{season}-{stype}-{tid}"
                if key in state["done"]:
                    continue
                for attempt in range(3):
                    try:
                        r = requests.get(SCHED.format(tid=tid), params={"season": season, "seasontype": stype},
                                         headers=UA, timeout=25)
                        if r.status_code == 200:
                            for e in r.json().get("events") or []:
                                c = (e.get("competitions") or [{}])[0]
                                city = ((c.get("venue") or {}).get("address") or {}).get("city")
                                state["tips"][e["id"]] = [e.get("date"), city, bool(c.get("neutralSite"))]
                            state["done"].append(key)
                            break
                    except (requests.RequestException, ValueError):
                        pass
                    time.sleep(2)
                time.sleep(0.35)
            TIPS.write_text(json.dumps(state))
            print(season, stype, len(state["tips"]), flush=True)


def home_spread(p: dict, home_abbr: str, away_abbr: str) -> float | None:
    """The home side's closing handicap (negative = home favoured). ESPN's top
    level `spread` is home-based for almost every provider, but a few old feeds
    store it favourite-based, so the sign is taken from the `details` text
    ("MIL -1.5") and, failing that, the favourite flags."""
    sp = _num(p.get("spread"))
    if sp is None:
        return None
    mag = abs(sp)
    if mag == 0:
        return 0.0
    m = re.match(r"^\s*([A-Za-z0-9]+)\s+([+-]?\d+(?:\.\d+)?)\s*$", p.get("details") or "")
    if m:
        team, val = m.group(1).upper(), abs(float(m.group(2)))
        if abs(val - mag) < 1e-6:
            if team == home_abbr.upper():
                return -mag
            if team == away_abbr.upper():
                return mag
    if p.get("hfav") is True and p.get("afav") is not True:
        return -mag
    if p.get("afav") is True and p.get("hfav") is not True:
        return mag
    return None


def build() -> None:
    games = {r["espn_id"]: r for r in csv.DictReader(GAMES.open())}
    raw = {}
    for line in RAW.open():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        raw[rec["espn_id"]] = rec
    tip = json.loads(TIPS.read_text())["tips"] if TIPS.exists() else {}
    cols = ["espn_id", "tip_utc", "provider", "spread_home", "total", "ml_home", "ml_away",
            "spread_home_odds", "spread_away_odds", "over_odds", "under_odds",
            "spread_home_open", "total_open", "n_books", "spread_home_median", "total_median"]
    out, missing = [], 0
    for eid, g in games.items():
        rec = raw.get(eid)
        if not rec:
            continue
        books = {}
        for p in rec["providers"]:
            if p["id"] in NOT_A_BOOK or "live" in (p.get("name") or "").lower():
                continue
            hs = home_spread(p, g["home_abbr"], g["away_abbr"])
            ou = _num(p.get("ou"))
            if hs is None or ou is None or ou < 150:
                continue
            books[p["id"]] = (p, hs, ou)
        if not books:
            missing += 1
            continue
        med_sp = statistics.median(v[1] for v in books.values())
        med_ou = statistics.median(v[2] for v in books.values())
        pid = next((i for i in PRIORITY if i in books), sorted(books)[0])
        p, hs, ou = books[pid]
        op = p.get("open") or {}
        fmt = lambda v: "" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))
        out.append({"espn_id": eid, "tip_utc": (tip.get(eid) or [""])[0] or "", "provider": f"{p['name']} ({pid})", "spread_home": fmt(hs), "total": fmt(ou),
                    "ml_home": fmt(_num(p.get("hml"))), "ml_away": fmt(_num(p.get("aml"))),
                    "spread_home_odds": fmt(_num(p.get("hso"))), "spread_away_odds": fmt(_num(p.get("aso"))),
                    "over_odds": fmt(_num(p.get("over"))), "under_odds": fmt(_num(p.get("under"))),
                    "spread_home_open": fmt(op.get("hsp")), "total_open": fmt(op.get("tot")),
                    "n_books": len(books), "spread_home_median": fmt(float(med_sp)), "total_median": fmt(float(med_ou))})
    with LINES.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} rows written to {LINES}; {missing} fetched games had no usable pre-game line; "
          f"{len(games) - len(raw)} games not fetched yet")


if __name__ == "__main__":
    {"fetch": fetch, "tips": tips, "build": build}[sys.argv[1] if len(sys.argv) > 1 else "fetch"]()
