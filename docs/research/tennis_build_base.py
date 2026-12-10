"""Build the tennis match base from ESPN's public scoreboard API.

Research script (not production code). Produces, under data/tennis/:
  atp.csv, wta.csv   one row per singles match (main draw and qualifying)
  events.csv         one row per tournament edition (surface/indoor/level merged
                     from data/tennis/tournaments.csv when that file exists)
  players.csv        ESPN athlete id -> name, country

Source, verified 2026-12-10:
  GET https://site.api.espn.com/apis/site/v2/sports/tennis/{atp|wta}/scoreboard?dates=YYYY&limit=500
  One call returns a whole season (10 to 28 MB of JSON). Without limit the
  response is capped at 100 events, which silently truncates the WTA season.
  Seasons 2007 onward carry match data; 2006 and earlier are empty shells.

Usage:
  python tennis_build_base.py [--cache DIR] [--from 2007] [--to 2026] [--refresh-current]
Raw season files are cached in DIR (default: a temp dir) so reruns are offline.
Only the standard library is needed.
"""
import argparse
import csv
import json
import os
import sys
import tempfile
import time
import unicodedata
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "tennis")
URL = "https://site.api.espn.com/apis/site/v2/sports/tennis/{tour}/scoreboard?dates={year}&limit=500"
SLUG = {"atp": "mens-singles", "wta": "womens-singles"}
ROUND = {
    "Qualifying 1st Round": "Q1", "Qualifying 2nd Round": "Q2", "Qualifying 3rd Round": "Q3",
    "Qualifying Final": "Q3", "Round 1": "R1", "Round 2": "R2", "Round 3": "R3", "Round 4": "R4",
    "Quarterfinal": "QF", "Semifinal": "SF", "Final": "F", "Group Stage": "RR", "Round Robin": "RR",
    "3rd Place": "BR", "Third Place": "BR",
}
QUALI = ("Q1", "Q2", "Q3")  # "QF" is the quarter-final, not a qualifying round
ROUND_ORDER = {r: i for i, r in enumerate(["Q1", "Q2", "Q3", "RR", "R1", "R2", "R3", "R4", "QF", "SF", "BR", "F"])}
STATUS = {"STATUS_FINAL": "F", "STATUS_RETIRED": "R", "STATUS_WALKOVER": "W", "STATUS_DEFAULTED": "D"}
# True names for recycled ids, found by aligning ESPN matches with an independent
# match list (see tennis_tournament_meta.py); ids not listed become "Player <id>".
NAME_FIX = {
    ("atp", 440): "Victor Hanescu", ("atp", 5029): "Rogerio Dutra Silva",
    ("atp", 1955): "Gerard Granollers", ("atp", 543): "Nenad Zimonjic", ("atp", 2904): "Gao Xin",
    ("wta", 3548): "Mirjana Lucic-Baroni", ("wta", 2673): "Klara Zakopalova",
    ("wta", 766): "Ekaterina Afinogenova", ("wta", 1119): "Dilyara Saidkhodjaeva",
    ("wta", 3308): "Ekaterina Shulaeva",
}
# Different people who share a name on the same tour keep separate identities.
KEY_SPLIT = {("wta", 10503): "ekaterina makarova (b. 1996)"}


def fetch(tour, year, cache, force=False):
    path = os.path.join(cache, f"{tour}_{year}_full.json")
    if force or not os.path.exists(path) or os.path.getsize(path) < 1000:
        req = urllib.request.Request(URL.format(tour=tour, year=year), headers={"User-Agent": "plus100-research"})
        with urllib.request.urlopen(req, timeout=180) as r:
            body = r.read()
        with open(path, "wb") as f:
            f.write(body)
        time.sleep(0.5)
    with open(path, "rb") as f:
        return json.load(f)


def norm(name):
    """Accent-free lower-case key used for cross-source matching."""
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower().replace("-", " ").replace("'", "").replace(".", " ")
    return " ".join(s.split())


