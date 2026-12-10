"""Tennis prototype: data loader, Elo engine and point-level Markov model.

Research prototype (not production code). Standard library only, so the same
functions can move into backend/ unchanged. Used by tennis_eval.py and
tennis_market_eval.py.

Elo
  Every player has an overall rating and one rating per surface class (hard and
  carpet together, clay, grass). Both are updated after each match with
  K = k0 / (matches_played + off) ** shape, the surface rating counting matches on
  that surface only. The prediction uses (1 - w) * overall + w * surface.
Markov
  Points are independent. The server wins a point with probability pa (player A)
  or pb (player B). Games, tiebreaks, sets and matches follow by recursion, which
  gives the joint distribution of sets and games at the end of the match.
"""
import csv
import datetime as dt
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(ROOT, "data", "tennis")
SURF = {"Hard": 0, "Carpet": 0, "Clay": 1, "Grass": 2}
SURF_NAME = ["hard", "clay", "grass"]


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load(tour):
    """Matches in play order plus the list of player display names (index = model id)."""
    pl = {r["pid"]: r for r in read(os.path.join(DATA, "players.csv")) if r["tour"] == tour}
    ev = {(r["eid"], r["yr"]): r for r in read(os.path.join(DATA, "events.csv")) if r["tour"] == tour}
    keys, names, out = {}, [], []

    def kid(pid):
        k = pl[pid]["key"]
        if k not in keys:
            keys[k] = len(names)
            names.append(pl[pid]["name"])
        return keys[k]

    for r in read(os.path.join(DATA, f"{tour}.csv")):
        e = ev[(r["eid"], r["yr"])]
        d = dt.date.fromisoformat(r["date"])
        sets = []
        for s in r["score"].split():
            a, b = s.split("(")[0].split("-")
            sets.append((int(a), int(b)))
        out.append(dict(
            day=d.toordinal(), date=r["date"], eid=r["eid"], yr=int(r["yr"]), rnd=r["rnd"], bo=int(r["bo"]),
            st=r["st"], w=kid(r["wid"]), l=kid(r["lid"]), sets=sets, surf=SURF.get(e["surface"], -1),
            level=e["level"], indoor=e["indoor"], major=e["major"] == "1", q=r["rnd"] in ("Q1", "Q2", "Q3"),
            ename=e["name"], score=r["score"]))
    return out, names


# ---------------------------------------------------------------- Elo
DEFAULTS = dict(k0=250.0, off=5.0, shape=0.4, w=0.5, ks=1.0, mG=1.0, mM=1.0, mQ=1.0, ret=1.0,
                init=1500.0, initq=1500.0, gap=0, pen=0.0, ncap=0, bo5=0, mov=0.0)
# Chosen on seasons 2012 to 2019 (see tennis_eval.py): K = 200 / (n + 20) ** 0.4, 40% surface
# rating, the matches-played counter capped at 20 after 180 days without a match in the data
# (so K rises again), and a small bonus for straight-set wins.
RECOMMENDED = dict(k0=200.0, off=20.0, shape=0.4, w=0.4, gap=180, ncap=20, mov=0.3)


def set_prob_from_match(p, bo):
    """Set-win probability s that gives match probability p when sets are independent."""
    lo, hi = 0.0, 1.0
    for _ in range(50):
        s = (lo + hi) / 2
        m = s * s * (3 - 2 * s) if bo == 3 else s ** 3 * (10 - 15 * s + 6 * s * s)
        if m < p:
            lo = s
        else:
            hi = s
    return (lo + hi) / 2


def bo5_from_bo3(p):
    s = set_prob_from_match(p, 3)
    return s ** 3 * (10 - 15 * s + 6 * s * s)


