"""Label every ESPN tournament edition with surface, indoor flag and level.

Research script. ESPN's tennis feed has no surface field (and its core API's
venue.indoor flag is false even for indoor events), so the labels come from two
independent sources that are then cross-checked:

  1. TennisMyLife (TML) match files: each ESPN edition is matched to the same
     tournament in TML on the pairs of players who met there. TML files are read
     from --tml DIR (download them yourself from
     https://stats.tennismylife.org/tennis-match-database; their terms allow
     personal, educational and non-commercial research use only, and no TML rows
     are copied into the output).
  2. Wikipedia season calendars (CC BY-SA 4.0), matched on champion, city, name
     and week by tennis_wiki_labels.py and passed in with --wiki FILE.

Output: data/tennis/tournaments.csv, a small table of facts about tournaments
(tour, eid, yr, surface, indoor, level, src). src says where a row came from:
"tml+wiki" both sources and the same surface, "tml" or "wiki" one source,
"carry" copied from the nearest labelled edition of the same ESPN tournament id.

The script also reports coverage (which ESPN editions have no TML counterpart,
which TML events ESPN lacks), the agreement between the two label sources and
the player-name variants between ESPN and TML.

Usage: python tennis_tournament_meta.py --tml DIR [--wiki FILE] [--report out.json]
"""
import argparse
import collections
import csv
import json
import os
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "tennis")
LEVEL = {  # one simple scale for both tours
    "G": "G", "M": "M", "1000": "M", "PM": "M", "P5": "M", "T1": "M",
    "500": "500", "P": "500", "T2": "500",
    "250": "250", "I": "250", "T3": "250", "T4": "250",
    "F": "F", "O": "O", "A": "A", "W": "A", "D": "D",
}


