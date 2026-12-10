"""The market engine every sport prices through.

In the order a price is handled:
  collect()      bookmaker prices of one event grouped per proposition (same
                 market, same line, same player), with the guards a
                 professional applies before trusting a number
  devig()        remove one bookmaker's margin (proportional, additive, power
                 or Shin; power and Shin solved by bisection)
  fair_price()   sharpness-weighted consensus across books, the market hold,
                 and which books were dropped and why
  shift_line()   the market's fair price carried to another line through the
                 sport's own margin or total distribution
  grade_event()  best takeable price against the fair price (the market-only,
                 top-down edge), against the model, and against their blend,
                 with an A/B/C grade and plain reasons
  stake_plan()   fractional Kelly with a cap, one stake budget per game and a
                 daily exposure cap
  edges()        the Edge board of one league: a free schedule check, one paid
                 scan shared by every visitor, grading, staking

Evidence for every threshold: docs/research/market-engine.md.
"""
import datetime as dt
import json
import math
import os
import threading
import time
from pathlib import Path

import numpy as np
import requests

# --------------------------------------------------------------------------- odds helpers


def american_to_decimal(a: float) -> float:
    a = float(a)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def booksum(prices) -> float:
    """Sum of the raw implied probabilities (1.0 = no margin)."""
    return float(sum(1.0 / float(p) for p in prices))


def hold_pct(prices) -> float:
    """The bookmaker's theoretical hold on a market: the share of all money
    staked that the book keeps when its liabilities are balanced. -110/-110
    gives 4.55. Negative means the prices together are an arbitrage."""
    return (1 - 1 / booksum(prices)) * 100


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


# --------------------------------------------------------------------------- the provider
ODDS_BASE = "https://api.the-odds-api.com/v4"
_KEY_FILE = Path(__file__).resolve().parent.parent / "data" / "oddsapi_key.txt"
_SCAN_FILE = Path(__file__).resolve().parent.parent / "data" / "scan_cache.json"
_ERROR_CODES = {"INVALID_KEY": "invalid_key", "MISSING_KEY": "invalid_key", "DEACTIVATED_KEY": "invalid_key",
                "OUT_OF_USAGE_CREDITS": "quota", "EXCEEDED_FREQ_LIMIT": "rate_limited"}
ERROR_TEXT = {
    "no_key": "No odds key is configured on the server, so live prices cannot be fetched.",
    "invalid_key": "The odds feed rejected the server's key.",
    "quota": "The odds allowance for this month is used up. It resets on the 1st.",
    "budget": "Today's share of the monthly odds allowance is spent, so no new scan was bought.",
    "rate_limited": "The odds feed is rate limiting requests. Try again in a minute.",
    "bad_request": "The odds feed refused the request for this market.",
    "network": "The odds feed could not be reached.",
}


def api_key(explicit: str | None = None) -> str | None:
    """The Odds API key: an explicit one, the ODDS_API_KEY environment variable,
    or the git-ignored key file on a development machine."""
    if explicit:
        return explicit
    if os.environ.get("ODDS_API_KEY"):
        return os.environ["ODDS_API_KEY"].strip()
    try:
        return _KEY_FILE.read_text().strip() or None
    except OSError:
        return None


def odds_get(path: str, params: dict, key: str, timeout: int = 20) -> tuple[object, str | None, int | None]:
    """One call to The Odds API: (json, error code, credits remaining).
    A rate limit is retried once; every other failure maps to one error code."""
    for attempt in (0, 1):
        try:
            r = requests.get(ODDS_BASE + path, params={**params, "apiKey": key}, timeout=timeout)
        except requests.RequestException:
            return None, "network", None
        left = r.headers.get("x-requests-remaining")
        left = int(float(left)) if left not in (None, "") else None
        if r.status_code == 200:
            try:
                return r.json(), None, left
            except ValueError:
                return None, "network", left
        try:
            code = _ERROR_CODES.get((r.json() or {}).get("error_code", ""), "")
        except ValueError:
            code = ""
        if (code == "rate_limited" or r.status_code == 429) and attempt == 0:
            time.sleep(2)
            continue
        if not code:
            code = "invalid_key" if r.status_code in (401, 403) else "bad_request" if r.status_code < 500 else "network"
        return None, code, left
    return None, "rate_limited", None


# --------------------------------------------------------------------------- the shared scan
_scans: dict[str, list] = {}                                # key -> [fetched_at, first_start, events]
_scans_loaded = False
_scan_lock = threading.Lock()


def _load_scans() -> None:
    global _scans_loaded
    if not _scans_loaded:
        _scans_loaded = True
        try:
            _scans.update(json.loads(_SCAN_FILE.read_text()))
        except (OSError, ValueError):
            pass