def parse_match(c, major, tour):
    st = STATUS.get(c["status"]["type"]["name"])
    if st is None:
        return None
    comp = c.get("competitors") or []
    if len(comp) != 2:
        return None
    try:
        ids = [int(x["id"]) for x in comp]
    except (KeyError, ValueError):
        return None
    if min(ids) <= 0:
        return None
    wins = [x for x in comp if x.get("winner") is True]
    if len(wins) != 1:
        return None
    w = wins[0]
    l = comp[0] if comp[1] is w else comp[1]
    sets, wsets, lsets = [], 0, 0
    wl, ll = w.get("linescores") or [], l.get("linescores") or []
    for a, b in zip(wl, ll):
        ga, gb = int(a.get("value", 0)), int(b.get("value", 0))
        s = f"{ga}-{gb}"
        if "tiebreak" in a or "tiebreak" in b:
            s += "(%d)" % min(int(a.get("tiebreak", 0)), int(b.get("tiebreak", 0)))
        sets.append(s)
        if ga > gb:
            wsets += 1
        elif gb > ga:
            lsets += 1
    if st == "F" and not sets:
        return None
    rname = (c.get("round") or {}).get("displayName", "")
    rnd = ROUND.get(rname, "R?")
    # best-of is NOT reliable in the feed (format.regulation.periods is 5 for every
    # match in the ATP feed), so derive it: three sets won means best of five;
    # otherwise men's main-draw matches at the majors are best of five.
    if wsets >= 3:
        bo = 5
    elif st == "F":
        bo = 3
    else:
        bo = 5 if (tour == "atp" and major and rnd not in QUALI) else 3
    return {
        "date": c["date"][:10], "mid": c["id"], "rnd": rnd, "bo": bo, "st": st,
        "wid": int(w["id"]), "lid": int(l["id"]), "score": " ".join(sets),
        "_w": w, "_l": l,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=os.path.join(tempfile.gettempdir(), "plus100_espn_tennis"))
    ap.add_argument("--from", dest="y0", type=int, default=2007)
    ap.add_argument("--to", dest="y1", type=int, default=time.gmtime().tm_year)
    ap.add_argument("--refresh-current", action="store_true", help="re-download the latest season")
    a = ap.parse_args()
    os.makedirs(a.cache, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)

    meta = {}
    tpath = os.path.join(OUT, "tournaments.csv")
    if os.path.exists(tpath):
        with open(tpath, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                meta[(r["tour"], r["eid"], r["yr"])] = r

    players, events, fixed = {}, [], {}
    for tour in ("atp", "wta"):
        rows, seen = [], set()
        for year in range(a.y0, a.y1 + 1):
            d = fetch(tour, year, a.cache, force=(a.refresh_current and year == a.y1))
            for e in d.get("events", []):
                eid, _, yr = e["id"].partition("-")
                major = bool(e.get("major"))
                n = 0
                for g in e.get("groupings", []):
                    if g["grouping"]["slug"] != SLUG[tour]:
                        continue
                    for c in g["competitions"]:
                        m = parse_match(c, major, tour)
                        if m is None or m["mid"] in seen:
                            continue
                        seen.add(m["mid"])
                        for side in ("_w", "_l"):
                            x = m.pop(side)
                            ath = x.get("athlete") or {}
                            p = players.setdefault((tour, int(x["id"])), {"first": "9", "last": "0", "n": 0})
                            p["name"] = ath.get("displayName", "")
                            p["country"] = (ath.get("flag") or {}).get("alt", "")
                        m["eid"], m["yr"] = eid, yr
                        rows.append(m)
                        n += 1
                if n:
                    # A few old matches carry placeholder dates (1900, 2050) and some
                    # event windows are wrong, so trust the match dates: repair the
                    # placeholders from the other matches of the same edition and
                    # take the edition's start and end from its matches.
                    mine = rows[-n:]
                    lo, hi = f"{int(yr) - 1}-12-01", f"{int(yr) + 1}-01-31"
                    good = sorted(m["date"] for m in mine if lo <= m["date"] <= hi)
                    fallback = good[len(good) // 2] if good else e["date"][:10]
                    for m in mine:
                        if not (lo <= m["date"] <= hi):
                            same = sorted(x["date"] for x in mine if x["rnd"] == m["rnd"] and lo <= x["date"] <= hi)
                            m["date"] = same[len(same) // 2] if same else fallback
                            fixed[tour] = fixed.get(tour, 0) + 1
                    t = meta.get((tour, eid, yr), {})
                    events.append({
                        "tour": tour, "eid": eid, "yr": yr, "name": e.get("name", ""),
                        "city": (e.get("venue") or {}).get("displayName", ""),
                        "start": min(m["date"] for m in mine), "end": max(m["date"] for m in mine),
                        "major": int(major), "surface": t.get("surface", ""),
                        "indoor": t.get("indoor", ""), "level": t.get("level", ""), "n": n,
                    })
        rows.sort(key=lambda r: (r["date"], r["eid"], ROUND_ORDER.get(r["rnd"], 5), int(r["mid"])))
        for m in rows:  # first and last appearance, after the date repair
            for pid in (m["wid"], m["lid"]):
                p = players[(tour, pid)]
                p["first"], p["last"], p["n"] = min(p["first"], m["date"]), max(p["last"], m["date"]), p["n"] + 1
        cols = ["date", "eid", "yr", "rnd", "bo", "st", "wid", "lid", "score"]
        with open(os.path.join(OUT, f"{tour}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print(tour, "matches", len(rows), "first", rows[0]["date"], "last", rows[-1]["date"],
              "placeholder dates repaired", fixed.get(tour, 0))

    events.sort(key=lambda r: (r["tour"], r["start"], r["eid"]))
    with open(os.path.join(OUT, "events.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(events[0].keys()))
        w.writeheader()
        w.writerows(events)
    # ESPN recycles a few athlete ids across the tours: the feed then shows the id's
    # current owner on the old matches too (id 440 is Victor Hanescu in 2007-2015
    # men's matches but is displayed as Lizette Cabrera). The current owner is the
    # tour where the id was last seen; the other tour takes the name from NAME_FIX.
    shared = 0
    for (tour, pid), p in players.items():
        other = players.get(("wta" if tour == "atp" else "atp", pid))
        if other and other["last"] > p["last"]:
            p["name"] = NAME_FIX.get((tour, pid), f"Player {pid}")
            p["country"] = ""
            shared += 1
    with open(os.path.join(OUT, "players.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["tour", "pid", "name", "country", "key", "first", "last", "n"])
        for (tour, pid) in sorted(players):
            p = players[(tour, pid)]
            # key = the identity used by the model. ESPN holds some players under two
            # ids with the same name (Feliciano Lopez: 426 and 10025), so identity is
            # the accent-free name within a tour, except for the listed namesakes.
            key = KEY_SPLIT.get((tour, pid), norm(p["name"]))
            w.writerow([tour, pid, p["name"], p["country"], key, p["first"], p["last"], p["n"]])
    print("events", len(events), "player ids", len(players), "ids shared across tours", shared)


if __name__ == "__main__":
    sys.exit(main())