def norm(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower().replace("-", " ").replace("'", "").replace(".", " ")
    return " ".join(s.split())


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tml", required=True)
    ap.add_argument("--wiki", default="")
    ap.add_argument("--report", default="")
    a = ap.parse_args()
    wiki = {(r["tour"], r["eid"], r["yr"]): r for r in read(a.wiki)} if a.wiki else {}

    allplayers = read(os.path.join(OUT, "players.csv"))
    events = read(os.path.join(OUT, "events.csv"))
    out, report = [], {}
    for tour, suffix in (("atp", ""), ("wta", "_wta")):
        matches = read(os.path.join(OUT, f"{tour}.csv"))
        players = {r["pid"]: r for r in allplayers if r["tour"] == tour}
        espn = collections.defaultdict(list)  # (eid, yr) -> main-draw matches
        for m in matches:
            if m["rnd"] not in ("Q1", "Q2", "Q3"):
                espn[(m["eid"], m["yr"])].append(m)
        tml = collections.defaultdict(dict)  # yr -> tourney_id -> info
        for yr in sorted({e["yr"] for e in events if e["tour"] == tour}):
            p = os.path.join(a.tml, f"{yr}{suffix}.csv")
            if not os.path.exists(p):
                continue
            for r in read(p):
                t = tml[yr].setdefault(r["tourney_id"], {
                    "name": r["tourney_name"], "surface": r["surface"], "indoor": r.get("indoor", ""),
                    "level": r["tourney_level"], "pairs": {}, "rows": []})
                t["pairs"][frozenset((norm(r["winner_name"]), norm(r["loser_name"])))] = r
                t["rows"].append(r)
        index = collections.defaultdict(lambda: collections.defaultdict(set))  # yr -> pair -> tourney ids
        for yr, ts in tml.items():
            for tid, t in ts.items():
                for pair in t["pairs"]:
                    index[yr][pair].add(tid)

        stats = collections.Counter()
        variants = collections.Counter()
        used = collections.defaultdict(set)
        winner_disagree = 0
        compared = 0
        for (eid, yr), ms in sorted(espn.items(), key=lambda kv: (kv[0][1], kv[0][0])):
            pairs = {}
            for m in ms:
                pairs[frozenset((players[m["wid"]]["key"], players[m["lid"]]["key"]))] = m
            votes = collections.Counter()
            for y in (yr, str(int(yr) - 1), str(int(yr) + 1)):
                for pair in pairs:
                    for tid in index[y].get(pair, ()):
                        votes[(y, tid)] += 1
            best = votes.most_common(1)
            row = {"tour": tour, "eid": eid, "yr": yr, "surface": "", "indoor": "", "level": "", "src": ""}
            if best and best[0][1] >= max(3, 0.3 * len(pairs)):
                (y, tid), hits = best[0]
                t = tml[y][tid]
                used[y].add(tid)
                row.update(surface=t["surface"], indoor={"I": "1", "O": "0"}.get(t["indoor"], ""),
                           level=LEVEL.get(t["level"], t["level"]), src="match")
                stats["editions matched"] += 1
                stats["espn main-draw matches in matched editions"] += len(pairs)
                stats["of which found in TML by exact name pair"] += hits
                # name variants: an ESPN match whose pair is missing but one side is known
                tml_by_player = collections.defaultdict(list)
                for pair in t["pairs"]:
                    for nm in pair:
                        tml_by_player[nm].append(pair)
                for pair, m in pairs.items():
                    if pair in t["pairs"]:
                        r = t["pairs"][pair]
                        if m["st"] != "W":
                            compared += 1
                            if norm(r["winner_name"]) != players[m["wid"]]["key"]:
                                winner_disagree += 1
                        continue
                    names = list(pair)
                    for i in (0, 1):
                        if len(names) < 2:
                            break
                        known, other = names[i], names[1 - i]
                        cands = [q for q in tml_by_player.get(known, []) if q not in pairs]
                        if len(cands) == 1:
                            theirs = [n for n in cands[0] if n != known]
                            if theirs:
                                variants[(other, theirs[0])] += 1
            else:
                stats["editions unmatched"] += 1
                stats["espn main-draw matches in unmatched editions"] += len(pairs)
            out.append(row)

        # second source: Wikipedia season calendars (cross-check, fill blanks, indoor flag)
        agree = collections.Counter()
        for r in out:
            if r["tour"] != tour:
                continue
            q = wiki.get((tour, r["eid"], r["yr"]))
            if not q:
                if r["src"] == "match":
                    r["src"] = "tml"
                continue
            if r["src"] == "match":
                agree["editions with both labels"] += 1
                same = q["surface"] == r["surface"]
                cls = {"Carpet": "Hard"}.get(q["surface"], q["surface"]) == {"Carpet": "Hard"}.get(r["surface"], r["surface"])
                agree["same surface"] += same
                agree["same surface when carpet counts as hard"] += cls
                if r["indoor"] != "":
                    agree["indoor flag comparable"] += 1
                    agree["same indoor flag"] += r["indoor"] == q["indoor"]
                else:
                    r["indoor"] = q["indoor"]
                agree["level comparable"] += 1
                agree["same level"] += r["level"] == q["level"]
                r["src"] = "tml+wiki" if cls else "tml"
            else:
                r.update(surface=q["surface"], indoor=q["indoor"], level=q["level"], src="wiki")
                stats["editions labelled by Wikipedia only"] += 1

        # carry labels to unlabelled editions of the same tournament id (nearest year)
        by_eid = collections.defaultdict(list)
        for r in out:
            if r["tour"] == tour and r["src"]:
                by_eid[r["eid"]].append(r)
        for r in out:
            if r["tour"] == tour and not r["src"] and by_eid.get(r["eid"]):
                near = min(by_eid[r["eid"]], key=lambda x: abs(int(x["yr"]) - int(r["yr"])))
                r.update(surface=near["surface"], indoor=near["indoor"], level=near["level"], src="carry")
                stats["editions labelled by carry"] += 1
        stats["editions left without a label"] = sum(1 for r in out if r["tour"] == tour and not r["src"])

        # how well would carrying last year's label forward have worked? (production path)
        lab = {(r["eid"], int(r["yr"])): r for r in out if r["tour"] == tour and r["src"] in ("tml+wiki", "tml", "wiki")}
        cf = collections.Counter()
        for (eid, yr), r in lab.items():
            prev = [y for (e2, y) in lab if e2 == eid and y < yr]
            if not prev:
                if yr >= 2015:
                    cf["tournament ids first seen 2015 or later"] += 1
                continue
            p = lab[(eid, max(prev))]
            cf["editions with an earlier labelled edition"] += 1
            cf["same surface as the previous edition"] += p["surface"] == r["surface"]
            cf["same indoor flag as the previous edition"] += p["indoor"] == r["indoor"]
            cf["same level as the previous edition"] += p["level"] == r["level"]

        missing = collections.Counter()
        for yr, ts in tml.items():
            for tid, t in ts.items():
                if tid not in used[yr]:
                    missing[(LEVEL.get(t["level"], t["level"]))] += len(t["rows"])
        report[tour] = {
            "stats": dict(stats),
            "tml matches in events ESPN lacks, by level": dict(missing),
            "winner disagreements": [winner_disagree, compared],
            "label agreement tml vs wikipedia": dict(agree),
            "carry-forward check": dict(cf),
            "name variants (espn key, tml key, times seen)": [[a_, b_, n] for (a_, b_), n in variants.most_common(400)],
        }
        print(tour, dict(stats))
        print("  TML matches in events ESPN lacks, by level:", dict(missing))
        print("  winner disagreements:", winner_disagree, "of", compared)
        print("  distinct name variants:", len(variants))
        print("  label agreement TML vs Wikipedia:", dict(agree))
        print("  carry-forward check:", dict(cf))

    # qualifying-only or otherwise absent editions inherit nothing; leave blank
    out.sort(key=lambda r: (r["tour"], r["yr"], int(r["eid"])))
    with open(os.path.join(OUT, "tournaments.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["tour", "eid", "yr", "surface", "indoor", "level", "src"])
        w.writeheader()
        w.writerows(out)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)


if __name__ == "__main__":
    main()
