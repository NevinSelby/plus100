#!/usr/bin/env python3
"""College football (FBS) backfill from ESPN's free public API.

Writes these small files (default folder: <repo>/data/cfb):

  games.csv   every game with at least one FBS side, 2019 to today
              (regular season, conference championships, bowls, playoff)
  teams.json  team ids, names, abbreviations, logos, colours, conference by season
  lines.csv   closing (and where served, opening) spread, total and moneylines,
              one row per game that has a pre-game line (only with --lines)
  fpi_final.csv  ESPN's Football Power Index as it stood after each finished season,
              plus the current one (only with --fpi). End-of-season values only, so
              this file cannot give a point-in-time rating (fpi_weekly.csv can).
  fpi_weekly.csv  ESPN's FPI week by week, 2019 to today (only with --fpi-weekly): the
              preseason run, the run after each regular-season week and the final one,
              each with the time ESPN computed it. This one CAN give a point-in-time rating.
  espn_predictor.csv  ESPN's own game projection (home win % and home margin) for
              finished FBS v FBS games of the seasons named with --predictor,
              kept as an outside benchmark for the model

Endpoints used (all free, no key):

  site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard
      ?groups=80&limit=300&dates=YYYY&seasontype=T&week=N      schedule + results
  sports.core.api.espn.com/v2/sports/football/leagues/college-football
      /seasons/YYYY/types/2/groups/80/children                 FBS conferences that season
      /seasons/YYYY/types/2/groups/{id}/teams                  members that season
      /events/{id}/competitions/{id}/odds                      archived lines per game
      /seasons/YYYY/powerindex                                 FPI (final value for past seasons)
      /seasons/YYYY/types/T/weeks/N/powerindex                 FPI as it stood (T=1,N=1 preseason; T=2 week N)
      /events/{id}/competitions/{id}/predictor                 ESPN's projection for one game

Polite and resumable: one global rate limit (default 4 requests a second),
retries with backoff, and a cache folder. A finished week (every game final,
week closed more than three days ago) is never fetched twice; a game whose
lines are already cached is never fetched twice.

Usage:
  python cfb_backfill.py                      games + teams, seasons 2019..current
  python cfb_backfill.py --lines              also archive lines for every final game
  python cfb_backfill.py --seasons 2026       only refresh one season (others kept)
  python cfb_backfill.py --fpi                also write fpi_final.csv (one request a season)
  python cfb_backfill.py --fpi-weekly         also write fpi_weekly.csv (19 requests a season)
  python cfb_backfill.py --predictor 2025-2026   also write espn_predictor.csv (one request a game)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

SITE = "https://site.api.espn.com/apis/site/v2/sports/football/college-football"
CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/college-football"
FBS_GROUP = 80
FIRST_SEASON = 2019

GAME_COLS = ["date", "season", "week", "stype", "espn_id", "status",
             "home_id", "home", "away_id", "away", "hs", "as_", "neutral", "conf_game",
             "home_fbs", "away_fbs", "home_conf", "away_conf", "home_rank", "away_rank",
             "ot", "note"]
LINE_COLS = ["espn_id", "spread", "total", "home_ml", "away_ml", "books", "spread_lo", "spread_hi",
             "open_spread", "open_total"]

# Providers in ESPN's odds feed that are not a pre-game sportsbook price:
#   59 = "ESPN Bet - Live Odds" (in-play), 1001/1002/1003 = prediction sites that echo a line.
SKIP_PROVIDERS = {"59", "1001", "1002", "1003"}


# ---------------------------------------------------------------- http

class Http:
    def __init__(self, rps: float):
        self.gap = 1.0 / max(rps, 0.1)
        self.lock = threading.Lock()
        self.next_at = 0.0
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "Mozilla/5.0 (research backfill; polite, cached)"
        self.calls = 0

    def get(self, url: str, tries: int = 5):
        for attempt in range(tries):
            with self.lock:
                wait = self.next_at - time.monotonic()
                self.next_at = max(time.monotonic(), self.next_at) + self.gap
                self.calls += 1
            if wait > 0:
                time.sleep(wait)
            try:
                r = self.s.get(url, timeout=30)
                if r.status_code == 200:
                    return r.json()
                if r.status_code == 404:
                    return None
            except (requests.RequestException, ValueError):
                pass
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"ESPN did not answer after {tries} tries: {url}")


# ---------------------------------------------------------------- schedule

def season_of(today: dt.date) -> int:
    """College seasons are named for the year they kick off; January bowls belong to the year before."""
    return today.year if today.month >= 8 else today.year - 1


def calendar(http: Http, season: int):
    """[(season_type, week, end_datetime)] for the regular season (2) and postseason (3)."""
    d = http.get(f"{SITE}/scoreboard?groups={FBS_GROUP}&limit=300&dates={season}&seasontype=2&week=1")
    out = []
    for block in d["leagues"][0].get("calendar", []):
        stype = int(block.get("value", 0))
        if stype not in (2, 3):          # 4 = all-star games, 5/6 = the 2021 spring FCS season
            continue
        for e in block.get("entries", []):
            end = dt.datetime.strptime(e["endDate"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=dt.timezone.utc)
            out.append((stype, int(e["value"]), end))
    return out


def fbs_members(http: Http, season: int):
    """({team_id: conference_id}, {conference_id: {name, short}}) for one season, from the core API."""
    kids = http.get(f"{CORE}/seasons/{season}/types/2/groups/{FBS_GROUP}/children?limit=100")
    team_conf, confs = {}, {}
    for item in kids["items"]:
        gid = re.search(r"/groups/(\d+)", item["$ref"]).group(1)
        g = http.get(f"{CORE}/seasons/{season}/types/2/groups/{gid}")
        confs[gid] = {"name": g.get("name"), "short": g.get("shortName") or g.get("abbreviation")}
        t = http.get(f"{CORE}/seasons/{season}/types/2/groups/{gid}/teams?limit=100")
        for ref in t["items"]:
            team_conf[re.search(r"/teams/(\d+)", ref["$ref"]).group(1)] = gid
    return team_conf, confs


def parse_event(ev: dict, fbs: dict):
    comp = ev["competitions"][0]
    sides = {c["homeAway"]: c for c in comp["competitors"]}
    if "home" not in sides or "away" not in sides:
        return None, {}
    h, a = sides["home"], sides["away"]
    hid, aid = str(h["team"]["id"]), str(a["team"]["id"])
    if int(hid) <= 0 or int(aid) <= 0:                 # placeholder ("TBD") playoff slots
        return None, {}
    st = comp["status"]["type"]
    name = st.get("name", "")
    if st.get("completed") and name in ("STATUS_FINAL", "STATUS_FORFEIT"):
        status = "F"
    elif name in ("STATUS_SCHEDULED", "STATUS_IN_PROGRESS", "STATUS_HALFTIME",
                  "STATUS_END_PERIOD", "STATUS_DELAYED"):
        status = "S"
    else:                                              # postponed, cancelled: never played
        status = "X"
    final = status == "F"

    def rank(c):
        r = (c.get("curatedRank") or {}).get("current")
        return r if isinstance(r, int) and 1 <= r <= 25 else ""

    notes = comp.get("notes") or []
    row = {
        "date": comp["date"], "season": ev["season"]["year"], "week": ev.get("week", {}).get("number", ""),
        "stype": ev["season"]["type"], "espn_id": ev["id"], "status": status,
        "home_id": hid, "home": h["team"].get("location") or h["team"].get("displayName"),
        "away_id": aid, "away": a["team"].get("location") or a["team"].get("displayName"),
        "hs": int(float(h.get("score") or 0)) if final else "",
        "as_": int(float(a.get("score") or 0)) if final else "",
        "neutral": int(bool(comp.get("neutralSite"))),
        "conf_game": int(bool(comp.get("conferenceCompetition"))),
        "home_fbs": int(hid in fbs), "away_fbs": int(aid in fbs),
        "home_conf": fbs.get(hid, h["team"].get("conferenceId", "")),
        "away_conf": fbs.get(aid, a["team"].get("conferenceId", "")),
        "home_rank": rank(h), "away_rank": rank(a),
        "ot": max(0, int(comp["status"].get("period") or 0) - 4) if final else "",
        "note": (notes[0].get("headline") or "").strip() if notes else "",
    }
    teams = {}
    for c in (h, a):
        t = c["team"]
        teams[str(t["id"])] = {
            "id": str(t["id"]), "abbr": t.get("abbreviation"), "name": t.get("location"),
            "nick": t.get("name"), "full": t.get("displayName"), "short": t.get("shortDisplayName"),
            "color": t.get("color"), "alt_color": t.get("alternateColor"),
            "logo": t.get("logo"), "logo_dark": t.get("logoDark"),
        }
    return row, teams


def fetch_week(http: Http, cache: Path, season: int, stype: int, week: int, end: dt.datetime, fbs: dict):
    f = cache / "weeks" / f"{season}_{stype}_{week}.json"
    if f.exists():
        got = json.loads(f.read_text())
        if got.get("closed"):
            return got
    d = http.get(f"{SITE}/scoreboard?groups={FBS_GROUP}&limit=300&dates={season}&seasontype={stype}&week={week}")
    rows, teams = [], {}
    for ev in (d or {}).get("events", []):
        row, t = parse_event(ev, fbs)
        if row:
            rows.append(row)
            teams.update(t)
    now = dt.datetime.now(dt.timezone.utc)
    closed = bool(rows) and all(r["status"] != "S" for r in rows) and now > end + dt.timedelta(days=3)
    got = {"rows": rows, "teams": teams, "closed": closed}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(got))
    return got


# ---------------------------------------------------------------- lines

def _num(x):
    try:
        return float(str(x).replace("+", "").lstrip("ou"))
    except (TypeError, ValueError):
        return None


def parse_odds(d: dict):
    """One compact record per provider: [id, name, home spread, total, home ml, away ml, open spread, open total]."""
    out = []
    for it in (d or {}).get("items", []):
        p = it.get("provider", {})
        hto, ato = it.get("homeTeamOdds") or {}, it.get("awayTeamOdds") or {}
        open_spread = _num(((hto.get("open") or {}).get("pointSpread") or {}).get("american"))
        open_total = _num(((it.get("open") or {}).get("total") or {}).get("american"))
        out.append([str(p.get("id")), p.get("name"), it.get("spread"), it.get("overUnder"),
                    hto.get("moneyLine"), ato.get("moneyLine"), open_spread, open_total])
    return out


def consensus(values):
    """The number most books quote; ties go to the one nearest the median. None when nothing is quoted."""
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    med = statistics.median(vals)
    top = max(Counter(vals).values())
    return min((v for v, n in Counter(vals).items() if n == top), key=lambda v: (abs(v - med), v))


def line_row(eid: str, recs: list):
    """Collapse the providers of one game to a single closing line (home spread: negative = home favoured)."""
    books = [r for r in recs if r[0] not in SKIP_PROVIDERS and "live" not in (r[1] or "").lower()]
    # A full-game college total below 25 is a half or quarter line that leaked into the feed.
    spreads = [r[2] for r in books if r[2] is not None and abs(r[2]) <= 70]
    totals = [r[3] for r in books if r[3] is not None and 25 <= r[3] <= 100]
    spread, total = consensus(spreads), consensus(totals)
    if spread is None and total is None:
        return None
    hml = [r[4] for r in books if r[4] is not None]
    aml = [r[5] for r in books if r[5] is not None]
    return {
        "espn_id": eid, "spread": "" if spread is None else spread, "total": "" if total is None else total,
        "home_ml": int(statistics.median(hml)) if hml else "", "away_ml": int(statistics.median(aml)) if aml else "",
        "books": len(spreads), "spread_lo": min(spreads) if spreads else "", "spread_hi": max(spreads) if spreads else "",
        "open_spread": next((r[6] for r in books if r[6] is not None), ""),
        "open_total": next((r[7] for r in books if r[7] is not None and 25 <= r[7] <= 100), ""),
    }


def backfill_lines(http: Http, cache: Path, ids: list):
    """Fetch archived odds for every id not yet cached. The cache is one JSON line per game."""
    f = cache / "odds.jsonl"
    have = {}
    if f.exists():
        for ln in f.read_text().splitlines():
            if ln.strip():
                rec = json.loads(ln)
                have[rec["id"]] = rec["odds"]
    todo = [i for i in ids if i not in have]
    print(f"lines: {len(have)} cached, {len(todo)} to fetch", flush=True)
    lock = threading.Lock()
    done = [0]

    def one(eid):
        d = http.get(f"{CORE}/events/{eid}/competitions/{eid}/odds?limit=100")
        recs = parse_odds(d)
        with lock:
            have[eid] = recs
            with f.open("a") as fh:
                fh.write(json.dumps({"id": eid, "odds": recs}) + "\n")
            done[0] += 1
            if done[0] % 500 == 0:
                print(f"  lines fetched {done[0]}/{len(todo)}", flush=True)

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, todo))
    return have


# ---------------------------------------------------------------- fpi

def backfill_fpi(http: Http, out: Path, first: int, last: int):
    """One row per team and season: season, team_id, fpi, run (the date ESPN computed it, YYYYMMDD)."""
    rows = []
    for season in range(first, last + 1):
        d = http.get(f"{CORE}/seasons/{season}/powerindex?limit=300")
        for it in (d or {}).get("items", []):
            tid = re.search(r"/teams/(\d+)", it["team"]["$ref"]).group(1)
            fpi = next((p.get("value") for p in it.get("predictives", []) if p.get("name") == "fpi"), None)
            if fpi is not None:
                rows.append({"season": season, "team_id": tid, "fpi": round(float(fpi), 3),
                             "run": str(it.get("runDateTimeKey", ""))[:8]})
    with (out / "fpi_final.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["season", "team_id", "fpi", "run"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out / 'fpi_final.csv'} ({len(rows)} rows, seasons {first} to {last})", flush=True)


def backfill_fpi_weekly(http: Http, cache: Path, out: Path, seasons: list, current: int):
    """ESPN FPI as it stood through each season: one row per snapshot and team.

    ESPN keeps a snapshot under every (season type, week): type 1 week 1 is the preseason run,
    type 2 week w the last run of regular-season week w (normally the Sunday or Monday after
    its games), type 3 week 1 the final one. Every row also carries `run`, the time ESPN says
    it computed the snapshot (YYYYMMDDHHMM, US Eastern). Two traps, both measured:
      - the week-1 snapshot of 2019 and 2022 to 2025 was overwritten after the season
        (its run date is in December or January), so it must not be used for that season;
      - in 2026 the run stamp is stale (weeks 4 to 12 all carry the same stamp with different
        values), so for 2026 only the week label says when a snapshot belongs.
    fpi = off + def + special teams, in points a game against an average FBS team.
    """
    folder = cache / "fpi_weekly"
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for season in seasons:
        seen = set()
        for stype, week in [(1, 1)] + [(2, w) for w in range(1, 18)] + [(3, 1)]:
            f = folder / f"{season}_{stype}_{week}.json"
            if f.exists() and season != current:
                got = json.loads(f.read_text())
            else:
                d = http.get(f"{CORE}/seasons/{season}/types/{stype}/weeks/{week}/powerindex?limit=300")
                got = {"run": "", "teams": {}}
                for it in (d or {}).get("items", []):
                    tid = re.search(r"/teams/(\d+)", it["team"]["$ref"]).group(1)
                    p = {x.get("name"): x.get("value") for x in it.get("predictives", [])}
                    if p.get("fpi") is not None:
                        got["teams"][tid] = [p.get("fpi"), p.get("epaoffense"), p.get("epadefense")]
                        got["run"] = str(it.get("runDateTimeKey", ""))[:12]
                f.write_text(json.dumps(got))
            if not got["teams"]:                            # ESPN has no snapshot under this label
                continue
            seen.add((stype, week))
            for tid, (fpi, off, de) in got["teams"].items():
                rows.append({"season": season, "stype": stype, "week": week, "run": got["run"], "team_id": tid,
                             "fpi": round(float(fpi), 1),
                             "off": "" if off is None else round(float(off), 1),
                             "def": "" if de is None else round(float(de), 1)})
        print(f"{season}: {len(seen)} FPI snapshots", flush=True)
    keep = []
    if (out / "fpi_weekly.csv").exists():                   # seasons not asked for stay as they are
        with (out / "fpi_weekly.csv").open() as fh:
            keep = [r for r in csv.DictReader(fh) if int(r["season"]) not in seasons]
    rows = sorted(keep + rows, key=lambda r: (int(r["season"]), int(r["stype"]), int(r["week"]), int(r["team_id"])))
    with (out / "fpi_weekly.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["season", "stype", "week", "run", "team_id", "fpi", "off", "def"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out / 'fpi_weekly.csv'} ({len(rows)} rows)", flush=True)


def backfill_predictor(http: Http, cache: Path, out: Path, ids: list):
    """ESPN's projection per game, cached one JSON line per game: home win % and predicted home margin."""
    f = cache / "predictor.jsonl"
    have = {}
    if f.exists():
        for ln in f.read_text().splitlines():
            if ln.strip():
                rec = json.loads(ln)
                have[rec["id"]] = rec
    todo = [i for i in ids if i not in have]
    print(f"predictor: {len(have)} cached, {len(todo)} to fetch", flush=True)
    lock = threading.Lock()

    def one(eid):
        d = http.get(f"{CORE}/events/{eid}/competitions/{eid}/predictor") or {}
        st = {x["name"]: x.get("value") for x in (d.get("homeTeam") or {}).get("statistics", [])}
        rec = {"id": eid, "mod": d.get("lastModified"), "h_proj": st.get("gameProjection"), "h_ptdiff": st.get("teamPredPtDiff")}
        with lock:
            have[eid] = rec
            with f.open("a") as fh:
                fh.write(json.dumps(rec) + "\n")

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, todo))
    rows = [{"espn_id": i, "home_win_pct": have[i]["h_proj"], "home_margin": have[i].get("h_ptdiff"),
             "modified": have[i].get("mod")} for i in ids if have.get(i, {}).get("h_proj") is not None]
    with (out / "espn_predictor.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["espn_id", "home_win_pct", "home_margin", "modified"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out / 'espn_predictor.csv'} ({len(rows)} of {len(ids)} games have a projection)", flush=True)


