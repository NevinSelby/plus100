"""Probability and evaluation maths shared by every sport. Pure Python, no state.

Margins and totals are integers, so they are modelled as discrete
distributions: a normal curve integrated over each integer, optionally
reweighted by fitted key-number multipliers (football lands on 3 and 7 far
more often than a smooth curve says). Every cover, push, band and total
probability a sport shows is a sum over one of these distributions, which is
why they can never contradict one another.
"""
from __future__ import annotations

import math

SQRT2 = math.sqrt(2.0)


def ncdf(x: float) -> float:
    """Standard normal CDF."""
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def _normal_mass(k: int, mu: float, sigma: float) -> float:
    """P(k - 0.5 <= X < k + 0.5) for X ~ N(mu, sigma)."""
    return ncdf((k + 0.5 - mu) / sigma) - ncdf((k - 0.5 - mu) / sigma)


# ------------------------------------------------------------ distributions
def margin_pmf(mu: float, sigma: float, key_weights: dict[int, float] | None = None,
               allow_zero: bool = False) -> dict[int, float]:
    """P(home margin = m) for every integer m within six sigma of mu.

    key_weights[|m|] multiplies the normal mass of margins of that size (see
    fit_key_weights). Unless allow_zero, a level score goes to overtime: its
    mass is split evenly between the two sides (overtime is close to a coin
    flip) and spread over each side's margins in proportion. Sums to 1.
    """
    lo, hi = int(math.floor(mu - 6 * sigma)), int(math.ceil(mu + 6 * sigma))
    pmf = {m: _normal_mass(m, mu, sigma) * (key_weights.get(abs(m), 1.0) if key_weights else 1.0)
           for m in range(lo, hi + 1)}
    z = sum(pmf.values())
    pmf = {m: p / z for m, p in pmf.items()}
    level = pmf.get(0, 0.0)
    if allow_zero or not level:
        return pmf
    del pmf[0]
    home = sum(p for m, p in pmf.items() if m > 0)
    away = sum(p for m, p in pmf.items() if m < 0)
    return {m: p * (1.0 + level / 2.0 / (home if m > 0 else away)) for m, p in pmf.items()}


def total_pmf(mu: float, sigma: float) -> dict[int, float]:
    """P(total points = t) for non-negative integers within six sigma of mu."""
    lo, hi = max(0, int(math.floor(mu - 6 * sigma))), int(math.ceil(mu + 6 * sigma))
    pmf = {t: _normal_mass(t, mu, sigma) for t in range(lo, hi + 1)}
    z = sum(pmf.values())
    return {t: p / z for t, p in pmf.items()}


def fit_key_weights(margins: list[int], mus: list[float], sigma: float,
                    max_k: int = 40, prior: float = 15.0) -> dict[int, float]:
    """Key-number multipliers from history.

    For each margin size k, the ratio of how often games really ended k apart
    to how often a smooth normal around each game's own expectation says they
    should: w_k = (seen_k + prior) / (expected_k + prior). The `prior`
    pseudo-landings at ratio 1 shrink rare sizes toward no adjustment.
    """
    seen = [0.0] * (max_k + 1)
    expected = [0.0] * (max_k + 1)
    for m, mu in zip(margins, mus):
        if abs(m) <= max_k:
            seen[abs(m)] += 1.0
        for k in range(max_k + 1):
            expected[k] += _normal_mass(k, mu, sigma) + (_normal_mass(-k, mu, sigma) if k else 0.0)
    return {k: (seen[k] + prior) / (expected[k] + prior) for k in range(max_k + 1)}


def anchor_mu(line: float, sigma: float, key_weights: dict[int, float] | None = None,
              allow_zero: bool = False, target: float = 0.5) -> float:
    """The location of the margin distribution at which the home side beats
    `line` (home favoured by that many points) with probability `target` once
    pushes are set aside. target is the market's no-vig cover probability, 0.5
    when only the line is known. Solved by bisection: the probability rises
    with the location."""
    lo, hi = line - 12.0, line + 12.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        home, _away, push = cover(margin_pmf(mid, sigma, key_weights, allow_zero), -line)
        if home / (1.0 - push) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


# ------------------------------------------------------------------ markets
def win_probability(pmf: dict[int, float]) -> float:
    """P(home wins), with any level-game mass shared out in proportion."""
    home = sum(p for m, p in pmf.items() if m > 0)
    away = sum(p for m, p in pmf.items() if m < 0)
    return home / (home + away)


def cover(pmf: dict[int, float], line: float) -> tuple[float, float, float]:
    """(home covers, away covers, push) for a home handicap `line`
    (negative = home gives points): home covers when margin + line > 0."""
    home = sum(p for m, p in pmf.items() if m + line > 0)
    push = sum(p for m, p in pmf.items() if m + line == 0)
    return home, 1.0 - home - push, push


def over_under(pmf: dict[int, float], line: float) -> tuple[float, float, float]:
    """(over, under, push) at a total `line`."""
    over = sum(p for t, p in pmf.items() if t > line)
    push = sum(p for t, p in pmf.items() if t == line)
    return over, 1.0 - over - push, push