def run_elo(matches, n_players, params=None):
    """Walk forward through the matches. Returns one record per match, made before
    the match is used: (p_winner, n_w, n_l, days_since_w, days_since_l, n_surf_w,
    n_surf_l, rating_diff) plus the final state."""
    P = dict(DEFAULTS)
    P.update(params or {})
    k0, off, shape, w = P["k0"], P["off"], P["shape"], P["w"]
    R = [None] * n_players
    RS = [None] * n_players
    N = [0] * n_players
    NS = [None] * n_players
    last = [0] * n_players
    out = []
    for m in matches:
        a, b, s = m["w"], m["l"], m["surf"]
        for x in (a, b):
            if R[x] is None:
                r0 = P["initq"] if m["q"] else P["init"]
                R[x] = r0
                RS[x] = [r0, r0, r0]
                NS[x] = [0, 0, 0]
            elif P["gap"] and last[x] and m["day"] - last[x] > P["gap"]:
                R[x] -= P["pen"]
                RS[x] = [v - P["pen"] for v in RS[x]]
                if P["ncap"]:
                    N[x] = min(N[x], P["ncap"])
                    NS[x] = [min(v, P["ncap"]) for v in NS[x]]
        ra, rb = R[a], R[b]
        if s >= 0 and w > 0:
            ea = (1 - w) * ra + w * RS[a][s]
            eb = (1 - w) * rb + w * RS[b][s]
        else:
            ea, eb = ra, rb
        p = 1 / (1 + 10 ** (-(ea - eb) / 400))
        if P["bo5"] and m["bo"] == 5:
            p = bo5_from_bo3(p)
        out.append((p, N[a], N[b], m["day"] - last[a] if last[a] else -1, m["day"] - last[b] if last[b] else -1,
                    NS[a][s] if s >= 0 else -1, NS[b][s] if s >= 0 else -1, ea - eb))
        if m["st"] == "W":  # walkover: nothing was played
            continue
        mult = 1.0
        if m["st"] in ("R", "D"):
            mult *= P["ret"]
        if m["q"]:
            mult *= P["mQ"]
        elif m["level"] == "G":
            mult *= P["mG"]
        elif m["level"] == "M":
            mult *= P["mM"]
        if P["mov"] and m["st"] == "F" and m["sets"]:
            sw = sum(1 for x, y in m["sets"] if x > y)
            sl = len(m["sets"]) - sw
            mult *= 1 + P["mov"] * ((sw - sl) / (sw + sl) - 0.5)
        if mult > 0:
            po = 1 / (1 + 10 ** (-(ra - rb) / 400))
            ka = k0 / (N[a] + off) ** shape * mult
            kb = k0 / (N[b] + off) ** shape * mult
            R[a] = ra + ka * (1 - po)
            R[b] = rb - kb * (1 - po)
            if s >= 0:
                sa, sb = RS[a][s], RS[b][s]
                ps = 1 / (1 + 10 ** (-(sa - sb) / 400))
                ka = P["ks"] * k0 / (NS[a][s] + off) ** shape * mult
                kb = P["ks"] * k0 / (NS[b][s] + off) ** shape * mult
                RS[a][s] = sa + ka * (1 - ps)
                RS[b][s] = sb - kb * (1 - ps)
                NS[a][s] += 1
                NS[b][s] += 1
            N[a] += 1
            N[b] += 1
        last[a] = last[b] = m["day"]
    return out, dict(R=R, RS=RS, N=N, NS=NS, last=last)


def score(matches, out, y0, y1, keep=None):
    """Accuracy, Brier and log-loss on completed main-draw matches of seasons y0..y1."""
    n = 0
    ll = br = acc = 0.0
    for m, o in zip(matches, out):
        if not (y0 <= m["yr"] <= y1) or m["q"] or m["st"] != "F":
            continue
        if keep and not keep(m, o):
            continue
        p = min(max(o[0], 1e-9), 1 - 1e-9)
        n += 1
        ll -= math.log(p)
        br += (1 - p) ** 2
        acc += 1.0 if p > 0.5 else (0.5 if p == 0.5 else 0.0)
    if not n:
        return dict(n=0)
    return dict(n=n, acc=round(acc / n, 4), brier=round(br / n, 4), logloss=round(ll / n, 4))


def fit_slope(logits):
    """c minimising the log-loss of sigmoid(c * x), every x being the winner's logit."""
    best = None
    for i in range(61):
        c = 0.6 + 0.01 * i
        ll = sum(math.log(1 + math.exp(-c * x)) for x in logits)
        if best is None or ll < best[0]:
            best = (ll, c)
    return round(best[1], 2)


def calibrated(matches, out, window=3, convert=True):
    """Match probabilities as production would publish them. The Elo logit is
    multiplied by a slope fitted on completed best-of-3 main-draw matches of the
    `window` seasons before the match's season (nothing from the season itself).
    With convert=True best-of-5 matches are then converted with the independent-sets
    identity; with convert=False the best-of-3 equivalent is returned for every match."""
    by_year = {}
    for m, o in zip(matches, out):
        if not m["q"] and m["st"] == "F" and m["bo"] == 3:
            p = min(max(o[0], 1e-9), 1 - 1e-9)
            by_year.setdefault(m["yr"], []).append(math.log(p / (1 - p)))
    slopes, res = {}, []
    for m, o in zip(matches, out):
        y = m["yr"]
        if y not in slopes:
            xs = [x for yy in range(y - window, y) for x in by_year.get(yy, [])]
            slopes[y] = fit_slope(xs) if len(xs) >= 1000 else 1.0
        p = min(max(o[0], 1e-9), 1 - 1e-9)
        p = 1 / (1 + math.exp(-slopes[y] * math.log(p / (1 - p))))
        res.append(bo5_from_bo3(p) if (convert and m["bo"] == 5) else p)
    return res, slopes


