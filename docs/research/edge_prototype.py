"""Prototype of the shared market engine proposed for backend/edge.py.

Standard library and numpy only. Nothing here touches the network.

What it does, in the order a price is handled:
  1. collect()      bookmaker prices of one event grouped per proposition
                    (same market, same line, same player), with the guards a
                    professional applies before trusting a number
  2. devig()        remove one bookmaker's margin (multiplicative, additive,
                    power or Shin; power and Shin solved by bisection, no scipy)
  3. fair_price()   sharpness-weighted consensus across books, the market hold,
                    and which books were dropped and why
  4. shift_line()   the market's fair price carried to another line through the
                    sport's own margin or total distribution (a book hanging
                    -2.5 when the market is -3 is the commonest edge in US sports)
  5. grade_event()  best takeable price against the fair price (the market-only,
                    top-down edge), against the model (the model edge) and
                    against their blend, with an A/B/C grade and plain reasons
  6. stake_plan()   fractional Kelly with a cap, one stake budget per game and a
                    daily exposure cap
  7. clv()          closing line value in probability and in price terms
  8. SharedScan     one paid scan shared by every visitor, with a budget check

Run it:
    python docs/research/edge_prototype.py                  self-checks, then the fixture report
    python docs/research/edge_prototype.py FILE.json ...    the same report on saved Odds API payloads
                                                            (a list of events, one event, or a historical
                                                            snapshot with a "data" key)

The payload returned by fixture() at the bottom is a TEST FIXTURE: synthetic
prices shaped exactly like The Odds API v4 responses. It exists only to exercise
the code and must never be shown to a user.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
from statistics import NormalDist

import numpy as np

# --------------------------------------------------------------------------- odds helpers


def american_to_decimal(a: float) -> float:
    a = float(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def decimal_to_american(d: float) -> int:
    d = float(d)
    return int(round((d - 1) * 100)) if d >= 2 else int(round(-100 / (d - 1)))


def booksum(prices) -> float:
    """Sum of the raw implied probabilities (1.0 = no margin)."""
    return float(sum(1.0 / float(p) for p in prices))


def hold_pct(prices) -> float:
    """The bookmaker's theoretical hold on a market: the share of all money
    staked that the book keeps when its liabilities are balanced. -110/-110
    gives 4.55. Negative means the prices together are an arbitrage."""
    return (1 - 1 / booksum(prices)) * 100


# --------------------------------------------------------------------------- de-vig
DEVIG_METHODS = ("multiplicative", "additive", "power", "shin")


def devig_matrix(q: np.ndarray, method: str = "power") -> np.ndarray:
    """Margin-free probabilities for many markets at once.

    q is an (N, n) array of raw implied probabilities (1 / decimal odds), one
    row per market and one column per outcome. Returns the same shape with each
    row summing to 1.

    multiplicative  p_i = q_i / B                     (B = row sum)
    additive        p_i = q_i - (B - 1) / n           (can go negative on longshots:
                                                      rows where it does fall back
                                                      to multiplicative)
    power           p_i = q_i ** k, k solving sum = 1
    shin            p_i = (sqrt(z^2 + 4 (1 - z) q_i^2 / B) - z) / (2 (1 - z)),
                    z solving sum = 1 (Shin 1993; z is the share of informed money).
                    With two outcomes this is exactly the additive method.

    A row whose sum is at or below 1 (an exchange, or a no-vig book) has no
    margin to model, so every method returns q / B for it. So does a row holding
    an impossible price (implied probability of 1 or more).
    """
    q = np.asarray(q, dtype=float)
    if q.ndim == 1:
        return devig_matrix(q[None, :], method)[0]
    B = q.sum(axis=1, keepdims=True)
    mult = q / B
    if method == "multiplicative":
        return mult
    flat = (B[:, 0] <= 1 + 1e-9) | (q.max(axis=1) >= 1)
    if flat.any():                                          # solve only the rows that have a margin
        out = mult.copy()
        if not flat.all():
            out[~flat] = devig_matrix(q[~flat], method)
        return out
    if method == "additive":
        p = q - (B - 1) / q.shape[1]
        bad = p.min(axis=1) <= 0
        p[bad] = mult[bad]
        return p
    if method == "power":
        lo = np.ones(len(q))
        hi = np.full(len(q), 2.0)
        # widen the bracket until sum(q ** hi) < 1 for every row
        for _ in range(20):
            need = (q ** hi[:, None]).sum(axis=1) > 1
            if not need.any():
                break
            hi[need] *= 2
        for _ in range(50):
            mid = (lo + hi) / 2
            over = (q ** mid[:, None]).sum(axis=1) > 1
            lo = np.where(over, mid, lo)
            hi = np.where(over, hi, mid)
        p = q ** ((lo + hi) / 2)[:, None]
        return p / p.sum(axis=1, keepdims=True)
    if method == "shin":
        def shin_p(z):
            z = z[:, None]
            return (np.sqrt(z * z + 4 * (1 - z) * q * q / B) - z) / (2 * (1 - z))
        lo = np.zeros(len(q))
        hi = np.full(len(q), 0.9)
        for _ in range(50):
            mid = (lo + hi) / 2
            over = shin_p(mid).sum(axis=1) > 1
            lo = np.where(over, mid, lo)
            hi = np.where(over, hi, mid)
        p = shin_p((lo + hi) / 2)
        return p / p.sum(axis=1, keepdims=True)
    raise ValueError(f"unknown de-vig method: {method}")


def devig(prices, method: str = "power") -> list[float]:
    """Margin-free probabilities for ONE book's prices on one proposition.
    prices are decimal odds, one per outcome, all outcomes present."""
    q = np.array([1.0 / float(p) for p in prices])
    return [float(x) for x in devig_matrix(q, method)]


# --------------------------------------------------------------------------- policy
# Measured on real prices and results by docs/research/market_engine_study.py
# (the report docs/research/market-engine.md has every number):
#   soccer 1X2 and tennis match winner carry a favourite-longshot bias that the
#   power method removes best; college football moneylines carry one that the
#   Shin method (the additive method, with two outcomes) removes best and the
#   power method overcorrects; NBA and NFL moneylines show no difference between
#   methods that is distinguishable from noise, so the proportional method stays.
DEVIG_BY_SPORT = {"soccer": "power", "tennis": "power", "cfb": "shin",
                  "nba": "multiplicative", "nfl": "multiplicative"}

# Every constant below is either measured (the measurement is named; the numbers
# are in docs/research/market-engine.md) or a risk policy (labelled as one).
POLICY = {
    "sharp_share": 0.45,         # sharp books together carry just under half the vote: their number stands unless
                                 # every other book sits on the same side of it (measured on 61,652 soccer matches:
                                 # the bets this selects beat the close by more than the sharp book alone selects)
    "min_books": 3,              # fewer voting books than this and nothing is called value (measured: bets picked
                                 # against a median of two books beat the close 48% of the time, of three 71%)
    "stale_after_s": 600,        # a quote 10 minutes behind the freshest one of its event is treated as suspended
                                 # (documented: prices refresh every 60 s and a dead market leaves the feed after ~15 min)
    "max_hold_pct": 15.0,        # a book charging more than this on a proposition does not vote (policy)
    "check_pts": 4.5,            # best price this many implied-probability points beyond the other books: flagged
                                 # "check the price" (measured: the 99.5th percentile was 4.64 points on 184,956 real
                                 # best prices; in simultaneous prices these bets did well, so it is a warning only)
    "check_edge_pct": 10.0,      # so is an edge this large against the fair price (measured: 5.5% of selected bets)
    "error_pts": 10.0,           # beyond this the price is treated as an error or a different market and is never
                                 # called value (policy; the 99.99th percentile of real best prices was 10.76 points)
    "min_edge_pct": 2.0,         # the least edge ever called value (policy chosen from the measurement)
    "min_gap_pts": 1.0,          # and the price must beat the fair probability by this many points (measured rule)
    "min_gap_pts_no_sharp": 1.5,  # more when no sharp book is in the consensus (measured rule)
    "max_odds": 10.0,            # nothing longer than this is called value (measured: claimed edges above 10.0 lost 25% to 39%)
    "max_odds_no_sharp": 5.0,    # with no sharp book in the market, only shorter prices (measured)
    "kelly_fraction": 0.25,      # risk policy, not an estimate
    "max_stake_pct": 2.0,        # per bet and per game, % of bankroll (risk policy)
    "max_day_pct": 10.0,         # all stakes on one calendar day, % of bankroll (risk policy)
    "scan_ttl_s": 12 * 3600,     # a shared scan is served for 12 hours (budget policy) ...
    "scan_ttl_far_s": 24 * 3600,  # ... 24 when nothing starts within a day of it ...
    "late_look_s": 3 * 3600,     # ... with one more look allowed in the last 3 hours before the first start
    "reserve_per_day": 12.0,     # credits held back for every later day of the month (budget policy)
}

# "sharp": low-margin books that take large bets from winning players. Measured
# for Pinnacle on soccer (61,652 matches) and tennis (15,319 matches); carried
# to other sports as an assumption. Circa is listed for paid plans only.
SHARP_BOOKS = {"pinnacle", "circasports"}
# Peer-to-peer prices. Measured on soccer: as accurate as Pinnacle at the close,
# but 5.7% of pre-match exchange quotes sat more than 5 points away from it, and
# the feed shows no depth, so by default they neither vote nor count as a price
# you can take.
EXCHANGES = {"betfair_ex_uk", "betfair_ex_eu", "betfair_ex_au", "betfair", "matchbook", "smarkets", "novig",
             "prophetx", "kalshi", "polymarket", "polymarket_us", "betopenly", "limitless"}
# Pick'em sites whose prices the provider calls indicative only. Never used.
DFS_BOOKS = {"prizepicks", "underdog", "pick6", "parlayplay", "dabble_us_dfs"}
# Books priced by one trading team have one vote between them; each is still a
# price you can take. The Hard Rock state keys are documented by the provider
# as copies ("only populated if odds differ"). LowVig is BetOnline's
# reduced-margin brand: grouping it is an assumption, not a measurement.
FAMILY = {"hardrockbet_az": "hardrockbet", "hardrockbet_fl": "hardrockbet", "hardrockbet_oh": "hardrockbet",
          "lowvig": "betonlineag"}
# Ten named books cost the same as one region. Pinnacle is the anchor; the rest
# are US books on the free plan. A deployment setting, not a constant of the maths.
DEFAULT_BOOKS = ("pinnacle", "draftkings", "fanduel", "betmgm", "betrivers", "espnbet",
                 "hardrockbet", "bovada", "betonlineag", "lowvig")


def min_edge_pct(odds: float, has_sharp: bool = True, policy: dict = POLICY) -> float | None:
    """The edge (%) a price must clear to be called value, or None when a price
    this long is not graded at all. Two conditions in one number: at least
    min_edge_pct, and at least min_gap_pts points of probability past break-even
    (p - 1/odds >= g is the same as edge >= g * odds). Longer prices need more."""
    if odds > (policy["max_odds"] if has_sharp else policy["max_odds_no_sharp"]):
        return None
    gap = policy["min_gap_pts"] if has_sharp else policy["min_gap_pts_no_sharp"]
    return max(policy["min_edge_pct"], gap * odds)


def playable_to(p: float, has_sharp: bool = True, policy: dict = POLICY) -> float | None:
    """The shortest decimal price that still clears the bar at probability p:
    what to check your own book against when the scan is not fresh."""
    gap = (policy["min_gap_pts"] if has_sharp else policy["min_gap_pts_no_sharp"]) / 100
    if p <= gap:
        return None
    need = max((1 + policy["min_edge_pct"] / 100) / p, 1 / (p - gap))
    cap = policy["max_odds"] if has_sharp else policy["max_odds_no_sharp"]
    return None if need > cap else math.ceil(need * 1000 - 1e-9) / 1000


# --------------------------------------------------------------------------- collect
def _base_market(key: str) -> str:
    """alternate_spreads and spreads at the same line are one proposition, and
    so are player_points_alternate and player_points."""
    if key.startswith("alternate_"):
        key = key[len("alternate_"):]
    if key.endswith("_alternate"):
        key = key[:-len("_alternate")]
    return key


def _parse_ts(s) -> float | None:
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _is_whole(x) -> bool:
    return x is not None and abs(float(x) - round(float(x))) < 1e-9


def _is_quarter(x) -> bool:
    """An Asian quarter line (-0.25, 2.75) splits the stake over two lines, so
    its price is not the price of one yes-or-no proposition."""
    return x is not None and abs(float(x) * 2 - round(float(x) * 2)) > 1e-9


def decimal_event(event: dict) -> dict:
    """A copy of an event whose prices were requested in American format,
    converted to decimal. Production always asks for oddsFormat=decimal; this is
    for saved payloads."""
    ev = json.loads(json.dumps(event))
    for bk in ev.get("bookmakers", []):
        for mkt in bk.get("markets", []):
            for oc in mkt.get("outcomes", []):
                oc["price"] = round(american_to_decimal(oc["price"]), 4)
    return ev


def collect(event: dict, markets=None, use_exchanges: bool = False) -> dict:
    """One event's bookmaker prices grouped per proposition.

    Returns {(market, line, subject): {book_key: quote}} where
      market   the base market key ("spreads" also holds "alternate_spreads")
      line     None for moneylines, the total for totals, the HOME side's signed
               handicap for spreads (Home -3.5 and Home +3.5 never pool)
      subject  the player or team an outcome describes (props, team totals), else None
      quote    {"title", "ts" (unix seconds of the market's last_update or None),
                "prices": {outcome name: decimal odds}, "points": {outcome name: point}}

    Left out: pick'em sites, exchanges unless asked for, exchange lay markets
    (a lay price is not a price you can back) and Asian quarter lines.
    """
    home = event.get("home_team")
    groups: dict = {}
    for bk in event.get("bookmakers", []):
        bkey = bk.get("key")
        if not bkey or bkey in DFS_BOOKS or (bkey in EXCHANGES and not use_exchanges):
            continue
        for mkt in bk.get("markets", []):
            raw_key = mkt.get("key", "")
            if raw_key.endswith("_lay"):
                continue
            mkey = _base_market(raw_key)
            if markets is not None and mkey not in markets and raw_key not in markets:
                continue
            ts = _parse_ts(mkt.get("last_update") or bk.get("last_update"))
            for oc in mkt.get("outcomes", []):
                try:
                    price = float(oc["price"])
                except (KeyError, TypeError, ValueError):
                    continue
                if not 1.0 < price < 1000.0:
                    continue
                point = oc.get("point")
                subject = oc.get("description") or None
                if _is_quarter(point):
                    continue
                if point is None:
                    line = None
                elif mkey.startswith("spreads") and subject is None:
                    line = float(point) if oc.get("name") == home else -float(point)
                else:
                    line = float(point)
                q = groups.setdefault((mkey, line, subject), {}).setdefault(
                    bkey, {"title": bk.get("title") or bkey, "ts": ts, "prices": {}, "points": {}})
                # a base market and its alternate can both list the same line: keep the better price
                if oc["name"] not in q["prices"] or price > q["prices"][oc["name"]]:
                    q["prices"][oc["name"]] = price
                    q["points"][oc["name"]] = point
    return groups


# --------------------------------------------------------------------------- fair price
def weighted_median(values, weights) -> float:
    """The value at which the cumulative weight reaches half the total; when it
    lands exactly on a boundary, the mean of the two neighbours."""
    order = np.argsort(values)
    v = np.asarray(values, dtype=float)[order]
    w = np.asarray(weights, dtype=float)[order]
    cw = np.cumsum(w)
    half = cw[-1] / 2
    i = int(np.searchsorted(cw, half - 1e-12))
    if abs(cw[i] - half) < 1e-9 and i + 1 < len(v):
        return float((v[i] + v[i + 1]) / 2)
    return float(v[i])


def book_weights(books: list[str], policy: dict = POLICY) -> dict[str, float]:
    """Votes in the consensus. Every book has one vote; when sharp books are
    present they share `sharp_share` of the total between them, so they steer
    the fair price but cannot set it alone against every other book. With no
    sharp book the weights are equal and the result is the plain median."""
    sharp = [b for b in books if b in SHARP_BOOKS]
    rest = [b for b in books if b not in SHARP_BOOKS]
    w = {b: 1.0 for b in books}
    if sharp and rest:
        s = policy["sharp_share"]
        each = s / (1 - s) * len(rest) / len(sharp)
        for b in sharp:
            w[b] = each
    return w


def fair_price(quotes: dict, *, method: str = "power", n_outcomes: int | None = None,
               ref_ts: float | None = None, policy: dict = POLICY) -> dict | None:
    """The margin-free consensus for one proposition.

    quotes is one value of collect(): {book_key: quote}. Returns None when no
    book quotes every outcome, else
      {"p": {outcome: fair probability}, "fair_odds": {outcome: 1 / p},
       "hold_pct": median single-book hold, "best_hold_pct": hold if you took the
       best price on every outcome (negative = the books disagree enough to be an
       arbitrage, often a sign one of them is stale),
       "n_books", "n_sharp", "books": [keys that voted], "usable": {book: quote}
       (prices you could take), "dropped": {book: reason}, "enough": bool,
       "line_from": None (set by grade_event when the fair price was carried over
       from another line)}

    On a whole-number line the prices already allow for the stake coming back
    on a tie, so these are probabilities GIVEN no tie.
    """
    dropped: dict[str, str] = {}
    sizes = [len(q["prices"]) for q in quotes.values()]
    if n_outcomes is None:                                  # the size most books quote
        n_outcomes = max(set(sizes), key=lambda k: (sizes.count(k), k)) if sizes else 0
    if n_outcomes < 2:
        return None                                         # one-sided market: no margin can be removed
    complete: dict = {}
    for b, q in quotes.items():
        if len(q["prices"]) != n_outcomes:
            dropped[b] = "does not quote every outcome"
        elif ref_ts and q["ts"] and ref_ts - q["ts"] > policy["stale_after_s"]:
            dropped[b] = "price not refreshed with the others (suspended or stale)"
        else:
            complete[b] = q
    if not complete:
        return None
    name_sets = [tuple(sorted(q["prices"])) for q in complete.values()]
    names = list(max(set(name_sets), key=name_sets.count))  # the outcome names most books use
    usable = {}
    for b, q in complete.items():
        if sorted(q["prices"]) == names:
            usable[b] = q
        else:
            dropped[b] = "different outcomes"
    voters, seen_family = [], set()
    for b in sorted(usable, key=lambda k: (k not in SHARP_BOOKS, k)):
        fam = FAMILY.get(b, b)
        if fam in seen_family:
            continue                                        # one vote per trading team; still a takeable price
        h = hold_pct(usable[b]["prices"].values())
        if h > policy["max_hold_pct"]:
            dropped[b] = f"margin of {h:.1f}% is too wide to inform the fair price"
            continue
        seen_family.add(fam)
        voters.append(b)
    if not voters:
        return None
    q = np.array([[1.0 / usable[b]["prices"][n] for n in names] for b in voters])
    probs = devig_matrix(q, method)                         # one call for every book
    w = book_weights(voters, policy)
    wl = [w[b] for b in voters]
    p = np.array([weighted_median(probs[:, i], wl) for i in range(len(names))])
    p = p / p.sum()
    best = {n: max(qq["prices"][n] for qq in usable.values()) for n in names}
    return {"p": {n: float(x) for n, x in zip(names, p)},
            "fair_odds": {n: float(1 / x) for n, x in zip(names, p)},
            "hold_pct": float(np.median((1 - 1 / q.sum(axis=1)) * 100)),
            "best_hold_pct": hold_pct(best.values()),
            "n_books": len(voters), "n_sharp": sum(b in SHARP_BOOKS for b in voters),
            "books": voters, "usable": usable, "dropped": dropped, "enough": len(voters) >= policy["min_books"],
            "line_from": None}


# --------------------------------------------------------------------------- grading
def kelly_fraction(p: float, odds: float) -> float:
    """Full-Kelly share of bankroll for a bet won with probability p at decimal
    odds. With a push possible, pass the probability given no push: the push
    leaves the Kelly fraction unchanged."""
    return max(0.0, (p * odds - 1) / (odds - 1))


def default_label(market: str, line, subject, name: str, point) -> str:
    who = f"{subject} " if subject else ""
    if point is None:
        return f"{who}{name}".strip() if market != "h2h" or name == "Draw" else f"{name} win"
    if market.startswith("spreads"):
        return f"{name} {float(point):+g}"
    return f"{who}{name.lower() if subject else name} {float(point):g}"


def shift_line(p0: float, line0: float, line1: float, prob) -> float | None:
    """The market's fair probability at line1, given that it is p0 at line0.

    prob(mu, line) is the sport's own distribution: the probability that the
    reference side wins at `line` GIVEN no push when the expected margin (or
    total) is mu, rising with mu. The reference side is the home team at its
    handicap for spreads and the Over for totals. The engine finds the mu that
    reproduces the market at line0 and reads the same distribution at line1, so
    key numbers and pushes are handled by whoever fitted the distribution.
    Returns None when the distribution cannot reproduce p0."""
    if not 0 < p0 < 1:
        return None
    lo, hi = -1.0, 1.0
    for _ in range(14):                                     # widen to +-16,384: any margin or total
        a, b = prob(lo, line0), prob(hi, line0)
        if a is None or b is None:
            return None
        if a <= p0 <= b:
            break
        if a > p0:
            lo *= 2
        if b < p0:
            hi *= 2
    else:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if prob(mid, line0) < p0:
            lo = mid
        else:
            hi = mid
    p1 = prob((lo + hi) / 2, line1)
    return None if p1 is None or not 0 < p1 < 1 else float(p1)


def _carry_lines(fairs: dict, home: str | None, line_prob) -> None:
    """A line too few books quote borrows the fair price of its market's main
    line, moved across with shift_line. Changes `fairs` in place."""
    families: dict = {}
    for (mkey, line, subject), fair in fairs.items():
        if line is not None and len(fair["p"]) == 2:
            families.setdefault((mkey, subject), []).append((line, fair))
    for (mkey, subject), members in families.items():
        solid = [(ln, f) for ln, f in members if f["enough"]]
        if not solid or len(solid) == len(members):
            continue
        main_line, main = max(solid, key=lambda t: (t[1]["n_sharp"] > 0, t[1]["n_books"], -abs(t[0])))
        ref = home if mkey.startswith("spreads") and subject is None else "Over"
        if ref not in main["p"]:
            continue
        for ln, f in members:
            if f["enough"] or ref not in f["p"]:
                continue
            p1 = shift_line(main["p"][ref], main_line, ln, lambda mu, L: line_prob(mkey, subject, mu, L))
            if p1 is None:
                continue
            other = next(n for n in f["p"] if n != ref)
            f["p"] = {ref: p1, other: 1 - p1}
            f["fair_odds"] = {ref: 1 / p1, other: 1 / (1 - p1)}
            f.update(n_books=main["n_books"], n_sharp=main["n_sharp"], enough=True, line_from=main_line)


def grade_event(event: dict, *, sport: str, model_prob=None, label=default_label,
                market_weight=1.0, markets=None, n_outcomes=None, line_prob=None, my_books=None,
                method: str | None = None, now: float | None = None, policy: dict = POLICY) -> tuple[list[dict], str | None]:
    """Every priced proposition of one event as rows a client can render.

    sport          "soccer", "nba", "nfl", "cfb" or "tennis": picks the de-vig method.
    model_prob(market, line, subject, outcome name, point) -> None when the model
        has no view, a probability, or (p_win, p_push) on a whole-number line.
        Leave it out for a market-only scan.
    market_weight  share of the fair market price in the blend (1.0 = market only):
        one number, or {market key: number, "*": default}. Fitted per sport and
        market by the sport module; this engine never guesses it.
    n_outcomes(market) -> how many outcomes a complete quote has (3 for a soccer
        moneyline). Defaults to the size most books quote.
    line_prob(market, subject, mu, line) -> the sport's distribution for
        shift_line (see there), or None for a market it does not cover. With it,
        a line only one or two books hang is priced from the market's main line.
        Without it such a line is marked thin and never called value.
    my_books       restrict the price you can take to these book keys (the fair
        price still uses every book).
    Returns (rows, skip_reason). Rows are unsorted and unstaked: pass the whole
    slate to stake_plan().
    """
    start = _parse_ts(event.get("commence_time"))
    now = now if now is not None else dt.datetime.now(dt.timezone.utc).timestamp()
    if start is not None and start <= now:
        return [], "in play"                                # pre-match prices only
    method = method or DEVIG_BY_SPORT.get(sport, "shin")
    groups = collect(event, markets)
    all_ts = [q["ts"] for g in groups.values() for q in g.values() if q["ts"]]
    ref_ts = max(all_ts) if all_ts else None                # the freshest quote in the payload
    fairs = {}
    for key, quotes in groups.items():
        fair = fair_price(quotes, method=method, n_outcomes=n_outcomes(key[0]) if n_outcomes else None,
                          ref_ts=ref_ts, policy=policy)
        if fair is not None:
            fairs[key] = fair
    if line_prob is not None:
        _carry_lines(fairs, event.get("home_team"), line_prob)
    rows = []
    for (mkey, line, subject), fair in fairs.items():
        takeable = {b: q for b, q in fair["usable"].items() if my_books is None or b in my_books}
        if not takeable:
            continue
        has_sharp = fair["n_sharp"] > 0
        w = market_weight.get(mkey, market_weight.get("*", 1.0)) if isinstance(market_weight, dict) else market_weight
        for name, p_mkt in fair["p"].items():
            ranked = sorted(((q["prices"][name], b) for b, q in takeable.items()), reverse=True)
            odds, book = ranked[0]
            point = takeable[book]["points"].get(name)
            others = [1 / q["prices"][name] for b, q in fair["usable"].items() if b != book]
            # distance from the pack needs a pack: with one other book it is only two books disagreeing
            gap_pts = (float(np.median(others)) - 1 / odds) * 100 if len(others) >= 2 else 0.0
            mp = model_prob(mkey, line, subject, name, point) if model_prob else None
            p_push = 0.0
            if isinstance(mp, tuple):                       # whole-number line: (win, push)
                p_win, p_push = mp
                mp = p_win / (1 - p_push) if p_push < 1 else None
            p_blend = p_mkt if mp is None else w * p_mkt + (1 - w) * mp
            edge_mkt = (p_mkt * odds - 1) * 100
            edge_mod = None if mp is None else (mp * odds - 1) * 100
            edge = (p_blend * odds - 1) * 100
            bar = min_edge_pct(odds, has_sharp, policy)
            flags, notes = [], []
            if not fair["enough"]:
                flags.append("thin")
                notes.append(f"Only {fair['n_books']} book{'s' if fair['n_books'] != 1 else ''} "
                             f"price{'s' if fair['n_books'] == 1 else ''} this line, too few for a fair price")
            if fair["line_from"] is not None:
                flags.append("line_shift")
                main = f"home side {fair['line_from']:+g}" if mkey.startswith("spreads") and subject is None else f"{fair['line_from']:g}"
                notes.append(f"Few books hang this line: the fair price is the market's main line ({main}) "
                             "carried across with the sport's own score distribution")
            if gap_pts > policy["error_pts"]:
                flags.append("price_error")
                notes.append(f"Price sits {gap_pts:.1f} points away from the other books: treated as a mistake "
                             "or a different market, not as value")
            elif gap_pts > policy["check_pts"] or edge_mkt > policy["check_edge_pct"]:
                flags.append("check_price")
                notes.append((f"Price sits {gap_pts:.1f} points away from the other books. "
                              if gap_pts > policy["check_pts"] else "An edge this large is rare. ")
                             + "Check the line, the rules and that it is still on offer before betting")
            if bar is None:
                flags.append("long_odds")
                notes.append(f"Longer than {policy['max_odds'] if has_sharp else policy['max_odds_no_sharp']:g}"
                             + ("" if has_sharp else " with no sharp book in the market") + ": not graded")
            if not has_sharp:
                flags.append("no_sharp")
                notes.append("No sharp book prices this line, so the fair price is the plain median and the bar is higher")
            if point is not None and _is_whole(point):
                flags.append("push")
                notes.append("Whole-number line: a tie returns the stake")
            value = bool(bar is not None and edge >= bar and fair["enough"] and "price_error" not in flags)
            grade = None
            if value:
                market_sees_it = edge_mkt >= bar
                if market_sees_it and edge_mod is not None and edge_mod >= bar:
                    grade = "A"                             # the market and the model each clear the bar on their own
                elif market_sees_it and (edge_mod is None or edge_mod >= 0):
                    grade = "B"                             # the market sees it; the model is absent or not against
                else:
                    grade = "C"                             # only the model sees it, or the two disagree
            n = fair["n_books"]
            head = [(f"Best price {odds:.2f} beats the market's fair price {1 / p_mkt:.2f} ({n} book{'s' if n != 1 else ''}) by {edge_mkt:.1f}%")
                    if edge_mkt >= 0 else
                    (f"Best price {odds:.2f} is {-edge_mkt:.1f}% short of the market's fair price {1 / p_mkt:.2f} ({n} book{'s' if n != 1 else ''})")]
            if edge_mod is not None:
                head.append(f"Model makes it {mp * 100:.1f}% against the market's {p_mkt * 100:.1f}%"
                            + (": it agrees" if edge_mod >= 0 else ": it disagrees at this price"))
            kelly = kelly_fraction(p_blend, odds)
            play_to = playable_to(p_blend, has_sharp, policy)
            rows.append({
                # fields the clients already render
                "market": mkey, "outcome": label(mkey, line, subject, name, point),
                "match": f"{event.get('home_team')} vs {event.get('away_team')}",
                "odds": round(odds, 3), "book": takeable[book]["title"],
                "at_hardrock": book.startswith("hardrockbet"),
                "p_market": round(p_mkt, 4), "p_model": None if mp is None else round(mp, 4),
                "p_blend": round(p_blend, 4), "edge_pct": round(edge, 2),
                "quarter_kelly_pct": round(kelly * 25, 2), "books": n, "value": value,
                # new fields
                "sport": sport, "event_id": event.get("id"), "commence": event.get("commence_time"),
                "line": point, "subject": subject, "selection": name, "book_key": book,
                "fair_odds": round(1 / p_blend, 3), "playable_to": play_to,
                "hold_pct": round(fair["hold_pct"], 2), "best_hold_pct": round(fair["best_hold_pct"], 2),
                "n_books": n, "n_sharp": fair["n_sharp"],
                "price_vs_fair_pct": round(edge_mkt, 2),
                "model_edge_pct": None if edge_mod is None else round(edge_mod, 2),
                "min_edge_pct": None if bar is None else round(bar, 2),
                "ev_per_100": round(edge * (1 - p_push), 2),
                "next_best": ({"odds": round(ranked[1][0], 3), "book": takeable[ranked[1][1]]["title"]}
                              if len(ranked) > 1 else None),
                "price_gap_pts": round(gap_pts, 2), "grade": grade, "flags": flags, "reasons": head + notes,
                "stake_pct": 0.0,
            })
    if not rows:
        return [], "no gradeable markets"
    return rows, None


def stake_plan(rows: list[dict], policy: dict = POLICY) -> list[dict]:
    """Stakes for one slate, as % of bankroll, written into each row's stake_pct.

    1. fractional Kelly on the blended probability, capped per bet
    2. correlated picks are counted once: of the picks on one game about the
       same subject (the game itself, or one player) only the strongest is
       staked, and all stakes on one game together stay inside the per-bet cap
    3. all stakes on one calendar day (UTC) are scaled down together when they
       exceed the daily cap
    Only rows flagged value are staked. Returns the rows sorted best first.
    """
    cap, frac = policy["max_stake_pct"], policy["kelly_fraction"]
    for r in rows:
        r["stake_pct"] = 0.0
    used: dict = {}
    staked: set = set()
    picks = sorted((r for r in rows if r["value"]), key=lambda r: -r["edge_pct"])
    for r in picks:
        want = min(r["quarter_kelly_pct"] / 25 * frac * 100, cap)
        group = (r["event_id"], r["subject"])
        if group in staked:
            got = 0.0
            r["reasons"].append("Same game as a stronger pick: one stake between them")
        else:
            got = max(0.0, min(want, cap - used.get(r["event_id"], 0.0)))
            if got < want - 1e-12:
                r["reasons"].append("Stake trimmed: this game already carries other picks")
            staked.add(group)
        if got < want - 1e-12 and "same_game" not in r["flags"]:
            r["flags"].append("same_game")
        used[r["event_id"]] = used.get(r["event_id"], 0.0) + got
        r["stake_pct"] = got
    by_day: dict = {}
    for r in picks:
        by_day.setdefault((r["commence"] or "")[:10], []).append(r)
    for day_rows in by_day.values():
        total = sum(r["stake_pct"] for r in day_rows)
        if total > policy["max_day_pct"]:
            k = policy["max_day_pct"] / total
            for r in day_rows:
                if r["stake_pct"] > 0:
                    r["stake_pct"] *= k
                    r["reasons"].append("Stake scaled down to keep the day inside the exposure cap")
    for r in rows:
        r["stake_pct"] = round(r["stake_pct"], 2)
    grade_rank = {"A": 0, "B": 1, "C": 2, None: 3}
    return sorted(rows, key=lambda r: (not r["value"], grade_rank[r["grade"]], -r["edge_pct"]))


def grade_events(events: list[dict], **kw) -> dict:
    """A whole scan: grade every event, stake the slate, return the response body."""
    policy = kw.get("policy", POLICY)
    rows, skipped = [], []
    for ev in events:
        got, why = grade_event(ev, **kw)
        rows.extend(got)
        if why:
            skipped.append(f"{ev.get('home_team')} vs {ev.get('away_team')} ({why})")
    rows = stake_plan(rows, policy)
    books = {b.get("key") for ev in events for b in ev.get("bookmakers", [])}
    return {"bets": [r for r in rows if r["value"]], "all_evaluated": len(rows), "fixtures": len(events),
            "n_books": len(books), "n_sharp_books": len(books & SHARP_BOOKS), "skipped": skipped, "rows": rows,
            "exposure_pct": round(sum(r["stake_pct"] for r in rows), 2)}


# --------------------------------------------------------------------------- closing line value
def clv(odds_taken: float, p_close: float) -> dict:
    """Closing line value of one bet against the margin-free closing probability
    of the same side at the same line.

    clv_pct       odds_taken * p_close - 1, which is odds_taken / fair closing
                  odds - 1: the expected return of the bet if the closing fair
                  price is the truth (price terms)
    clv_prob_pts  p_close - 1 / odds_taken: how many points of probability the
                  close moved past your break-even (probability terms)
    """
    return {"clv_pct": round((odds_taken * p_close - 1) * 100, 2),
            "clv_prob_pts": round((p_close - 1 / odds_taken) * 100, 2),
            "beat_close": odds_taken * p_close > 1}


def clv_at_line(odds_taken: float, line_taken: float, p_close: float, line_close: float, prob,
                is_ref: bool = True) -> dict | None:
    """CLV when the line itself moved between the bet and the close: the closing
    fair probability is carried to the line that was bet with shift_line and the
    sport's distribution `prob(mu, line)`. Lines are the reference side's (the
    home handicap, or the total); is_ref says whether the bet was on that side
    (home, Over) or on the other one (away, Under)."""
    p0 = p_close if is_ref else 1 - p_close
    p1 = shift_line(p0, line_close, line_taken, prob)
    return None if p1 is None else clv(odds_taken, p1 if is_ref else 1 - p1)


def reprice_line(p_close: float, line_close: float, line_taken: float, sd: float, kind: str) -> float:
    """A plain-normal stand-in for clv_at_line when no fitted distribution is at
    hand: the closing fair probability moved to the line you actually bet. Normal model for the margin
    (kind "spread": the probability your side covers, lines are your side's
    handicap) or the total (kind "over" / "under"). sd is the sport model's
    fitted standard deviation; the engine has no default for it. Coarse around
    the key numbers of American football (3 and 7): a sport module that has a
    fitted margin distribution should use that instead."""
    n = NormalDist()
    z = n.inv_cdf(min(max(p_close, 1e-6), 1 - 1e-6))
    if kind == "spread":                                    # P(margin + line > 0)
        return n.cdf(z + (line_taken - line_close) / sd)
    if kind == "over":                                      # P(total > line)
        return n.cdf(z - (line_taken - line_close) / sd)
    if kind == "under":
        return n.cdf(z + (line_taken - line_close) / sd)
    raise ValueError(kind)


def _num(x) -> float | None:
    try:
        return float(str(x).replace("o", "").replace("u", "").replace("EVEN", "100"))
    except (TypeError, ValueError):
        return None


def espn_close(item: dict, method: str = "multiplicative") -> dict:
    """Margin-free closing probabilities from one item of ESPN's free odds
    resource for a finished game:
      sports.core.api.espn.com/v2/sports/{sport}/leagues/{league}/events/{id}/competitions/{id}/odds
    The item carries one book's open, close and current numbers. American
    prices are read (the decimal copies are rounded to two places). Returns what
    could be read:
      {"provider", "moneyline": {"home": p, "away": p},
       "spread": {"home_line", "home": p, "away": p},
       "total": {"line", "over": p, "under": p}}
    """
    out = {"provider": (item.get("provider") or {}).get("name")}
    h, a = item.get("homeTeamOdds") or {}, item.get("awayTeamOdds") or {}

    def price(node, key, phase="close"):
        v = _num((((node.get(phase) or {}).get(key)) or {}).get("american"))
        return american_to_decimal(v) if v else None
    mh, ma = price(h, "moneyLine"), price(a, "moneyLine")
    if mh and ma:
        p = devig([mh, ma], method)
        out["moneyline"] = {"home": p[0], "away": p[1]}
    sh, sa = price(h, "spread"), price(a, "spread")
    home_line = _num((((h.get("close") or {}).get("pointSpread")) or {}).get("american"))
    if sh and sa and home_line is not None:
        p = devig([sh, sa], method)
        out["spread"] = {"home_line": home_line, "home": p[0], "away": p[1]}
    over, under = price(item, "over"), price(item, "under")
    tline = _num((((item.get("close") or {}).get("total")) or {}).get("american"))
    if over and under and tline is not None:
        p = devig([over, under], method)
        out["total"] = {"line": tline, "over": p[0], "under": p[1]}
    return out


# --------------------------------------------------------------------------- credits and caching
def scan_cost(n_markets: int, n_regions: int = 0, n_bookmakers: int = 0) -> int:
    """Credits one odds call costs (The Odds API v4 guide): markets x regions,
    where a `bookmakers` list counts as one region per ten books or part of ten."""
    regions = math.ceil(n_bookmakers / 10) if n_bookmakers else n_regions
    return n_markets * regions


def scan_fresh(fetched_at: float, first_start: float | None, now: float, policy: dict = POLICY) -> bool:
    """May the stored scan of a sport still be served without paying again?

    first_start is the earliest start time among the events of the stored
    payload that had not begun when it was fetched. A scan is served for 12
    hours (24 when nothing started within a day of it), and one more look is
    allowed in the last 3 hours before that first start, when prices move most.
    Under constant traffic that settles at two paid scans a day for a sport
    with a nightly slate (three on the first day). A budget policy, tuned to a
    500-credit month."""
    age = now - fetched_at
    far = first_start is None or first_start - fetched_at >= 24 * 3600
    if age >= (policy["scan_ttl_far_s"] if far else policy["scan_ttl_s"]):
        return False
    if first_start is not None and fetched_at < first_start - policy["late_look_s"] <= now:
        return False                                        # taken before the final window, and we are now inside it
    return True


def budget_ok(remaining: int, cost: int, today: dt.date, keep_back: int = 0, policy: dict = POLICY) -> bool:
    """May a paid call of `cost` credits be made now? Yes when, after paying it,
    enough is left to give every later day of the month its reserve. Credits
    reset on the first of the month, and `remaining` is the provider's own count
    (the x-requests-remaining header, which the free /v4/sports call also
    returns), so this needs no stored state and survives a restart. Unused
    credits carry over to later days. keep_back holds extra credits away from
    optional calls such as player props, so they can never starve a slate scan."""
    first_next = (today.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    days_after_today = (first_next - today).days - 1
    return remaining - cost >= policy["reserve_per_day"] * days_after_today + keep_back


def first_start(events: list[dict], now: float) -> float | None:
    """Earliest start among the events that have not begun."""
    ts = [t for t in (_parse_ts(e.get("commence_time")) for e in events) if t is not None and t > now]
    return min(ts) if ts else None


class SharedScan:
    """One paid scan per sport and market set, shared by every visitor.

    fetch(key) -> (events, remaining_credits) does the paid call. get() never
    raises for budget reasons: it returns the last payload with its age, or
    None with a reason. In production the entry is also written through to the
    durable key/value table (the Supabase table the app already uses, with the
    local file as fallback) so that a restart does not cost a second scan.
    """

    def __init__(self, fetch, clock=time.time, policy: dict = POLICY):
        self.fetch, self.clock, self.policy = fetch, clock, policy
        self.store: dict = {}                               # key -> (fetched_at, first_start, events)
        self.paid_calls = 0

    def get(self, key, *, cost: int, remaining: int | None, today: dt.date, keep_back: int = 0) -> dict:
        now = self.clock()
        hit = self.store.get(key)
        if hit and scan_fresh(hit[0], hit[1], now, self.policy):
            return {"events": hit[2], "cached": True, "cache_age_s": int(now - hit[0]), "error": None}
        if remaining is not None and not budget_ok(remaining, cost, today, keep_back, self.policy):
            return {"events": hit[2] if hit else None, "cached": bool(hit),
                    "cache_age_s": int(now - hit[0]) if hit else None, "error": "budget"}
        events, _left = self.fetch(key)
        self.paid_calls += 1
        self.store[key] = (now, first_start(events, now), events)
        return {"events": events, "cached": False, "cache_age_s": 0, "error": None}


# =========================================================================== TEST FIXTURE
# Everything below this line is test data and reporting. The prices are
# synthetic. They are shaped exactly like The Odds API v4 responses
# (oddsFormat=decimal) and are never to be shown to a user.
FIXTURE_NOW = "2026-12-10T12:00:00Z"


def _book(key, title, markets, last="2026-12-10T11:59:20Z"):
    return {"key": key, "title": title,
            "markets": [{"key": mk, "last_update": lu or last, "outcomes": oc} for mk, oc, lu in markets]}


def _two(a, pa, b, pb, point_a=None, point_b=None, desc=None):
    out = []
    for n, p, pt in ((a, pa, point_a), (b, pb, point_b)):
        o = {"name": n, "price": p}
        if desc:
            o["description"] = desc
        if pt is not None:
            o["point"] = pt
        out.append(o)
    return out


def fixture() -> list[dict]:
    """TEST FIXTURE. Five synthetic events:
      1. an NFL game from thirteen books: one stale book, one total priced like
         a mistake, two books on a different spread (a whole number) and two on
         a different total, an exchange with a lay market
      2. a soccer match with a three-way moneyline, one book missing the draw
      3. a tennis match with a heavy favourite and a price longer than 10
      4. NBA player props from the per-event endpoint: no sharp book, a pick'em
         site, a book on a different line, a one-sided market and a line only
         two books quote
      5. a game that has already started
    """
    KC, CIN = "Kansas City Chiefs", "Cincinnati Bengals"
    old = "2026-12-10T11:14:00Z"                            # 45 minutes behind the others

    def nfl(key, title, ml_kc, ml_cin, sp, tot, last=None):
        line, p_kc, p_cin = sp
        tl, p_o, p_u = tot
        return _book(key, title, [
            ("h2h", _two(KC, ml_kc, CIN, ml_cin), last),
            ("spreads", _two(KC, p_kc, CIN, p_cin, line, -line), last),
            ("totals", _two("Over", p_o, "Under", p_u, tl, tl), last)])
    nfl_event = {
        "id": "fx0001nfl", "sport_key": "americanfootball_nfl", "sport_title": "NFL",
        "commence_time": "2026-12-13T18:00:00Z", "home_team": CIN, "away_team": KC,
        "bookmakers": [
            nfl("pinnacle", "Pinnacle", 1.699, 2.260, (-2.5, 1.925, 1.990), (46.5, 1.952, 1.943)),
            nfl("draftkings", "DraftKings", 1.69, 2.22, (-2.5, 1.91, 1.91), (46.5, 1.87, 1.95)),
            nfl("fanduel", "FanDuel", 1.68, 2.24, (-2.5, 1.93, 1.89), (46.5, 1.91, 1.91)),
            nfl("betmgm", "BetMGM", 1.67, 2.25, (-2.5, 1.91, 1.91), (47.0, 1.91, 1.91)),
            nfl("betrivers", "BetRivers", 1.69, 2.20, (-3.0, 2.00, 1.83), (46.5, 1.89, 1.93)),
            nfl("espnbet", "theScore Bet", 1.71, 2.20, (-2.5, 1.95, 1.87), (46.5, 1.91, 1.91)),
            nfl("hardrockbet", "Hard Rock Bet", 1.59, 2.45, (-2.5, 1.91, 1.91), (46.5, 1.91, 1.91)),
            # the market is Chiefs -2.5; this book still hangs -3 and pays even money on the Bengals +3
            nfl("bovada", "Bovada", 1.67, 2.25, (-3.0, 1.83, 2.00), (47.0, 1.95, 1.87)),
            nfl("betonlineag", "BetOnline.ag", 1.71, 2.23, (-2.5, 1.926, 1.926), (46.5, 1.926, 1.926)),
            nfl("lowvig", "LowVig.ag", 1.72, 2.25, (-2.5, 1.952, 1.952), (46.5, 1.952, 1.952)),
            # a book that stopped updating before the line moved: its old Chiefs price would look like value
            nfl("betus", "BetUS", 1.87, 1.95, (-1.5, 1.91, 1.91), (46.5, 1.91, 1.91), last=old),
            # a total priced like a mistake, or under a different rule
            _book("mybookieag", "MyBookie.ag", [("h2h", _two(KC, 1.68, CIN, 2.20), None),
                                                ("totals", _two("Over", 2.45, "Under", 1.55, 46.5, 46.5), None)]),
            _book("novig", "Novig", [("h2h", _two(KC, 1.74, CIN, 2.32), None),
                                     ("h2h_lay", _two(KC, 1.76, CIN, 2.36), None)]),
        ]}
    FUL, BRE = "Fulham", "Brentford"

    def soc(key, title, h, d, a, o, u):
        return _book(key, title, [
            ("h2h", [{"name": FUL, "price": h}, {"name": BRE, "price": a}, {"name": "Draw", "price": d}], None),
            ("totals", _two("Over", o, "Under", u, 2.5, 2.5), None)])
    soccer_event = {
        "id": "fx0002epl", "sport_key": "soccer_epl", "sport_title": "EPL",
        "commence_time": "2026-12-12T15:00:00Z", "home_team": FUL, "away_team": BRE,
        "bookmakers": [
            soc("pinnacle", "Pinnacle", 2.45, 3.40, 3.05, 1.98, 1.90),
            soc("draftkings", "DraftKings", 2.40, 3.30, 2.95, 1.95, 1.87),
            soc("fanduel", "FanDuel", 2.35, 3.40, 3.00, 1.91, 1.91),
            soc("betmgm", "BetMGM", 2.40, 3.25, 2.90, 1.95, 1.85),
            soc("betrivers", "BetRivers", 2.38, 3.35, 3.00, 1.93, 1.88),
            soc("hardrockbet", "Hard Rock Bet", 2.45, 3.30, 2.90, 2.00, 1.83),
            soc("bovada", "Bovada", 2.40, 3.30, 3.25, 1.95, 1.87),
            _book("espnbet", "theScore Bet", [("h2h", _two(FUL, 2.30, BRE, 2.95), None)]),   # no draw quoted
        ]}
    SIN, BUB = "Jannik Sinner", "Alexander Bublik"
    tennis_event = {
        "id": "fx0003atp", "sport_key": "tennis_atp_aus_open_singles", "sport_title": "ATP Australian Open",
        "commence_time": "2026-12-11T03:00:00Z", "home_team": SIN, "away_team": BUB,
        "bookmakers": [_book(k, t, [("h2h", _two(SIN, f, BUB, d), None)]) for k, t, f, d in (
            ("pinnacle", "Pinnacle", 1.083, 9.10), ("draftkings", "DraftKings", 1.07, 8.00),
            ("fanduel", "FanDuel", 1.08, 7.50), ("betmgm", "BetMGM", 1.07, 8.50),
            ("betrivers", "BetRivers", 1.08, 8.00), ("bovada", "Bovada", 1.06, 9.50),
            ("mybookieag", "MyBookie.ag", 1.05, 11.00))]}
    BRU, BALL, HART = "Jalen Brunson", "LaMelo Ball", "Josh Hart"

    def props(key, title, bru, ball, bru_line=26.5, hart=None):
        mk = [("player_points", _two("Over", bru[0], "Under", bru[1], bru_line, bru_line, BRU), None),
              ("player_assists", _two("Over", ball[0], "Under", ball[1], 7.5, 7.5, BALL), None)]
        if hart:
            mk.append(("player_rebounds", _two("Over", hart[0], "Under", hart[1], 8.5, 8.5, HART), None))
        return _book(key, title, mk)
    props_event = {
        "id": "fx0004nba", "sport_key": "basketball_nba", "sport_title": "NBA",
        "commence_time": "2026-12-11T00:10:00Z", "home_team": "Charlotte Hornets", "away_team": "New York Knicks",
        "bookmakers": [
            props("draftkings", "DraftKings", (1.87, 1.95), (2.10, 1.74), hart=(1.80, 2.00)),
            props("fanduel", "FanDuel", (1.91, 1.91), (2.02, 1.80), hart=(2.25, 1.65)),     # two books only: thin
            props("betmgm", "BetMGM", (1.87, 1.87), (2.00, 1.80)),
            props("betrivers", "BetRivers", (1.89, 1.91), (2.30, 1.62)),
            props("hardrockbet", "Hard Rock Bet", (2.05, 1.80), (2.05, 1.77)),
            props("bovada", "Bovada", (1.80, 2.00), (2.05, 1.75), bru_line=27.5),          # a different line
            props("prizepicks", "PrizePicks", (1.87, 1.87), (1.87, 1.87)),                 # pick'em site: ignored
            _book("espnbet", "theScore Bet", [("player_double_double",
                                               [{"name": "Yes", "description": BALL, "price": 2.60}], None)]),
        ]}
    live_event = {
        "id": "fx0005live", "sport_key": "basketball_nba", "sport_title": "NBA",
        "commence_time": "2026-12-10T00:10:00Z", "home_team": "Orlando Magic", "away_team": "Chicago Bulls",
        "bookmakers": [_book("draftkings", "DraftKings", [("h2h", _two("Orlando Magic", 1.15, "Chicago Bulls", 5.50), None)])]}
    return [nfl_event, soccer_event, tennis_event, props_event, live_event]


FIXTURE_SPORT = {"americanfootball_nfl": "nfl", "americanfootball_ncaaf": "cfb", "basketball_nba": "nba"}


def sport_of(event: dict) -> str:
    k = event.get("sport_key", "")
    return FIXTURE_SPORT.get(k) or ("soccer" if k.startswith("soccer") else "tennis" if k.startswith("tennis") else "other")


FIXTURE_SD = {"spreads": 13.2, "totals": 13.6}              # TEST FIXTURE: made-up spreads of the margin and the total


def fixture_line_prob(market, subject, mu, line):
    """TEST FIXTURE: stands in for a sport's fitted distribution. Scores are
    whole numbers, so the normal curve is cut into integer steps and a tie on a
    whole-number line is a push. A real sport module passes its own fitted
    distribution (with key numbers) instead."""
    sd = FIXTURE_SD.get(market)
    if sd is None or subject is not None:
        return None
    n = NormalDist()
    if market == "spreads":                                 # home side wins when margin + line > 0
        t = -float(line)
        if _is_whole(t):
            push = n.cdf((t + .5 - mu) / sd) - n.cdf((t - .5 - mu) / sd)
            return (1 - n.cdf((t + .5 - mu) / sd)) / (1 - push)
        return 1 - n.cdf((t - mu) / sd)
    t = float(line)                                         # Over wins when total > line
    if _is_whole(t):
        push = n.cdf((t + .5 - mu) / sd) - n.cdf((t - .5 - mu) / sd)
        return (1 - n.cdf((t + .5 - mu) / sd)) / (1 - push)
    return 1 - n.cdf((t - mu) / sd)


def fixture_model(market, line, subject, name, point):
    """TEST FIXTURE: stands in for a sport model on the NFL game only. Margin
    is Chiefs by 1.6 with sd 13.2, total 45.9 with sd 13.6 (made-up numbers)."""
    n = NormalDist()
    mu, sd, tot, sd_t = 1.6, FIXTURE_SD["spreads"], 45.9, FIXTURE_SD["totals"]      # Chiefs margin, total
    if subject is not None or name in ("Yes", "No", "Draw"):
        return None
    if market == "h2h":
        p = 1 - n.cdf((0 - mu) / sd)
        return {"Kansas City Chiefs": p, "Cincinnati Bengals": 1 - p}.get(name)
    if market == "spreads" and point is not None:
        side = 1 if name == "Kansas City Chiefs" else -1 if name == "Cincinnati Bengals" else 0
        if not side:
            return None
        m, pt = side * mu, float(point)                     # this side's expected margin
        if _is_whole(pt):
            push = n.cdf((-pt + .5 - m) / sd) - n.cdf((-pt - .5 - m) / sd)
            return 1 - n.cdf((-pt + .5 - m) / sd), push
        return 1 - n.cdf((-pt - m) / sd)
    if market == "totals" and point is not None and name in ("Over", "Under"):
        pt = float(point)
        if _is_whole(pt):
            push = n.cdf((pt + .5 - tot) / sd_t) - n.cdf((pt - .5 - tot) / sd_t)
            over = 1 - n.cdf((pt + .5 - tot) / sd_t)
            return (over, push) if name == "Over" else (1 - over - push, push)
        over = 1 - n.cdf((pt - tot) / sd_t)
        return over if name == "Over" else 1 - over
    return None


# --------------------------------------------------------------------------- self-checks
def self_check() -> None:
    # odds helpers
    assert abs(american_to_decimal(-110) - 1.9090909) < 1e-6 and abs(american_to_decimal(150) - 2.5) < 1e-12
    assert decimal_to_american(2.5) == 150 and decimal_to_american(1.9090909) == -110
    assert abs(hold_pct([american_to_decimal(-110)] * 2) - 4.5454545) < 1e-6
    # every de-vig method returns a distribution and keeps the order of the outcomes
    rng = np.random.default_rng(1)
    for n in (2, 3, 6):
        p = rng.dirichlet(np.ones(n) * 2, size=400)
        q = p * (1 + rng.uniform(0.01, 0.12, size=(400, 1)))
        q = q[q.max(axis=1) < 0.99]                        # a real price is longer than 1.01
        for m in DEVIG_METHODS:
            d = devig_matrix(q, m)
            assert np.allclose(d.sum(axis=1), 1, atol=1e-9), m
            assert (d > 0).all() and (np.argsort(d, axis=1) == np.argsort(q, axis=1)).all(), m
    # Shin is the additive method on two outcomes
    q2 = 1 / np.array([[1.25, 4.2], [1.91, 1.91], [1.05, 11.0]])
    assert np.abs(devig_matrix(q2, "shin") - devig_matrix(q2, "additive")).max() < 1e-9
    # power and Shin solve their own equations
    q3 = 1 / np.array([[2.4, 3.3, 2.95]])
    k = math.log(devig_matrix(q3, "power")[0, 0]) / math.log(q3[0, 0])
    assert abs((q3 ** k).sum() - 1) < 1e-9
    B = q3.sum()
    ps = devig_matrix(q3, "shin")[0]
    z = [(qi * qi - B * pi * pi) / (B * pi * (1 - pi)) for pi, qi in zip(ps, q3[0])]     # Shin's z, recovered from each outcome
    assert max(z) - min(z) < 1e-8 and 0 < z[0] < 0.1
    # a book with no margin is returned as it is by every method
    fairq = np.array([[0.5, 0.3, 0.2]])
    for m in DEVIG_METHODS:
        assert np.allclose(devig_matrix(fairq, m), fairq)
    # longshots: power takes more off the outsider than Shin, and Shin more than the proportional method
    fav_dog = 1 / np.array([1.07, 8.0])
    assert devig_matrix(fav_dog, "power")[1] < devig_matrix(fav_dog, "shin")[1] < devig_matrix(fav_dog, "multiplicative")[1]
    # weighted median: the sharp book stands unless every other book is on one side of it
    w = book_weights(["pinnacle", "a", "b", "c", "d"])
    assert abs(w["pinnacle"] / sum(w.values()) - POLICY["sharp_share"]) < 1e-12
    assert weighted_median([.50, .47, .48, .52, .53], [w[b] for b in ("pinnacle", "a", "b", "c", "d")]) == .50
    assert weighted_median([.50, .51, .52, .53, .54], [w[b] for b in ("pinnacle", "a", "b", "c", "d")]) == .51
    assert weighted_median([.4, .5, .6], [1, 1, 1]) == .5 and weighted_median([.4, .5], [1, 1]) == .45
    assert set(book_weights(["a", "b", "c"]).values()) == {1.0}                          # no sharp book: plain median
    # the bar: 2% at short prices, one point of probability beyond that, nothing above the limit
    assert min_edge_pct(1.5) == 2.0 and min_edge_pct(4.0) == 4.0 and min_edge_pct(10.5) is None
    assert min_edge_pct(4.0, has_sharp=False) == 6.0 and min_edge_pct(6.0, has_sharp=False) is None
    pt = playable_to(0.5)
    assert pt is not None and 0.5 * pt - 1 >= 0.02 - 1e-9 and 0.5 - 1 / pt >= 0.01 - 1e-9 and 0.5 - 1 / (pt - 0.002) < 0.01
    # Kelly
    assert abs(kelly_fraction(0.55, 2.0) - 0.10) < 1e-12 and kelly_fraction(0.45, 2.0) == 0
    # closing line value: took 2.10, closed at a fair 2.00
    c = clv(2.10, 0.5)
    assert c == {"clv_pct": 5.0, "clv_prob_pts": 2.38, "beat_close": True}
    assert abs(reprice_line(0.5, -3.0, -2.5, 13.2, "spread") - NormalDist().cdf(0.5 / 13.2)) < 1e-12
    # a fair price carried to another line: same line gives the same number, and half a point is worth something
    lp = lambda mu, L: fixture_line_prob("spreads", None, mu, L)                         # noqa: E731
    assert abs(shift_line(0.47, 2.5, 2.5, lp) - 0.47) < 1e-9
    assert shift_line(0.47, 2.5, 3.0, lp) > shift_line(0.47, 2.5, 2.5, lp) > shift_line(0.47, 2.5, 1.5, lp)
    tp = lambda mu, L: fixture_line_prob("totals", None, mu, L)                          # noqa: E731
    assert shift_line(0.5, 46.5, 47.0, tp) < 0.5 < shift_line(0.5, 46.5, 45.5, tp)
    took_better = clv_at_line(2.0, 3.0, 0.5, 2.5, lp)                                    # took home +3 at evens, closed +2.5 at a fair 50%
    assert took_better["beat_close"] and clv_at_line(2.0, 2.5, 0.5, 2.5, lp)["clv_pct"] == clv(2.0, 0.5)["clv_pct"] == 0.0
    assert clv_at_line(2.0, -3.0, 0.5, -2.5, lp, is_ref=False)["beat_close"]             # away side: took +3, closed +2.5
    assert not clv_at_line(2.0, -2.0, 0.5, -2.5, lp, is_ref=False)["beat_close"]         # took +2, closed +2.5: a worse number
    # credits
    assert scan_cost(3, n_regions=2) == 6 and scan_cost(3, n_bookmakers=10) == 3 and scan_cost(2, n_bookmakers=11) == 4
    assert budget_ok(486, 3, dt.date(2026, 12, 10)) and not budget_ok(250, 3, dt.date(2026, 12, 10))
    assert budget_ok(3, 3, dt.date(2026, 12, 31)) and not budget_ok(2, 3, dt.date(2026, 12, 31))
    assert not budget_ok(486, 4, dt.date(2026, 12, 10), keep_back=231)                   # props may not eat the reserve
    # how long a scan is served
    H = 3600.0
    assert scan_fresh(0, 30 * H, 23 * H) and not scan_fresh(0, 30 * H, 24 * H)           # nothing within a day: 24 hours
    assert scan_fresh(0, 9 * H, 5.9 * H) and not scan_fresh(0, 9 * H, 6.1 * H)           # one more look in the last 3 hours
    assert scan_fresh(7 * H, 9 * H, 18.9 * H) and not scan_fresh(7 * H, 9 * H, 19.1 * H)  # taken inside them: 12 hours
    # one paid scan shared by many visitors
    clock = [1000.0]
    evs_stub = [{"commence_time": "2026-12-11T00:00:00Z"}]
    t0 = _parse_ts("2026-12-10T09:00:00Z")
    clock[0] = t0
    scan = SharedScan(lambda key: (evs_stub, 480), clock=lambda: clock[0])
    for _ in range(50):
        scan.get("nba", cost=3, remaining=486, today=dt.date(2026, 12, 10))
        clock[0] += 60
    assert scan.paid_calls == 1
    clock[0] = t0 + 12.5 * H                                                             # inside the last 3 hours
    assert scan.get("nba", cost=3, remaining=40, today=dt.date(2026, 12, 10))["error"] == "budget" and scan.paid_calls == 1
    assert scan.get("nba", cost=3, remaining=486, today=dt.date(2026, 12, 10))["cached"] is False and scan.paid_calls == 2
    clock[0] += 2 * H
    assert scan.get("nba", cost=3, remaining=486, today=dt.date(2026, 12, 10))["cached"] is True and scan.paid_calls == 2
    # constant traffic on a sport with a nightly slate: two paid scans a day once it has settled, three on the first day
    clock[0] = _parse_ts("2026-12-12T00:00:01Z")
    paid_at: list = []

    def nightly(key):
        paid_at.append(clock[0])
        nxt = (clock[0] // 86400 + 1) * 86400                                            # tonight's slate starts at midnight UTC
        return [{"commence_time": dt.datetime.fromtimestamp(nxt, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}], 480
    day = SharedScan(nightly, clock=lambda: clock[0])
    for _ in range(5 * 24 * 60):
        day.get("nba", cost=3, remaining=486, today=dt.date(2026, 12, 12))
        clock[0] += 60
    per_day = [sum(1 for t in paid_at if t // 86400 == d) for d in sorted({t // 86400 for t in paid_at})]
    assert per_day == [3, 2, 2, 2, 2], per_day

    # the fixture, graded
    now = _parse_ts(FIXTURE_NOW)
    evs = fixture()
    nfl, soccer, tennis, props, live = evs
    assert grade_event(live, sport="nba", now=now) == ([], "in play")
    groups = collect(nfl)
    assert ("spreads", 2.5, None) in groups and ("spreads", 3.0, None) in groups        # home line: never pooled
    assert "novig" not in groups[("h2h", None, None)] and all(k[0] != "h2h_lay" for k in groups)
    fair = fair_price(groups[("h2h", None, None)], method="multiplicative", ref_ts=_parse_ts("2026-12-10T11:59:20Z"))
    assert "betus" in fair["dropped"] and "betus" not in fair["usable"] and fair["n_sharp"] == 1
    assert "lowvig" in fair["usable"] and "lowvig" not in fair["books"] and "betonlineag" in fair["books"]   # one vote a family
    assert abs(sum(fair["p"].values()) - 1) < 1e-12
    rows, why = grade_event(nfl, sport="nfl", now=now)
    assert why is None
    by = {(r["market"], r["selection"], r["line"]): r for r in rows}
    cin = by[("h2h", "Cincinnati Bengals", None)]
    assert cin["value"] and cin["grade"] == "B" and cin["book"] == "Hard Rock Bet" and cin["at_hardrock"]
    assert cin["p_model"] is None and cin["edge_pct"] == cin["price_vs_fair_pct"] and cin["playable_to"] < cin["odds"]
    kc = by[("h2h", "Kansas City Chiefs", None)]
    assert kc["book"] != "BetUS" and not kc["value"]                                    # the stale 1.87 is not on offer
    over = by[("totals", "Over", 46.5)]
    assert over["odds"] == 2.45 and not over["value"] and "price_error" in over["flags"]
    assert "push" in by[("spreads", "Kansas City Chiefs", -3.0)]["flags"]
    # no distribution passed: a line two books hang is thin and never value, whatever the price
    plus3 = by[("spreads", "Cincinnati Bengals", 3.0)]
    assert "thin" in plus3["flags"] and not plus3["value"] and "thin" in by[("totals", "Over", 47.0)]["flags"]
    # with the sport's distribution the same line is priced from the market's main line, and Bengals +3 at evens is found
    rows_l, _ = grade_event(nfl, sport="nfl", now=now, line_prob=fixture_line_prob)
    by_l = {(r["market"], r["selection"], r["line"]): r for r in rows_l}
    plus3 = by_l[("spreads", "Cincinnati Bengals", 3.0)]
    main = by_l[("spreads", "Cincinnati Bengals", 2.5)]
    assert {"line_shift", "push"} <= set(plus3["flags"]) and "thin" not in plus3["flags"]
    assert plus3["p_market"] > main["p_market"] and plus3["n_books"] == main["n_books"] and plus3["book"] == "Bovada"
    assert plus3["value"] and plus3["grade"] == "B"
    assert abs(by_l[("spreads", "Kansas City Chiefs", -3.0)]["p_market"] + plus3["p_market"] - 1) < 2e-4
    assert by_l[("totals", "Over", 47.0)]["p_market"] < by_l[("totals", "Over", 46.5)]["p_market"]
    # with the model: the blend moves, and the grade follows the agreement
    rows_m, _ = grade_event(nfl, sport="nfl", now=now, model_prob=fixture_model, market_weight={"h2h": 0.75, "*": 0.9},
                            line_prob=fixture_line_prob)
    by_m = {(r["market"], r["selection"], r["line"]): r for r in rows_m}
    cin_m = by_m[("h2h", "Cincinnati Bengals", None)]
    assert abs(cin_m["p_blend"] - (0.75 * cin_m["p_market"] + 0.25 * cin_m["p_model"])) < 1e-4
    assert cin_m["grade"] == "A" and cin_m["model_edge_pct"] >= cin_m["min_edge_pct"] <= cin_m["price_vs_fair_pct"]
    sp_m = by_m[("spreads", "Cincinnati Bengals", 2.5)]
    assert abs(sp_m["p_blend"] - (0.9 * sp_m["p_market"] + 0.1 * sp_m["p_model"])) < 1e-4
    whole = by_m[("spreads", "Kansas City Chiefs", -3.0)]
    assert 0 < whole["p_model"] < 1 and abs(whole["ev_per_100"]) < abs(whole["edge_pct"])   # a push shrinks the EV
    # a model that disagrees turns a market edge into a C
    against = lambda market, line, subject, name, point: 0.30 if name == "Cincinnati Bengals" and market == "h2h" else None   # noqa: E731
    cin_c = next(r for r in grade_event(nfl, sport="nfl", now=now, model_prob=against, market_weight=0.95)[0]
                 if r["market"] == "h2h" and r["selection"] == "Cincinnati Bengals")
    assert cin_c["value"] and cin_c["grade"] == "C" and cin_c["model_edge_pct"] < 0
    # my_books: the fair price still uses every book, the price taken is from the user's own
    mine = {(r["market"], r["selection"], r["line"]): r for r in grade_event(nfl, sport="nfl", now=now, my_books={"draftkings", "fanduel"})[0]}
    assert mine[("h2h", "Cincinnati Bengals", None)]["book"] == "FanDuel" and mine[("h2h", "Cincinnati Bengals", None)]["p_market"] == cin["p_market"]
    # soccer: three outcomes, the book without a draw is dropped, probabilities sum to one
    rows_s, _ = grade_event(soccer, sport="soccer", now=now, n_outcomes=lambda m: 3 if m == "h2h" else 2)
    h2h = [r for r in rows_s if r["market"] == "h2h"]
    assert len(h2h) == 3 and abs(sum(r["p_market"] for r in h2h) - 1) < 2e-4 and all(r["books"] == 7 for r in h2h)
    # tennis: a price longer than 10 is not graded, whatever the edge looks like
    rows_t, _ = grade_event(tennis, sport="tennis", now=now)
    dog = next(r for r in rows_t if r["selection"] == "Alexander Bublik")
    assert dog["odds"] == 11.0 and "long_odds" in dog["flags"] and not dog["value"] and dog["min_edge_pct"] is None
    # props: per player and line, pick'em site ignored, no sharp book, one-sided market skipped
    rows_p, _ = grade_event(props, sport="nba", now=now)
    assert all("no_sharp" in r["flags"] for r in rows_p) and not any(r["book"] == "PrizePicks" for r in rows_p)
    assert not any(r["market"] == "player_double_double" for r in rows_p)
    assert {r["line"] for r in rows_p if r["subject"] == "Jalen Brunson"} == {26.5, 27.5}
    ball = next(r for r in rows_p if r["subject"] == "LaMelo Ball" and r["selection"] == "Over")
    assert ball["value"] and ball["grade"] == "B" and ball["book"] == "BetRivers" and "check_price" in ball["flags"]
    bru = next(r for r in rows_p if r["subject"] == "Jalen Brunson" and r["selection"] == "Over" and r["line"] == 26.5)
    assert bru["edge_pct"] > 0 and not bru["value"]                                     # positive, but inside the noise
    hart = next(r for r in rows_p if r["subject"] == "Josh Hart" and r["selection"] == "Over")
    assert hart["edge_pct"] > hart["min_edge_pct"] and "thin" in hart["flags"] and not hart["value"]   # two books are not a market
    # staking: one budget per game, and the daily cap scales everything on that day
    out = grade_events(evs, sport="nfl", now=now, line_prob=fixture_line_prob)          # sport only picks the de-vig here
    assert all(r["stake_pct"] <= POLICY["max_stake_pct"] + 1e-9 for r in out["rows"])
    per_game: dict = {}
    for r in out["rows"]:
        per_game[r["event_id"]] = per_game.get(r["event_id"], 0) + r["stake_pct"]
    assert max(per_game.values()) <= POLICY["max_stake_pct"] + 0.011
    assert sum(r["value"] for r in out["rows"] if r["event_id"] == "fx0001nfl") >= 2      # two picks on one game ...
    assert any("same_game" in r["flags"] for r in out["rows"])                           # ... share one stake budget
    tight = dict(POLICY, max_day_pct=0.5)
    capped = stake_plan([dict(r, reasons=list(r["reasons"]), flags=list(r["flags"])) for r in out["rows"]], tight)
    by_day: dict = {}
    for r in capped:
        by_day[r["commence"][:10]] = by_day.get(r["commence"][:10], 0) + r["stake_pct"]
    assert max(by_day.values()) <= 0.5 + 0.011
    # ESPN closing line (the shape of one item of the core odds resource; numbers made up)
    item = {"provider": {"name": "DraftKings"},
            "homeTeamOdds": {"close": {"pointSpread": {"american": "+6.5"}, "spread": {"american": "-104"}, "moneyLine": {"american": "+264"}}},
            "awayTeamOdds": {"close": {"pointSpread": {"american": "-6.5"}, "spread": {"american": "-116"}, "moneyLine": {"american": "-327"}}},
            "close": {"over": {"american": "-111"}, "under": {"american": "-108"}, "total": {"american": "54.5"}}}
    e = espn_close(item)
    assert e["spread"]["home_line"] == 6.5 and e["total"]["line"] == 54.5
    assert abs(e["moneyline"]["home"] + e["moneyline"]["away"] - 1) < 1e-12 and e["moneyline"]["away"] > 0.7


# --------------------------------------------------------------------------- report
def _events_from(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        j = json.load(f)
    data = j.get("data", j) if isinstance(j, dict) else j
    events = [data] if isinstance(data, dict) else list(data)
    american = any(abs(float(oc["price"])) >= 100 for ev in events for bk in ev.get("bookmakers", [])
                   for mkt in bk.get("markets", []) for oc in mkt.get("outcomes", []))
    return [decimal_event(ev) for ev in events] if american else events


def method_table(events: list[dict], picks: list[tuple]) -> None:
    """The four methods side by side on single book quotes: (event index, book, market, line, subject)."""
    print("  one book's quote under each method (fair probability %, outcomes in the order quoted):")
    for i, book, mkey, line, subject in picks:
        q = collect(events[i]).get((mkey, line, subject), {}).get(book)
        if not q:
            continue
        names, pr = list(q["prices"]), list(q["prices"].values())
        print(f"    {q['title']:<13} {mkey:<8} " + " / ".join(f"{n.split()[-1]} {p:g}" for n, p in zip(names, pr))
              + f"   hold {hold_pct(pr):.2f}%")
        for m in DEVIG_METHODS:
            print(f"      {m:<15} " + "  ".join(f"{100 * x:6.2f}" for x in devig(pr, m)))


def method_gaps(events: list[dict]) -> None:
    """How far apart the de-vig methods are on these prices, per book quote."""
    two, three = [], []
    for ev in events:
        for (_mk, _line, _subj), quotes in collect(ev).items():
            for q in quotes.values():
                pr = list(q["prices"].values())
                if len(pr) == 2 and booksum(pr) > 1:
                    two.append(sorted(1 / np.array(pr)))
                elif len(pr) == 3 and booksum(pr) > 1:
                    three.append(sorted(1 / np.array(pr)))
    for label, rows in (("two-way", two), ("three-way", three)):
        if not rows:
            continue
        q = np.array(rows)
        mult = devig_matrix(q, "multiplicative")
        print(f"  {label}: {len(q)} complete book quotes, median hold {np.median((1 - 1 / q.sum(axis=1)) * 100):.2f}%, "
              f"longest price implied {100 * q[:, 0].min():.1f}%, shortest {100 * q[:, -1].max():.1f}%")
        for m in ("additive", "power", "shin"):
            d = 100 * (devig_matrix(q, m) - mult)
            print(f"    {m:<9} against multiplicative, points of probability: outsider mean {d[:, 0].mean():+.2f} "
                  f"(largest {d[:, 0].min():+.2f}), favourite mean {d[:, -1].mean():+.2f} (largest {d[:, -1].max():+.2f}), "
                  f"largest on any outcome {np.abs(d).max():.2f}")
        d = 100 * np.abs(devig_matrix(q, "power") - devig_matrix(q, "shin"))
        fav = mult[:, -1]
        for lo, hi in ((0, .6), (.6, .75), (.75, 1.01)):
            sel = (fav >= lo) & (fav < hi)
            if sel.any():
                print(f"    favourite {100 * lo:.0f}-{min(100 * hi, 100):.0f}%: {int(sel.sum()):>4} quotes, power against multiplicative mean "
                      f"{100 * np.abs(devig_matrix(q[sel], 'power') - mult[sel]).max(axis=1).mean():.2f} points, "
                      f"power against Shin mean {d[sel].max(axis=1).mean():.2f}")


def _n_out(sport):
    return (lambda m: 3 if m == "h2h" else 2) if sport == "soccer" else None


def report(events: list[dict], title: str, now: float, model=None, weight=1.0, line_prob=None) -> None:
    print(f"\n=== {title}: {len(events)} events ===")
    print("de-vig methods on these prices")
    method_gaps(events)
    t0 = time.perf_counter()
    rows, skipped = [], []
    for ev in events:
        sport = sport_of(ev)
        got, why = grade_event(ev, sport=sport, now=now, model_prob=model if sport == "nfl" else None,
                               market_weight=weight if sport == "nfl" else 1.0, n_outcomes=_n_out(sport),
                               line_prob=line_prob if sport == "nfl" else None)
        rows.extend(got)
        if why:
            skipped.append(f"{ev.get('home_team')} vs {ev.get('away_team')}: {why}")
    rows = stake_plan(rows)
    ms = (time.perf_counter() - t0) * 1000
    flags: dict = {}
    for r in rows:
        for f in r["flags"]:
            flags[f] = flags.get(f, 0) + 1
    props_n = len({(r["event_id"], r["market"], r["line"], r["subject"]) for r in rows})
    quotes = sum(len(mk.get("outcomes", [])) for ev in events for bk in ev.get("bookmakers", []) for mk in bk.get("markets", []))
    print(f"graded {len(rows)} outcomes of {props_n} propositions ({quotes} prices in the payload) in {ms:.1f} ms; "
          f"value rows {sum(r['value'] for r in rows)}; grades {dict((g, sum(r['grade'] == g for r in rows)) for g in 'ABC')}; flags {flags}")
    if skipped:
        print("skipped:", "; ".join(skipped))
    holds = [r["hold_pct"] for r in rows]
    print(f"hold per proposition (median single book): median {np.median(holds):.2f}%, range {min(holds):.2f}% to {max(holds):.2f}%; "
          f"hold at the best prices: median {np.median([r['best_hold_pct'] for r in rows]):.2f}%")
    # how much the choice of method moves the fair price and the edge
    alt = {}
    for ev in events:
        for m in DEVIG_METHODS:
            got, _ = grade_event(ev, sport=sport_of(ev), now=now, method=m, n_outcomes=_n_out(sport_of(ev)))
            for r in got:
                alt.setdefault((r["event_id"], r["market"], r["line"], r["subject"], r["selection"]), {})[m] = r
    full = [v for v in alt.values() if len(v) == len(DEVIG_METHODS)]
    print("consensus fair probability and market-only edge against the multiplicative method, over every graded outcome:")
    for m in ("additive", "power", "shin"):
        dp = np.array([100 * (v[m]["p_market"] - v["multiplicative"]["p_market"]) for v in full])
        de = np.array([v[m]["price_vs_fair_pct"] - v["multiplicative"]["price_vs_fair_pct"] for v in full])
        print(f"  {m:<9} fair probability moves by mean {np.abs(dp).mean():.2f} points (largest {np.abs(dp).max():.2f}); "
              f"the edge moves by mean {np.abs(de).mean():.2f}% (largest {np.abs(de).max():.2f}%); "
              f"outcomes whose edge moves by more than 1%: {int((np.abs(de) > 1).sum())} of {len(de)}")
    print("  market-only value rows by method: " + ", ".join(f"{m} {sum(v[m]['value'] for v in full)}" for m in DEVIG_METHODS))
    print(f"{'grade':<5} {'match':<34} {'outcome':<30} {'odds':>6} {'book':<14} {'fair':>6} {'p_mkt':>6} {'p_mod':>6} {'edge%':>6} "
          f"{'mkt%':>6} {'bar%':>5} {'hold%':>5} {'n':>2} {'stake%':>6}  flags")
    shown = [r for r in rows if r["value"] or r["flags"] and r["price_vs_fair_pct"] > 0][:20]
    for r in shown:
        print(f"{r['grade'] or '-':<5} {r['match'][:33]:<34} {r['outcome'][:29]:<30} {r['odds']:>6.2f} {r['book'][:13]:<14} {r['fair_odds']:>6.2f} "
              f"{r['p_market']:>6.3f} {'' if r['p_model'] is None else format(r['p_model'], '.3f'):>6} {r['edge_pct']:>6.2f} "
              f"{r['price_vs_fair_pct']:>6.2f} {'' if r['min_edge_pct'] is None else format(r['min_edge_pct'], '.1f'):>5} {r['hold_pct']:>5.2f} "
              f"{r['n_books']:>2} {r['stake_pct']:>6.2f}  {','.join(r['flags'])}")
    print(f"total stake on the slate: {sum(r['stake_pct'] for r in rows):.2f}% of bankroll")


if __name__ == "__main__":
    self_check()
    print("self-checks passed")
    paths = sys.argv[1:]
    if not paths:
        now = _parse_ts(FIXTURE_NOW)
        report(fixture(), "TEST FIXTURE (synthetic prices), market only", now)
        method_table(fixture(), [(1, "pinnacle", "h2h", None, None), (1, "betmgm", "h2h", None, None),
                                 (2, "pinnacle", "h2h", None, None), (2, "mybookieag", "h2h", None, None),
                                 (0, "pinnacle", "h2h", None, None), (0, "draftkings", "spreads", 2.5, None),
                                 (3, "betrivers", "player_assists", 7.5, "LaMelo Ball")])
        report(fixture(), "TEST FIXTURE (synthetic prices), NFL game with a stand-in model at 25% weight and a stand-in distribution", now,
               model=fixture_model, weight=0.75, line_prob=fixture_line_prob)
        row = next(r for r in stake_plan(grade_event(fixture()[0], sport="nfl", now=now, model_prob=fixture_model,
                                                     market_weight=0.75, line_prob=fixture_line_prob)[0]) if r["value"])
        print("\none row as a client receives it:")
        print(json.dumps(row, indent=1))
        print("\ncredits per call (markets x regions; ten named books count as one region):")
        for name, nm, nr, nb in (("today: soccer sweep, h2h, regions us,us2, per competition (eleven are swept)", 1, 2, 0),
                                 ("today: NBA h2h,spreads,totals, regions us,us2", 3, 2, 0),
                                 ("today: one soccer match h2h,totals,btts,spreads, regions us,us2", 4, 2, 0),
                                 ("today: NBA props for one game, four markets, region us", 4, 1, 0),
                                 ("proposed: soccer league h2h,totals, ten named books", 2, 0, 10),
                                 ("proposed: NBA, NFL or college h2h,spreads,totals, ten named books", 3, 0, 10),
                                 ("proposed: tennis tournament h2h, ten named books", 1, 0, 10),
                                 ("proposed: NBA props for one game, four markets, ten named books", 4, 0, 10)):
            print(f"  {name}: {scan_cost(nm, nr, nb)}")
    for path in paths:
        evs = _events_from(path)
        first = min(_parse_ts(e["commence_time"]) for e in evs)
        report(evs, f"saved payload {path.rsplit('/', 1)[-1]}", first - 3600)   # an hour before the first start
