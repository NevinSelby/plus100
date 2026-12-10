"""Backfill ESPN BET closing player-prop lines from ESPN's core API.

Research prototype (docs/research/nba-market-study.md). Standard library +
requests only. Resumable: every fetched game is appended to a raw JSONL cache
first, and a rerun only asks for the games it does not hold yet.

  python docs/research/nba_proplines_backfill.py fetch <season> <raw.jsonl>   # one call per game (plus pages)
  python docs/research/nba_proplines_backfill.py build <raw.jsonl> [<raw.jsonl> ...]   # -> data/nba/prop_lines.csv.gz

Endpoint (no key):
  https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{id}/competitions/{id}/odds/{provider}/propBets?limit=1000&page=N
    items carry athlete, type (1 points, 2 assists, 3 rebounds, 4 threes), current.target.value (the line),
    odds.american.value (the price), current.over / current.under (which side the item is) and the opening line.

What ESPN keeps (probed 2026-12-10): nothing for 2022-23; ESPN BET (provider 58)
from late December 2023; ESPN BET for 2024-25 except about 26 December to
mid-February, when only combination markets are stored; ESPN BET for the first
weeks of 2025-26; DraftKings (provider 100) answers 404 for most of 2025-26 and,
where present (2026-27), does not say which item is the over, so it is skipped.
`lastUpdated` is a settlement time (hours after tip-off), not the time of the
last price change, so it cannot prove the price is pre-game; the lines are
checked against results in the study instead.
"""
from __future__ import annotations

import csv
import gzip
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
GAMES = ROOT / "data" / "nba" / "games.csv"
LINES = ROOT / "data" / "nba" / "lines.csv"
OUT = ROOT / "data" / "nba" / "prop_lines.csv.gz"
URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{e}/competitions/{e}/odds/{p}/propBets"
UA = {"User-Agent": "Mozilla/5.0 (research backfill)"}
CORE = {"1": "points", "2": "assists", "3": "rebounds", "4": "threes"}
WORKERS, PAUSE = 2, 0.5


def _num(x):
    try:
        return float(str(x).replace("+", "").replace("Even", "100").replace("EVEN", "100"))
    except (TypeError, ValueError):
        return None


def fetch(season: str, raw: Path) -> None:
    games = sorted((g for g in csv.DictReader(GAMES.open()) if g["season"] == season), key=lambda g: (g["date"], g["espn_id"]))
    lines = {r["espn_id"]: r for r in csv.DictReader(LINES.open())}
    have = set()
    if raw.exists():
        for ln in raw.open():
            try:
                have.add(json.loads(ln)["espn_id"])
            except ValueError:
                continue
    todo = []
    for g in games:
        if g["espn_id"] in have or g["espn_id"] not in lines:
            continue
        pid = lines[g["espn_id"]]["provider"].split("(")[-1].rstrip(")")
        if pid == "100":
            continue                      # DraftKings: 404 for 2025-26, unlabelled sides where present
        todo.append((g["espn_id"], "58" if pid in ("1004", "40") else pid))
    print(len(games), "games,", len(have), "cached,", len(todo), "to fetch", flush=True)
    lock = threading.Lock()
    fh = raw.open("a")
    done = [0]

    def one(job):
        eid, pid = job
        rec = {"espn_id": eid, "provider": pid, "status": None, "count": 0, "items": []}
        page, pages = 1, 1
        while page <= pages:
            ok = False
            for attempt in range(3):
                try:
                    r = requests.get(URL.format(e=eid, p=pid), params={"limit": 1000, "page": page}, headers=UA, timeout=40)
                    if r.status_code == 404:
                        rec["status"] = 404
                        ok, pages = True, 0
                        break
                    if r.status_code == 200:
                        d = r.json()
                        rec["status"], rec["count"], pages = 200, d.get("count"), d.get("pageCount") or 1
                        for it in d.get("items") or []:
                            t = (it.get("type") or {}).get("id")
                            if t not in CORE or "athlete" not in it:
                                continue
                            cur, op, od = it.get("current") or {}, it.get("open") or {}, it.get("odds") or {}
                            side = "over" if "over" in cur else "under" if "under" in cur else None
                            rec["items"].append([it["athlete"]["$ref"].split("/athletes/")[1].split("?")[0], CORE[t], side,
                                                 (cur.get("target") or {}).get("value"), _num((od.get("american") or {}).get("value")),
                                                 (op.get("target") or {}).get("value"), _num((od.get("american") or {}).get("open")),
                                                 it.get("lastUpdated")])
                        ok = True
                        break
                except (requests.RequestException, ValueError):
                    pass
                time.sleep(2 + 2 * attempt)
            if not ok:
                rec = None                # a failed fetch is not cached: the next run retries it
                break
            page += 1
            time.sleep(PAUSE)
        with lock:
            if rec is not None:
                fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
                fh.flush()
            done[0] += 1
            if done[0] % 100 == 0:
                print(done[0], flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(one, todo))
    fh.close()
    print("fetch finished", flush=True)


def _implied(american: float) -> float:
    return 100.0 / (american + 100.0) if american > 0 else -american / (-american + 100.0)


def build(raws: list[Path]) -> None:
    """One row per game, athlete and stat: the MAIN line, which is the two-sided
    line whose prices are nearest to even (books also store a ladder of
    alternative lines)."""
    rows, games = [], 0
    for raw in raws:
        for ln in raw.open():
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            by: dict = {}
            for a, stat, side, line, price, oline, _oprice, _upd in rec["items"]:
                if side is None or line is None or price is None or price == 0:
                    continue
                by.setdefault((a, stat, float(line)), {})[side] = (price, oline)
            main: dict = {}
            n_alt: dict = {}
            for (a, stat, line), v in by.items():
                if "over" not in v or "under" not in v:
                    continue
                n_alt[(a, stat)] = n_alt.get((a, stat), 0) + 1
                po, pu = _implied(v["over"][0]), _implied(v["under"][0])
                bal = abs(po - pu)
                if (a, stat) not in main or bal < main[(a, stat)][0]:
                    main[(a, stat)] = (bal, line, v["over"][0], v["under"][0], v["over"][1])
            games += bool(main)
            for (a, stat), (_, line, o, u, oline) in sorted(main.items()):
                rows.append({"espn_id": rec["espn_id"], "athlete_id": a, "stat": stat, "line": f"{line:g}",
                             "over_american": f"{o:g}", "under_american": f"{u:g}",
                             "open_line": "" if oline is None else f"{float(oline):g}",
                             "lines_listed": n_alt[(a, stat)], "provider": f"ESPN BET ({rec['provider']})"})
    with gzip.open(OUT, "wt", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} main lines from {games} games written to {OUT}")


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        fetch(sys.argv[2], Path(sys.argv[3]))
    else:
        build([Path(a) for a in sys.argv[2:]])