# ---------------------------------------------------------------- Markov
def game(p):
    """P(server wins a service game) when the server wins each point with probability p."""
    q = 1 - p
    return p ** 4 * (1 + 4 * q + 10 * q * q) + 20 * p ** 3 * q ** 3 * (p * p / (1 - 2 * p * q))


def tiebreak(pa, pb):
    """P(A wins a first-to-7 tiebreak), A serving the first point."""
    memo = {}

    def f(i, j):
        if i >= 7 and i - j >= 2:
            return 1.0
        if j >= 7 and j - i >= 2:
            return 0.0
        if i == 6 and j == 6:
            a, b = pa * (1 - pb), (1 - pa) * pb
            return a / (a + b)
        if (i, j) in memo:
            return memo[(i, j)]
        k = i + j
        a_serves = (k == 0) or (((k - 1) // 2) % 2 == 1)
        wpt = pa if a_serves else 1 - pb
        v = wpt * f(i + 1, j) + (1 - wpt) * f(i, j + 1)
        memo[(i, j)] = v
        return v

    return f(0, 0)


def set_scores(pa, pb):
    """{(games A, games B): probability} for one tiebreak set; first server by coin flip."""
    ga, gb = game(pa), game(pb)
    tb = 0.5 * (tiebreak(pa, pb) + (1 - tiebreak(pb, pa)))
    out = {}
    for first in (0, 1):
        st = {(0, 0): 1.0}
        for _ in range(12):
            nxt = {}
            for (i, j), pr in st.items():
                if ((i >= 6 or j >= 6) and abs(i - j) >= 2) or i == 7 or j == 7:
                    out[(i, j)] = out.get((i, j), 0) + 0.5 * pr
                    continue
                a_serves = ((i + j) % 2 == 0) == (first == 0)
                wg = ga if a_serves else 1 - gb
                nxt[(i + 1, j)] = nxt.get((i + 1, j), 0) + pr * wg
                nxt[(i, j + 1)] = nxt.get((i, j + 1), 0) + pr * (1 - wg)
            st = nxt
        for (i, j), pr in st.items():
            if (i, j) == (6, 6):
                out[(7, 6)] = out.get((7, 6), 0) + 0.5 * pr * tb
                out[(6, 7)] = out.get((6, 7), 0) + 0.5 * pr * (1 - tb)
            else:
                out[(i, j)] = out.get((i, j), 0) + 0.5 * pr
    return out


def match_dist(pa, pb, bo):
    """Joint pmf over (sets A, sets B, games A, games B) at the end, sets independent."""
    ss = set_scores(pa, pb)
    need = bo // 2 + 1
    live, done = {(0, 0, 0, 0): 1.0}, {}
    for _ in range(bo):
        nxt = {}
        for (sa, sb, x, y), pr in live.items():
            for (i, j), q in ss.items():
                k = (sa + (i > j), sb + (j > i), x + i, y + j)
                v = pr * q
                if k[0] == need or k[1] == need:
                    done[k] = done.get(k, 0) + v
                else:
                    nxt[k] = nxt.get(k, 0) + v
        live = nxt
    return done, ss


def summary(pa, pb, bo):
    done, ss = match_dist(pa, pb, bo)
    sets, tot, mar = {}, {}, {}
    pw = 0.0
    for (sa, sb, x, y), v in done.items():
        if sa > sb:
            pw += v
        sets[(sa, sb)] = sets.get((sa, sb), 0) + v
        tot[x + y] = tot.get(x + y, 0) + v
        mar[x - y] = mar.get(x - y, 0) + v
    return dict(p=pw, sets=sets, total=tot, margin=mar,
                first_set=sum(v for (i, j), v in ss.items() if i > j),
                tb_set=ss.get((7, 6), 0) + ss.get((6, 7), 0), set_scores=ss)


def solve(p_match, mu, bo):
    """Serve-point probabilities (mu + d, mu - d) that reproduce the match probability."""
    lo, hi = 0.0, min(mu, 1 - mu) - 1e-6
    for _ in range(40):
        d = (lo + hi) / 2
        pw = sum(v for (sa, sb, x, y), v in match_dist(mu + d, mu - d, bo)[0].items() if sa > sb)
        if pw < p_match:
            lo = d
        else:
            hi = d
    d = (lo + hi) / 2
    return mu + d, mu - d


# ---------------------------------------------------------------- Markov with day form
# Sets of one match are not independent in the data: straight-set results are more common
# than independent sets allow. One extra parameter fixes most of it: on the day, the gap
# between the players is shifted by e, drawn from a normal distribution with standard
# deviation sigma (three-point Gauss-Hermite rule), and the same e holds for the whole match.
NODES = ((-math.sqrt(3.0), 1 / 6.0), (0.0, 2 / 3.0), (math.sqrt(3.0), 1 / 6.0))


def _clip(x):
    return min(max(x, 0.02), 0.98)


def _match_from_set(s, bo):
    return s * s * (3 - 2 * s) if bo == 3 else s ** 3 * (10 - 15 * s + 6 * s * s)


def _mix_match_prob(d, mu, sigma, bo):
    tot = 0.0
    for z, wt in NODES:
        e = d + z * sigma
        ss = set_scores(_clip(mu + e), _clip(mu - e))
        tot += wt * _match_from_set(sum(v for (i, j), v in ss.items() if i > j), bo)
    return tot


def solve_mix(p_match, mu, sigma, bo):
    """Gap d between the players' serve-point probabilities (mu + d, mu - d) that gives
    the match probability in a best-of-`bo` match when the day-form spread is sigma."""
    lo, hi = 0.0, 0.45
    for _ in range(40):
        d = (lo + hi) / 2
        if _mix_match_prob(d, mu, sigma, bo) < p_match:
            lo = d
        else:
            hi = d
    return (lo + hi) / 2


def summary_mix(p_bo3, mu, sigma, bo):
    """All market distributions for a best-of-`bo` match, given the favourite's
    probability of winning a best-of-3 match against this opponent."""
    d = solve_mix(p_bo3, mu, sigma, 3)
    sets, tot, mar, comps = {}, {}, {}, []
    pw = first = tb = 0.0
    for z, wt in NODES:
        e = d + z * sigma
        done, ss = match_dist(_clip(mu + e), _clip(mu - e), bo)
        comps.append((wt, ss))
        first += wt * sum(v for (i, j), v in ss.items() if i > j)
        tb += wt * (ss.get((7, 6), 0) + ss.get((6, 7), 0))
        for (sa, sb, x, y), v in done.items():
            v *= wt
            if sa > sb:
                pw += v
            sets[(sa, sb)] = sets.get((sa, sb), 0) + v
            tot[x + y] = tot.get(x + y, 0) + v
            mar[x - y] = mar.get(x - y, 0) + v
    return dict(p=pw, sets=sets, total=tot, margin=mar, first_set=first, tb_set=tb, components=comps, d=d)


if __name__ == "__main__":
    import time
    print("game(0.6) =", round(game(0.6), 4), "(textbook value 0.7357)")
    ss = set_scores(0.64, 0.64)
    print("set pmf sums to", round(sum(ss.values()), 6), "| P(tiebreak set) at 0.64/0.64:", round(ss[(7, 6)] + ss[(6, 7)], 4))
    t = time.time()
    pa, pb = solve(0.70, 0.64, 3)
    s = summary(pa, pb, 3)
    print("match 0.70, mu 0.64, best of 3 -> serve", round(pa, 4), round(pb, 4), "| sets",
          {f"{k[0]}-{k[1]}": round(v, 3) for k, v in sorted(s["sets"].items())}, "| first set", round(s["first_set"], 4),
          "| mean games", round(sum(k * v for k, v in s["total"].items()), 2), f"| {time.time() - t:.3f}s")
    for bo in (3, 5):
        t = time.time()
        s = summary_mix(0.70, 0.64, 0.03, bo)
        print(f"day-form model, best-of-3 probability 0.70, mu 0.64, sigma 0.03, best of {bo}: match", round(s["p"], 4), "| sets",
              {f"{k[0]}-{k[1]}": round(v, 3) for k, v in sorted(s["sets"].items())}, "| first set", round(s["first_set"], 4),
              "| mean games", round(sum(k * v for k, v in s["total"].items()), 2), f"| {time.time() - t:.3f}s")