def shared_scan(sport_key: str, markets: str, key: str, *, window_h: int = 48,
                books: tuple[str, ...] = DEFAULT_BOOKS, event_id: str | None = None,
                keep_back: int = 0) -> dict:
    """One paid odds payload per league and market set, shared by every visitor.

    Served from memory (and a local file, so a restart does not pay twice)
    while scan_fresh() says so. Otherwise the free schedule call says whether
    anything starts inside the window and how many credits are left; the paid
    call is made only if budget_ok(). With event_id, one event is priced
    through the per-event endpoint (the only one that serves props and
    alternate lines).
    Returns {events, cached, cache_age_s, error, remaining}; on a refusal the
    last payload is still returned, with the error beside it.
    """
    now = time.time()
    k = f"{sport_key}|{markets}|{','.join(books)}|{event_id or ''}"
    with _scan_lock:
        _load_scans()
        hit = _scans.get(k)
        if hit and scan_fresh(hit[0], hit[1], now):
            return {"events": hit[2], "cached": True, "cache_age_s": int(now - hit[0]), "error": None, "remaining": None}
        stale = {"events": hit[2] if hit else [], "cached": bool(hit),
                 "cache_age_s": int(now - hit[0]) if hit else None}
        listed, err, left = odds_get(f"/sports/{sport_key}/events", {}, key)      # free
        if err:
            return {**stale, "error": err, "remaining": left}
        soon = [e for e in listed if now < (_parse_ts(e.get("commence_time")) or 0) <= now + window_h * 3600
                and (event_id is None or e.get("id") == event_id)]
        if not soon:
            return {"events": [], "cached": False, "cache_age_s": 0, "error": None, "remaining": left}
        cost = scan_cost(len(markets.split(",")), n_bookmakers=len(books))
        if left is not None and not budget_ok(left, cost, dt.date.today(), keep_back):
            return {**stale, "error": "budget", "remaining": left}
        path = f"/sports/{sport_key}/events/{event_id}/odds" if event_id else f"/sports/{sport_key}/odds"
        data, err, left2 = odds_get(path, {"bookmakers": ",".join(books), "markets": markets, "oddsFormat": "decimal"}, key)
        if err:
            return {**stale, "error": err, "remaining": left2 if left2 is not None else left}
        events = [data] if event_id else data
        _scans[k] = [now, first_start(events, now), events]
        for old in [x for x, v in _scans.items() if now - v[0] > 2 * POLICY["scan_ttl_far_s"]]:
            del _scans[old]
        try:
            _SCAN_FILE.write_text(json.dumps(_scans))
        except OSError:
            pass
        return {"events": events, "cached": False, "cache_age_s": 0, "error": None, "remaining": left2}


def edges(sport: str, sport_keys: list[str], markets: str, key: str | None, *, per_event,
          window_h: int = 48, event_id: str | None = None, top: int = 15) -> dict:
    """The Edge board of one league: the body of GET /api/{league}/edges.

    per_event(event) -> None to skip an event the league cannot place, or the
    keyword arguments grade_event needs for it (model_prob, label,
    market_weight, n_outcomes, line_prob) plus an optional "extra" dict copied
    onto each of its rows.
    """
    out = {"sport": sport, "bets": [], "watch": [], "fixtures": 0, "n_books": 0, "n_sharp_books": 0,
           "all_evaluated": 0, "exposure_pct": 0.0, "skipped": [], "errors": [], "remaining_credits": None,
           "cached": False, "cache_age_s": None, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "method": METHOD_TEXT}
    key = api_key(key)
    if not key:
        return {**out, "error": "no_key", "detail": ERROR_TEXT["no_key"]}
    now = time.time()
    rows, events, ages = [], [], []
    for sk in sport_keys:
        scan = shared_scan(sk, markets, key, window_h=window_h, event_id=event_id)
        if scan["remaining"] is not None:
            out["remaining_credits"] = scan["remaining"]
        if scan["error"]:
            out["errors"].append({"sport_key": sk, "code": scan["error"], "detail": ERROR_TEXT[scan["error"]]})
        if scan["cache_age_s"] is not None:
            ages.append(scan["cache_age_s"])
        events += scan["events"] or []
    for ev in events:
        start = _parse_ts(ev.get("commence_time")) or 0
        if not now < start <= now + window_h * 3600:
            continue
        spec = per_event(ev)
        if spec is None:
            out["skipped"].append(f"{ev.get('home_team')} vs {ev.get('away_team')} (not in our data)")
            continue
        extra = spec.pop("extra", {})
        got, why = grade_event(ev, sport=sport, now=now, **spec)
        if why:
            out["skipped"].append(f"{ev.get('home_team')} vs {ev.get('away_team')} ({why})")
        rows += [{**r, **extra} for r in got]
        out["fixtures"] += 1
    rows = stake_plan(rows)
    books = {b.get("key") for ev in events for b in ev.get("bookmakers", [])}
    value = [r for r in rows if r["value"]]
    out.update(bets=value[:top], watch=[r for r in rows if not r["value"] and r.get("min_edge_pct") is not None][:8],
               all_evaluated=len(rows), n_books=len(books), n_sharp_books=len(books & SHARP_BOOKS),
               exposure_pct=round(sum(r["stake_pct"] for r in value[:top]), 2),
               cached=bool(ages) and all(a > 0 for a in ages), cache_age_s=max(ages) if ages else None)
    if out["errors"] and not rows:
        out["error"] = out["errors"][0]["code"]
        out["detail"] = out["errors"][0]["detail"]
    return out


METHOD_TEXT = (
    "Each sportsbook's margin is removed, then the fair price is a weighted median across books in which "
    "the sharp book carries just under half the vote. A bet is listed only when the best available price "
    "beats that fair price by at least 2% and one point of probability. The model is a second opinion: it "
    "sets the grade and moves the price by the weight its own record has earned. Stakes are a quarter of "
    "Kelly, capped at 2% a bet and 10% a day. Edges are long-run advantages, not predictions of a win."
)