def bands(pmf: dict[int, float], edges: list[tuple[int, int | None]],
          home: str, away: str) -> list[dict]:
    """Winning-margin bands, home bands from widest to narrowest then away
    bands from narrowest to widest. edges like [(1, 3), (4, 7), (8, None)].
    Level-game mass (if the pmf carries any) is reported as its own band."""
    def mass(lo: int, hi: int | None, sign: int) -> float:
        return sum(p for m, p in pmf.items() if m * sign >= lo and (hi is None or m * sign <= hi))

    def label(lo: int, hi: int | None) -> str:
        return f"{lo}+" if hi is None else (str(lo) if lo == hi else f"{lo}-{hi}")

    out = [{"key": f"home_{label(lo, hi)}", "label": f"{home} by {label(lo, hi)}", "side": "home",
            "prob": mass(lo, hi, 1)} for lo, hi in reversed(edges)]
    if pmf.get(0):
        out.append({"key": "level", "label": "Level after regulation and overtime", "side": "push", "prob": pmf[0]})
    out += [{"key": f"away_{label(lo, hi)}", "label": f"{away} by {label(lo, hi)}", "side": "away",
             "prob": mass(lo, hi, -1)} for lo, hi in edges]
    return [{**b, "prob": round(b["prob"], 4)} for b in out]


def half_lines(center: float, step: float, each_side: int) -> list[float]:
    """Half-point lines around a projection, e.g. half_lines(-2.7, 3, 2)
    -> [-8.5, -5.5, -2.5, 0.5, 3.5]."""
    mid = math.floor(center) + 0.5
    return [mid + step * i for i in range(-each_side, each_side + 1)]


# --------------------------------------------------------------- evaluation
def brier(probs: list[float], outcomes: list[int]) -> float:
    """Mean squared error of binary probability forecasts (lower is better)."""
    return sum((p - o) ** 2 for p, o in zip(probs, outcomes)) / len(probs)


def log_loss(probs: list[float], outcomes: list[int]) -> float:
    """Mean negative log-likelihood of binary forecasts (lower is better)."""
    eps = 1e-12
    return -sum(math.log(max(p, eps)) if o else math.log(max(1.0 - p, eps))
                for p, o in zip(probs, outcomes)) / len(probs)


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion: honest on small samples."""
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    d = 1.0 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def calibration(probs: list[float], outcomes: list[int],
                edges: tuple[float, ...] = (0.5, 0.55, 0.6, 0.65, 0.7, 0.8, 1.0)) -> list[dict]:
    """Reliability table. Each forecast is folded onto its favoured side
    (p >= 0.5), then bucketed: in a calibrated model `actual` tracks
    `predicted` in every bucket."""
    rows = [[0, 0.0, 0] for _ in edges[1:]]
    for p, o in zip(probs, outcomes):
        if p < 0.5:
            p, o = 1.0 - p, 1 - o
        i = next((i for i, hi in enumerate(edges[1:]) if p < hi), len(rows) - 1)
        rows[i][0] += 1
        rows[i][1] += p
        rows[i][2] += o
    out = []
    for (n, sp, so), lo, hi in zip(rows, edges, edges[1:]):
        if n:
            ci = wilson(so, n)
            out.append({"bucket": f"{lo * 100:.0f}-{hi * 100:.0f}%", "n": n, "predicted": round(sp / n, 4),
                        "actual": round(so / n, 4), "low": round(ci[0], 4), "high": round(ci[1], 4)})
    return out


def pool_calibration(*tables: list[dict]) -> list[dict]:
    """Several reliability tables made with the same edges, as one: counts summed, rates weighted by count."""
    out = []
    for bucket in dict.fromkeys(r["bucket"] for t in tables for r in t):
        rows = [r for t in tables for r in t if r["bucket"] == bucket]
        n = sum(r["n"] for r in rows)
        hits = round(sum(r["n"] * r["actual"] for r in rows))
        ci = wilson(hits, n)
        out.append({"bucket": bucket, "n": n, "predicted": round(sum(r["n"] * r["predicted"] for r in rows) / n, 4),
                    "actual": round(hits / n, 4), "low": round(ci[0], 4), "high": round(ci[1], 4)})
    return out


def ols_two(y: list[float], a: list[float], b: list[float]) -> tuple[float, float, float]:
    """Least squares y = wa*a + wb*b + c. Used to measure how much weight a
    model deserves beside the market line: returns (wa, wb, c)."""
    n = float(len(y))
    ma, mb, my = sum(a) / n, sum(b) / n, sum(y) / n
    saa = sum((x - ma) ** 2 for x in a)
    sbb = sum((x - mb) ** 2 for x in b)
    sab = sum((x - ma) * (z - mb) for x, z in zip(a, b))
    say = sum((x - ma) * (v - my) for x, v in zip(a, y))
    sby = sum((x - mb) * (v - my) for x, v in zip(b, y))
    det = saa * sbb - sab * sab
    if det <= 1e-12:
        return 0.0, 0.0, my
    wa = (say * sbb - sby * sab) / det
    wb = (sby * saa - say * sab) / det
    return wa, wb, my - wa * ma - wb * mb
