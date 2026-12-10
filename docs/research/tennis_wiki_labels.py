"""Surface, indoor flag and level of tour events from Wikipedia season pages.

Research script. ESPN's tennis feed carries no surface, so every ESPN tournament
edition needs a label from somewhere else. This script reads the season calendar
tables of English Wikipedia (text licensed CC BY-SA 4.0) and matches each listed
tournament to an ESPN edition in data/tennis/events.csv by champion, city, name
and week. Output: a CSV of (tour, eid, yr, surface, indoor, level, wiki_name,
how) that tennis_tournament_meta.py merges into data/tennis/tournaments.csv.

Pages read (MediaWiki API, action=query&prop=revisions):
  {year}_ATP_Tour, {year}_WTA_Tour, {year}_WTA_125K_series (2012 to 2020),
  {year}_WTA_125_tournaments (2021 on)

Usage: python tennis_wiki_labels.py --cache DIR --out FILE [--from 2007] [--to 2026]
Only the standard library is needed.
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data", "tennis")
API = "https://en.wikipedia.org/w/api.php"
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
MRE = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
STOP = set("open the of de la le du and presented by atp wta tennis championships championship "
           "international cup classic tour world masters grand prix tournament".split())


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r"[^a-z ]", " ", s.replace("-", " ").replace("'", ""))
    return " ".join(s.split())


def toks(s):
    return {t for t in norm(s).split() if t not in STOP and len(t) > 2}


def fetch(title, cache):
    path = os.path.join(cache, title + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    q = urllib.parse.urlencode(dict(action="query", prop="revisions", rvprop="content", rvslots="main",
                                    titles=title, redirects=1, format="json", formatversion=2, maxlag=5))
    req = urllib.request.Request(API + "?" + q, headers={"User-Agent": "plus100-research (tennis tournament surfaces)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    page = (d.get("query", {}).get("pages") or [{}])[0]
    if page.get("missing") or not page.get("revisions"):
        out = {"missing": True, "title": title}
    else:
        out = {"parse": {"title": page["title"], "wikitext": page["revisions"][0]["slots"]["main"]["content"]}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f)
    time.sleep(3)
    return out


def clean(s):
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s).replace("&nbsp;", " ").replace("'''", "").replace("''", "")
    return " ".join(s.split())


def level_of(t):
    t = t.lower()
    if "grand slam" in t:
        return "G"
    if "olympic" in t:
        return "O"
    if "next gen" in t:
        return "A"
    if "finals" in t or "tour championships" in t or "elite trophy" in t or "tournament of champions" in t or "year-end" in t:
        return "F"
    if "1000" in t or "mandatory" in t or "premier 5" in t or "tier i " in t + " ":
        return "M"
    if "500" in t or "premier" in t or "tier ii " in t + " " or "international gold" in t or "championship series" in t:
        return "500"
    if "250" in t or "international" in t or "tier iii" in t or "tier iv" in t or "world tour" in t:
        return "250"
    if "125" in t:
        return "125"
    return ""


def parse_page(title, d):
    if "parse" not in d:
        return []
    w = d["parse"]["wikitext"]
    w = re.sub(r"<ref[^>/]*>.*?</ref>", "", w, flags=re.S)
    w = re.sub(r"<ref[^>]*/>", "", w)
    w = re.sub(r"<!--.*?-->", "", w, flags=re.S)
    year = int(title[:4])
    tour = "atp" if "ATP" in title else "wta"
    is125 = "125" in title
    out, week, month_sec = [], None, None
    for r in re.split(r"\n\|-", w):
        head = r[:140]
        m = re.search(r"(\d{1,2})\s+" + MRE, head)
        m2 = re.search(MRE + r"\s+(\d{1,2})\b", head)
        dd = mm = None
        if m:
            dd, mm = int(m.group(1)), MON[m.group(2).lower()]
        elif m2:
            dd, mm = int(m2.group(2)), MON[m2.group(1).lower()]
        if dd and 1 <= dd <= 31:
            yy = year - 1 if (mm == 12 and month_sec in (None, "January")) else year
            try:
                week = dt.date(yy, mm, dd)
            except ValueError:
                pass
        for t in re.finditer(r"\[\[(\d{4}) [^\]|]*\|([^\]]+)\]\]\s*<br\s*/?>(.*?)(?:\|\||\n\|)", r, flags=re.S):
            segc = [clean(x) for x in re.split(r"<br\s*/?>", t.group(3))]
            sm, i, sg = None, 0, ""
            for i, sg in enumerate(segc[1:6], start=1):
                sm = re.search(r"\b(hard|clay|grass|carpet)\b(\s*\((?:i|indoor)\))?", sg, flags=re.I)
                if sm:
                    break
            if not sm:
                continue
            name = clean(t.group(2))
            lvl_txt = " | ".join(segc[1:i]) if i > 1 else ""
            lvl = "125" if is125 else (level_of(lvl_txt) or level_of(name))
            mc = re.search(r"\[\[([^\]|]*)(?:\|([^\]]*))?\]\]", r[t.end():])
            champ = re.sub(r"\s*\(.*?\)", "", (mc.group(2) or mc.group(1))).strip() if mc else ""
            out.append(dict(tour=tour, year=year, week=week, name=name, loc=segc[0], level=lvl,
                            surface=sm.group(1).capitalize(),
                            indoor=int(bool(sm.group(2)) or "indoor" in sg.lower()), champ=champ))
            break
        ms = re.findall(r"===\s*(January|February|March|April|May|June|July|August|September|October|November|December)\s*===", r)
        if ms:
            month_sec = ms[-1]
    return out


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--from", dest="y0", type=int, default=2007)
    ap.add_argument("--to", dest="y1", type=int, default=time.gmtime().tm_year)
    a = ap.parse_args()
    os.makedirs(a.cache, exist_ok=True)

    wiki = []
    for y in range(a.y0, a.y1 + 1):
        titles = [f"{y}_ATP_Tour", f"{y}_WTA_Tour"]
        if 2012 <= y <= 2020:
            titles.append(f"{y}_WTA_125K_series")
        if y >= 2021:
            titles.append(f"{y}_WTA_125_tournaments")
        for t in titles:
            rows = parse_page(t, fetch(t, a.cache))
            seen = set()
            for r in rows:
                k = (r["tour"], r["year"], r["name"], r["champ"])
                if k not in seen:
                    seen.add(k)
                    wiki.append(r)
            print(t, len(rows))

    players = {(r["tour"], r["pid"]): r["name"] for r in read(os.path.join(DATA, "players.csv"))}
    events = read(os.path.join(DATA, "events.csv"))
    final_w = {}
    for tour in ("atp", "wta"):
        for m in read(os.path.join(DATA, f"{tour}.csv")):
            if m["rnd"] == "F" and m["st"] != "W":
                final_w[(tour, m["eid"], m["yr"])] = players.get((tour, m["wid"]), "")

    out = []
    for tour in ("atp", "wta"):
        ev = [e for e in events if e["tour"] == tour]
        cand = []
        for ei, e in enumerate(ev):
            kfw = frozenset(norm(final_w.get((tour, e["eid"], e["yr"]), "")).split())
            nven, nname, tk = norm(e["city"]), norm(e["name"]), toks(e["name"])
            last = dt.date.fromisoformat(e["end"])
            for wi, q in enumerate(wiki):
                if q["tour"] != tour or q["year"] != int(e["yr"]):
                    continue
                kc = frozenset(norm(q["champ"]).split())
                champ = bool(kfw) and bool(kc) and (kfw == kc or len(kfw & kc) >= 2)
                ncity = norm(q["loc"].split(",")[0])
                city = len(ncity) > 3 and (ncity in nven or ncity in nname)
                if not (champ or city):
                    continue
                qt = toks(q["name"])
                jac = len(tk & qt) / max(1, len(tk | qt))
                dd = abs((q["week"] - (last - dt.timedelta(days=6))).days) if q["week"] else 99
                sc = 3 * champ + 2 * city + 2 * jac + (2 if dd <= 10 else 1 if dd <= 24 else -2 if dd > 60 else 0)
                if (q["level"] == "G") != (e["major"] == "1"):
                    sc -= 3
                cand.append((sc, ei, wi, champ, city))
        cand.sort(key=lambda c: -c[0])
        used_e, used_w = set(), set()
        for sc, ei, wi, champ, city in cand:
            if ei in used_e or wi in used_w or sc < 3:
                continue
            used_e.add(ei)
            used_w.add(wi)
            e, q = ev[ei], wiki[wi]
            out.append(dict(tour=tour, eid=e["eid"], yr=e["yr"], surface=q["surface"], indoor=q["indoor"],
                            level=q["level"], wiki_name=q["name"],
                            how=("champ" if champ else "") + ("+city" if city else "")))
        print(tour, "ESPN editions", len(ev), "matched to a Wikipedia row", len(used_e))
    out.sort(key=lambda r: (r["tour"], r["yr"], int(r["eid"])))
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["tour", "eid", "yr", "surface", "indoor", "level", "wiki_name", "how"])
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    main()