# ---------------------------------------------------------------- main

def main():
    repo = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(repo / "data" / "cfb"))
    ap.add_argument("--cache", default=str(Path(tempfile.gettempdir()) / "plus100_cfb_cache"))
    ap.add_argument("--seasons", default="", help="for example 2019-2026 or 2026 (default: 2019 to the current season)")
    ap.add_argument("--lines", action="store_true", help="also archive closing lines (one request per game)")
    ap.add_argument("--fpi", action="store_true", help="also write fpi_final.csv (ESPN FPI after each season)")
    ap.add_argument("--fpi-weekly", action="store_true",
                    help="also write fpi_weekly.csv (ESPN FPI week by week, about 19 requests a season)")
    ap.add_argument("--predictor", default="", help="seasons (2025 or 2025-2026) whose ESPN game projections to archive")
    ap.add_argument("--rps", type=float, default=4.0, help="requests per second, all endpoints together")
    a = ap.parse_args()

    out, cache = Path(a.out), Path(a.cache)
    out.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    current = season_of(dt.datetime.now(dt.timezone.utc).date())
    if a.seasons:
        lo, _, hi = a.seasons.partition("-")
        seasons = list(range(int(lo), int(hi or lo) + 1))
    else:
        seasons = list(range(FIRST_SEASON, current + 1))
    http = Http(a.rps)

    # Existing rows of seasons we are not touching are kept as they are.
    games_f, teams_f, lines_f = out / "games.csv", out / "teams.json", out / "lines.csv"
    rows = {}
    if games_f.exists():
        with games_f.open() as fh:
            for r in csv.DictReader(fh):
                if int(r["season"]) not in seasons:
                    rows[r["espn_id"]] = r
    teams_doc = json.loads(teams_f.read_text()) if teams_f.exists() else {"conferences": {}, "teams": {}}
    teams, confs = teams_doc["teams"], teams_doc["conferences"]

    dropped = Counter()
    for season in seasons:
        mf = cache / f"members_{season}.json"
        if mf.exists() and season != current:
            fbs, cdoc = json.loads(mf.read_text())
        else:
            fbs, cdoc = fbs_members(http, season)
            mf.write_text(json.dumps([fbs, cdoc]))
        confs.update(cdoc)
        n = 0
        for stype, week, end in calendar(http, season):
            got = fetch_week(http, cache, season, stype, week, end, fbs)
            for r in got["rows"]:
                if r["status"] == "X":
                    dropped[season] += 1
                    continue
                if not (r["home_fbs"] or r["away_fbs"]):
                    continue
                rows[str(r["espn_id"])] = r        # the playoff week repeats bowl-week ids: last one wins
                n += 1
            for tid, t in got["teams"].items():
                prev = teams.get(tid, {})
                t["conf_by_season"] = prev.get("conf_by_season", {})
                teams[tid] = t
        for tid, gid in fbs.items():
            if tid in teams:
                teams[tid].setdefault("conf_by_season", {})[str(season)] = gid
        print(f"{season}: {n} games with an FBS side, {len(fbs)} FBS teams, "
              f"{dropped[season]} postponed or cancelled left out", flush=True)

    latest = str(max(int(s) for t in teams.values() for s in t.get("conf_by_season", {})) if teams else current)
    for t in teams.values():
        cbs = t.get("conf_by_season", {})
        t["fbs"] = latest in cbs
        t["conf"] = cbs.get(latest, "")
    ordered = sorted(rows.values(), key=lambda r: (r["date"], str(r["espn_id"])))
    with games_f.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=GAME_COLS)
        w.writeheader()
        w.writerows(ordered)
    teams_f.write_text(json.dumps({"season": int(latest), "conferences": confs,
                                   "teams": dict(sorted(teams.items(), key=lambda kv: int(kv[0])))},
                                  separators=(",", ":")))
    print(f"wrote {games_f} ({len(ordered)} rows) and {teams_f} ({len(teams)} teams); "
          f"{http.calls} requests so far", flush=True)

    if a.fpi:
        backfill_fpi(http, out, FIRST_SEASON - 1, current)

    if a.fpi_weekly:
        backfill_fpi_weekly(http, cache, out, seasons, current)

    if a.predictor:
        lo, _, hi = a.predictor.partition("-")
        want = set(range(int(lo), int(hi or lo) + 1))
        ids = [str(r["espn_id"]) for r in ordered if r["status"] == "F" and int(r["season"]) in want
               and int(r["home_fbs"]) and int(r["away_fbs"])]
        backfill_predictor(http, cache, out, ids)

    if a.lines:
        finals = [str(r["espn_id"]) for r in ordered if r["status"] == "F"]
        have = backfill_lines(http, cache, finals)
        keep = set(str(r["espn_id"]) for r in ordered)
        lrows = [lr for eid in finals if eid in keep and (lr := line_row(eid, have.get(eid, [])))]
        with lines_f.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=LINE_COLS)
            w.writeheader()
            w.writerows(lrows)
        print(f"wrote {lines_f} ({len(lrows)} games with a line of {len(finals)} finals); "
              f"{http.calls} requests in total", flush=True)


if __name__ == "__main__":
    sys.exit(main())
