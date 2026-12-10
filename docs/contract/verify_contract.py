"""Executable form of docs/contract/CONTRACT.md.

Usage:  python docs/contract/verify_contract.py [base-url] [sport ...]
        python docs/contract/verify_contract.py http://localhost:8111 nfl cfb

Exercises every endpoint of the named sports (default: all five) and checks
shapes and invariants. Spends no odds credits: the Edge board endpoints are
never called here. Exit code 1 if anything fails.
"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].startswith("http") else "http://localhost:8111"
WANT = [a for a in sys.argv[1:] if not a.startswith("http")] or ["soccer", "nba", "nfl", "cfb", "tennis"]
FAILS: list[str] = []
BANNED = ("—",)                      # em dash: never in product copy


def get(path: str, timeout: int = 180, **params):
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    url = BASE + path + ("?" + q if q else "")
    if "localhost" not in BASE:
        time.sleep(0.4)                   # a public host rate-limits bursts
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except Exception:  # noqa: BLE001
            return e.code, None


def chk(cond, msg: str) -> bool:
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)
    return bool(cond)


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)


def clean_copy(tag: str, payload) -> None:
    bad = [s for s in strings(payload) if any(b in s for b in BANNED)]
    chk(not bad, f"{tag}: no em dashes in copy" + (f" (found in: {bad[0][:60]!r})" if bad else ""))


def near(x, target, tol=2e-3) -> bool:
    return isinstance(x, (int, float)) and abs(x - target) <= tol


def check_explain(tag: str, p: dict) -> None:
    ex = p.get("explain")
    chk(isinstance(ex, list) and 3 <= len(ex) <= 8 and all(isinstance(s, dict) and s.get("title") and s.get("text") for s in ex),
        f"{tag}: explain has 3-8 steps with title and text")


def check_analysis(tag: str, p: dict, sides: tuple) -> None:
    a = p.get("analysis")
    if not chk(isinstance(a, dict), f"{tag}: analysis object present"):
        return
    v = a.get("verdict") or {}
    chk(v.get("action") in ("pass", "lean"), f"{tag}: verdict.action is pass or lean on a predict page ({v.get('action')})")
    chk(bool(v.get("headline")) and bool(v.get("why")), f"{tag}: verdict has headline and why")
    fs = a.get("factors")
    ok = isinstance(fs, list) and len(fs) >= 2 and all(
        f.get("key") and f.get("label") and f.get("detail")
        and f.get("favours") in sides + ("over", "under", "neutral")
        and f.get("size") in ("big", "medium", "small")
        and f.get("basis") in ("fitted", "measured", "market", "reported", "assumed") for f in fs)
    chk(ok, f"{tag}: at least two well-formed factors ({len(fs) if isinstance(fs, list) else fs})")
    chk(isinstance(a.get("risks"), list), f"{tag}: risks is a list")
    c = a.get("confidence") or {}
    chk(c.get("level") in ("high", "medium", "low") and isinstance(c.get("reasons"), list), f"{tag}: confidence level and reasons")
    mv = a.get("market_view") or {}
    chk(isinstance(mv.get("available"), bool), f"{tag}: market_view.available is a bool")


def check_report(sport: str) -> None:
    st, r = get(f"/api/{sport}/report")
    if not chk(st == 200 and isinstance(r, dict), f"{sport}: report responds ({st})"):
        return
    chk(bool(r.get("window")) and isinstance(r.get("n"), int) and r["n"] > 0, f"{sport}: report window and n ({r.get('window')}, {r.get('n')})")
    chk(isinstance(r.get("headline"), list) and len(r["headline"]) >= 2 and all(h.get("label") and h.get("value") for h in r["headline"]),
        f"{sport}: report headline tiles")
    cal = r.get("calibration")
    chk(isinstance(cal, list) and len(cal) >= 3 and all(0 <= b.get("predicted", -1) <= 1 and 0 <= b.get("actual", -1) <= 1 and b.get("n", 0) > 0 for b in cal),
        f"{sport}: report calibration buckets")
    chk(isinstance((r.get("vs_market") or {}).get("available"), bool) and bool(r.get("method")), f"{sport}: report vs_market and method")
    clean_copy(f"{sport} report", r)


def check_margin(sport: str) -> None:
    st, m = get(f"/api/{sport}/meta")
    if not chk(st == 200 and isinstance(m, dict), f"{sport}: meta responds ({st})"):
        return
    chk(bool(m.get("data_to")) and bool(m.get("season")) and isinstance(m.get("eval"), dict) and isinstance(m.get("fit"), dict),
        f"{sport}: meta has data_to, season, eval, fit (data_to {m.get('data_to')})")
    st, teams = get(f"/api/{sport}/teams")
    if not chk(st == 200 and isinstance(teams, list) and len(teams) >= 30, f"{sport}: teams list ({len(teams) if isinstance(teams, list) else st})"):
        return
    t0 = teams[0]
    chk(all(k in t0 for k in ("id", "name", "abbr", "logo", "color", "alt", "elo")), f"{sport}: team card fields")
    st, fx = get(f"/api/{sport}/fixtures", days=10)
    rows = (fx or {}).get("fixtures") if isinstance(fx, dict) else None
    chk(st == 200 and isinstance(rows, list), f"{sport}: fixtures responds ({len(rows) if isinstance(rows, list) else st} rows)")
    home, away, date = teams[0]["id"], teams[1]["id"], None
    if rows:
        f = rows[0]
        chk(all(k in f for k in ("home", "away", "home_team", "away_team", "kickoff", "date", "live", "neutral", "book_line", "book_total", "league")),
            f"{sport}: fixture row fields")
        chk(isinstance(f["home_team"], dict) and "elo" in f["home_team"], f"{sport}: fixture carries team cards")
        home, away, date = f["home"], f["away"], f["kickoff"]
    st, p = get(f"/api/{sport}/predict", home=home, away=away, date=date)
    if not chk(st == 200 and isinstance(p, dict), f"{sport}: predict responds ({st}) for {away} at {home}"):
        return
    tag = f"{sport} predict"
    chk(p.get("sport") == sport and bool(p.get("league")), f"{tag}: sport id and league")
    for side in ("home", "away"):
        chk(all(k in p[side] for k in ("id", "name", "abbr", "elo", "rest_days", "injuries", "injuries_unavailable")), f"{tag}: {side} block fields")
    w = p["win_prob"]
    chk(near(w["home"] + w["away"], 1) and "fair_odds" in w, f"{tag}: win probabilities sum to 1")
    pr = p["projected"]
    chk(all(k in pr for k in ("home", "away", "total", "margin", "spread")) and abs((pr["home"] - pr["away"]) - pr["margin"]) < 0.21
        and abs((pr["home"] + pr["away"]) - pr["total"]) < 0.21, f"{tag}: projected score is consistent with margin and total")
    chk(isinstance(p.get("spreads"), list) and len(p["spreads"]) >= 3
        and all(near(s["home_cover"] + s["away_cover"] + s.get("push", 0), 1) for s in p["spreads"]), f"{tag}: spread rows sum to 1 with pushes")
    chk(isinstance(p.get("totals"), list) and len(p["totals"]) >= 3
        and all(near(t["over"] + t["under"] + t.get("push", 0), 1) for t in p["totals"]), f"{tag}: total rows sum to 1 with pushes")
    mb = p.get("margin_bands")
    chk(isinstance(mb, list) and len(mb) >= 4 and near(sum(b["prob"] for b in mb), 1, 5e-3)
        and all(b.get("label") and b.get("side") in ("home", "away", "push") for b in mb), f"{tag}: margin_bands sum to 1")
    home_bands = sum(b["prob"] for b in (mb or []) if b.get("side") == "home")
    chk(abs(home_bands - w["home"]) < 0.03, f"{tag}: home margin bands agree with the home win probability ({home_bands:.3f} vs {w['home']:.3f})")
    adj = p.get("adjustments")
    chk(isinstance(adj, list) and len(adj) >= 2 and all(a.get("label") and "value" in a and a.get("basis") in ("fitted", "measured", "market", "reported", "assumed")
                                                         and a.get("applies_to") in ("margin", "total") for a in adj), f"{tag}: adjustments well-formed")
    chk(isinstance(p.get("inputs"), dict) and isinstance(p.get("caveats"), list) and bool(p.get("margin_note")), f"{tag}: inputs, caveats, margin_note")
    chk("market" in p and (p["market"] is None or isinstance(p["market"], dict)), f"{tag}: market is an object or null")
    if sport in ("nfl", "cfb"):
        kn = p.get("key_numbers")
        chk(isinstance(kn, list) and len(kn) >= 3 and all("margin" in k and 0 <= k["prob"] <= 1 for k in kn), f"{tag}: key_numbers present")
    check_explain(tag, p)
    check_analysis(tag, p, ("home", "away"))
    clean_copy(tag, p)
    st, bad = get(f"/api/{sport}/predict", home=home, away=home)
    chk(st == 400, f"{sport}: same team twice is a 400 ({st})")
    st, bad = get(f"/api/{sport}/predict", home="No Such Team FC", away=away)
    chk(st == 404, f"{sport}: unknown team is a 404 ({st})")
    check_report(sport)
    if sport in ("nba", "nfl") and rows:
        st, pp = get(f"/api/{sport}/props", home=home, away=away, date=date)
        pl = ((pp or {}).get("home", {}).get("players") or []) + ((pp or {}).get("away", {}).get("players") or [])
        chk(st == 200 and len(pl) >= (8 if sport == "nba" else 4) and bool((pp or {}).get("columns")), f"{sport}: props for {len(pl)} players")
        chk(all(near(x["over"] + x["under"], 1, 1e-6) and 0 <= x["over"] <= 1 for q in pl for x in q["stats"].values()), f"{sport}: props over + under = 1")
        clean_copy(f"{sport} props", pp)


def check_tennis() -> None:
    st, m = get("/api/tennis/meta")
    if not chk(st == 200 and isinstance(m, dict), f"tennis: meta responds ({st})"):
        return
    chk(bool(m.get("data_to")) and isinstance(m.get("eval"), dict), f"tennis: meta has data_to and eval (data_to {m.get('data_to')})")
    picks = {}
    for tour, q in (("atp", "a"), ("wta", "a")):
        st, pl = get("/api/tennis/players", q=q, tour=tour)
        ok = chk(st == 200 and isinstance(pl, list) and len(pl) >= 2, f"tennis: player search {tour} ({len(pl) if isinstance(pl, list) else st})")
        if ok:
            chk(all(k in pl[0] for k in ("id", "name", "tour", "elo", "matches")), f"tennis: player card fields ({tour})")
            picks[tour] = pl
    st, fx = get("/api/tennis/fixtures", days=7)
    chk(st == 200 and isinstance(fx, dict) and isinstance(fx.get("fixtures"), list) and "next_event" in fx,
        f"tennis: fixtures responds ({len((fx or {}).get('fixtures') or [])} matches, next_event {((fx or {}).get('next_event') or {}).get('name')})")
    for tour, pl in picks.items():
        for surface, bo in (("hard", 3), ("clay", 3)) + ((("grass", 5),) if tour == "atp" else ()):
            st, p = get("/api/tennis/predict", p1=pl[0]["id"], p2=pl[1]["id"], surface=surface, best_of=bo, tour=tour)
            tag = f"tennis predict {tour}/{surface}/bo{bo}"
            if not chk(st == 200 and isinstance(p, dict), f"{tag}: responds ({st})"):
                continue
            w = p["win_prob"]
            chk(near(w["p1"] + w["p2"], 1), f"{tag}: win probabilities sum to 1")
            sets = p.get("sets") or []
            chk(len(sets) == (4 if bo == 3 else 6) and near(sum(s["prob"] for s in sets), 1, 5e-3), f"{tag}: set scores sum to 1 ({len(sets)} outcomes)")
            p1sets = sum(s["prob"] for s in sets if s.get("winner") == "p1")
            chk(abs(p1sets - w["p1"]) < 0.02, f"{tag}: set scores agree with the match probability ({p1sets:.3f} vs {w['p1']:.3f})")
            fs = p.get("first_set") or {}
            chk(near(fs.get("p1", 0) + fs.get("p2", 0), 1), f"{tag}: first set sums to 1")
            g = p.get("games") or {}
            lo, hi = (12, 39) if bo == 3 else (18, 65)
            chk(lo <= g.get("expected_total", 0) <= hi and all(near(t["over"] + t["under"], 1) for t in g.get("totals", [])),
                f"{tag}: games total is sane ({g.get('expected_total')})")
            check_explain(tag, p)
            check_analysis(tag, p, ("p1", "p2"))
            clean_copy(tag, p)
    if "atp" in picks:
        pid = picks["atp"][0]["id"]
        st, _ = get("/api/tennis/predict", p1=pid, p2=pid, surface="hard", best_of=3, tour="atp")
        chk(st == 400, f"tennis: same player twice is a 400 ({st})")
        st, _ = get("/api/tennis/predict", p1=pid, p2="nobody-at-all", surface="hard", best_of=3, tour="atp")
        chk(st == 404, f"tennis: unknown player is a 404 ({st})")
    check_report("tennis")


def check_soccer() -> None:
    st, m = get("/api/meta")
    if not chk(st == 200 and isinstance(m, dict) and bool(m.get("data_to")), f"soccer: meta responds ({st})"):
        return
    st2, m2 = get("/api/soccer/meta")
    chk(st2 == 200 and (m2 or {}).get("data_to") == m.get("data_to"), f"soccer: /api/soccer/meta mirrors /api/meta ({st2})")
    st, fx = get("/api/fixtures/upcoming", days=6, limit=20)
    rows = (fx or {}).get("fixtures") or []
    chk(st == 200 and len(rows) > 0 and all("time_tbc" in r for r in rows), f"soccer: fixtures ({len(rows)} rows)")
    g = next((x for x in rows if not x.get("kicked_off")), rows[0] if rows else None)
    if not g:
        return
    st, p = get("/api/predict", home=g["home_id"], away=g["away_id"])
    if not chk(st == 200 and isinstance(p, dict), f"soccer: predict responds ({st}) for {g['home']} v {g['away']}"):
        return
    tag = "soccer predict"
    ox = p["markets"]["one_x_two"]
    chk(near(ox["home"] + ox["draw"] + ox["away"], 1), f"{tag}: 1X2 sums to 1")
    chk(near(sum(p["markets"]["margins"].values()), 1), f"{tag}: margins sum to 1")
    ht = p["markets"]["half_time"]
    chk(near(ht["home"] + ht["draw"] + ht["away"], 1), f"{tag}: half-time sums to 1")
    chk(isinstance(p.get("likely_scorers"), dict) and isinstance(p.get("likely_assisters"), dict), f"{tag}: scorers and assisters keyed by team")
    chk(len(p.get("caveats", [])) == len(set(p.get("caveats", []))), f"{tag}: no duplicate caveats")
    chk("market" in p and bool(p.get("league")), f"{tag}: league and market fields present")
    check_explain(tag, p)
    check_analysis(tag, p, ("home", "away"))
    clean_copy(tag, p)
    st, lu = get("/api/lineup", home=g["home_id"], away=g["away_id"])
    chk(st == 200 and len(lu["home"]["players"]) == 11, f"soccer: lineup has 11 chips (known {lu['home'].get('known') if st == 200 else st})")
    st, par = get("/api/parlay/suggest", home=g["home_id"], away=g["away_id"])
    chk(st == 200 and isinstance(par, dict) and "parlays" in par and par.get("n_sims"), "soccer: parlays payload shape")
    check_report("soccer")


def main() -> None:
    st, hz = get("/healthz", timeout=30)
    chk(st == 200 and (hz or {}).get("model_ready"), f"server ready at {BASE}")
    st, sp = get("/api/sports")
    rows = (sp or {}).get("sports", []) if isinstance(sp, dict) else []
    ids = [s.get("id") for s in rows]
    chk(st == 200 and ids == ["soccer", "basketball", "football", "tennis"], f"/api/sports lists the four sports in order ({ids})")
    leagues = [lg.get("id") for s in rows for lg in s.get("leagues", [])]
    chk(leagues == ["soccer", "nba", "nfl", "cfb", "tennis"], f"/api/sports leagues are soccer, nba, nfl, cfb, tennis ({leagues})")
    for s in rows:
        chk(all(k in s for k in ("id", "label", "kind", "entity", "leagues")) and s["kind"] in ("soccer", "margin", "tennis")
            and all(lg.get("label") and isinstance(lg.get("tools"), dict) for lg in s["leagues"]), f"/api/sports entry {s.get('id')} is well-formed")
    st, _ = get("/api/curling/meta")
    chk(st == 404, f"unknown sport is a 404 ({st})")
    for sport in WANT:
        print(f"\n== {sport} ==")
        try:
            if sport == "soccer":
                check_soccer()
            elif sport == "tennis":
                check_tennis()
            else:
                check_margin(sport)
        except Exception as e:  # noqa: BLE001
            chk(False, f"{sport}: checker crashed on the payload: {type(e).__name__}: {e}")
    print(f"\nFAILURES: {len(FAILS)}")
    for f in FAILS:
        print(" -", f)
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
