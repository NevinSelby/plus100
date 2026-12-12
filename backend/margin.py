"""What the margin leagues (NBA, NFL, college football) share.

A margin league describes a game with two integer distributions: the home
margin and the total. Given their locations and spreads, this module derives
every number the prediction shows, and wires the same distributions into the
market engine, so the page and the Edge board can never disagree.
"""
from __future__ import annotations

from . import stats


def best_estimate(model: float, market: float | None, model_weight: float) -> float:
    """The number to price from: the market's when there is one, moved toward
    the model by the weight the model's own record has earned beside it."""
    return model if market is None else market + model_weight * (model - market)


def tables(home: str, away: str, mu: float, sigma: float, total_mu: float, total_sigma: float, *,
           band_edges: list[tuple[int, int | None]], spread_step: float, total_step: float,
           close_within: int, key_weights: dict[int, float] | None = None, allow_zero: bool = False,
           key_margins: tuple[int, ...] = (), win_sigma: float | None = None) -> tuple[dict, dict, dict]:
    """(payload fields, margin pmf, total pmf) for a game whose home margin is
    centred on mu and whose total is centred on total_mu. `win_sigma` is for a
    league whose wins and losses fit a tighter spread than its margins do (the
    NBA: blowouts fatten the tails); the win probability then uses it."""
    pmf = stats.margin_pmf(mu, sigma, key_weights, allow_zero)
    tpmf = stats.total_pmf(total_mu, total_sigma)
    p_home = stats.ncdf(mu / win_sigma) if win_sigma else stats.win_probability(pmf)
    fav = home if mu >= 0 else away
    within = sum(p for m, p in pmf.items() if abs(m) <= close_within)
    lean = ("Close to a coin flip" if abs(mu) < 0.75 else f"{fav} favoured by about {int(abs(mu) + 0.5)}")
    spreads = []
    for line in stats.half_lines(-mu, spread_step, 2):
        h, a, push = stats.cover(pmf, line)
        spreads.append({"line": line, "home_cover": round(h, 4), "away_cover": round(a, 4), "push": round(push, 4)})
    totals = []
    for line in stats.half_lines(total_mu, total_step, 2):
        o, u, push = stats.over_under(tpmf, line)
        totals.append({"line": line, "over": round(o, 4), "under": round(u, 4), "push": round(push, 4)})
    fields = {
        "win_prob": {"home": round(p_home, 4), "away": round(1 - p_home, 4),
                     "fair_odds": {"home": round(1 / p_home, 2), "away": round(1 / (1 - p_home), 2)}},
        "projected": {"home": round(float(total_mu + mu) / 2, 1), "away": round(float(total_mu - mu) / 2, 1),
                      "total": round(float(total_mu), 1), "margin": round(float(mu), 1), "spread": f"{fav} -{abs(mu):.1f}"},
        "spreads": spreads, "totals": totals,
        "margin_bands": stats.bands(pmf, band_edges, home, away),
        "margin_note": f"{lean}; {within:.0%} of games like this finish within {close_within} points.",
    }
    if key_margins:
        fields["key_numbers"] = [{"margin": k, "prob": round(pmf.get(k, 0.0) + pmf.get(-k, 0.0), 4)} for k in key_margins]
    return fields, pmf, tpmf


def edge_spec(home: str, away: str, pmf: dict, tpmf: dict, *, sigma: float, total_sigma: float,
              market_weight: dict, key_weights: dict[int, float] | None = None, allow_zero: bool = False) -> dict:
    """What backend.edge.grade_event needs to price one game of a margin
    league: the model's probability of any moneyline, spread or total outcome
    (from the model's own distributions) and the league's distribution for
    carrying a market price to a neighbouring line. `home` and `away` are the
    names the odds feed uses for the two sides."""
    def model_prob(market, _line, subject, name, point):
        if subject is not None:
            return None
        if market == "h2h":
            p = stats.win_probability(pmf)
            return p if name == home else 1 - p if name == away else None
        if point is None:
            return None
        if market.startswith("spreads") and name in (home, away):
            h, a, push = stats.cover(pmf, point if name == home else -point)
            return (h if name == home else a, push)
        if market.startswith("totals") and name in ("Over", "Under"):
            o, u, push = stats.over_under(tpmf, point)
            return (o if name == "Over" else u, push)
        return None

    def line_prob(market, subject, mu, line):
        if subject is not None:
            return None
        if market.startswith("spreads"):
            h, _a, push = stats.cover(stats.margin_pmf(mu, sigma, key_weights, allow_zero), line)
            return h / (1 - push) if push < 1 else None
        if market.startswith("totals"):
            o, _u, push = stats.over_under(stats.total_pmf(max(mu, 0.0), total_sigma), line)
            return o / (1 - push) if push < 1 else None
        return None

    return {"model_prob": model_prob, "line_prob": line_prob, "market_weight": market_weight}

GAP_FLAG = 3.0     # model-versus-close gap, in points, whose record the report cards show


def rating_text(x: float) -> str:
    return f"{x:+.1f} pts"


def record_text(wins: int, losses: int, threshold: float, unit: str = "points") -> str | None:
    """The measured sentence a verdict quotes about model-versus-close gaps."""
    n = wins + losses
    if n < 50:
        return None
    lo, hi = stats.wilson(wins, n)
    return (f"When our number differed from the closing line by {threshold:g} or more {unit}, our side covered "
            f"{wins / n:.1%} of {n:,} games (95% range {lo:.1%} to {hi:.1%}; a bet at -110 needs 52.4%).")
