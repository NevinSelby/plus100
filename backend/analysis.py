"""The read: one voice for every sport's verdict.

A sport module gathers factors (what moves the number and on what basis),
risks, confidence checks and one view per market it can compare with a
sportsbook line, then calls build(). Whether that adds up to a pass or a lean
is decided here, so the tone and the bar are the same in every sport.

A predict page has no price attached, so the strongest verdict it can give is
"lean". "play" belongs to Edge board rows (backend/edge.py), where a real
price has cleared the bar.
"""
from __future__ import annotations

_SIZE_ORDER = {"big": 0, "medium": 1, "small": 2}


def factor(key: str, label: str, detail: str, favours: str = "neutral", size: str = "small",
           basis: str = "measured", value: float | None = None, unit: str | None = None) -> dict:
    """One thing that moves the number. `basis` says how we know: fitted
    (estimated from stored results), measured (a direct statistic), market
    (a sportsbook line), reported (an injury report or weather feed) or
    assumed (a labelled assumption)."""
    return {"key": key, "label": label, "detail": detail, "favours": favours, "size": size,
            "basis": basis, "value": None if value is None else round(value, 2), "unit": unit}


def sized(value: float, medium: float, big: float) -> str:
    """Bucket an effect by its absolute size."""
    a = abs(value)
    return "big" if a >= big else "medium" if a >= medium else "small"


def market_view(market: str, ours: str, books: str | None, gap: float | None, unit: str,
                noise: float, pick: str | None = None) -> dict:
    """Our number beside the books' for one market.

    `gap` is ours minus the books' in `unit`; `noise` is the gap the sport's
    own history says is indistinguishable from agreement. Inside it we agree,
    inside twice it we lean, beyond that we disagree. `pick` is the bet the
    gap would point to (for example "Hornets +4.5").
    """
    if books is None or gap is None:
        return {"market": market, "available": False, "ours": ours, "books": None, "gap": None,
                "gap_unit": unit, "stance": None, "pick": None}
    a = abs(gap)
    stance = "agree" if a < noise else "lean" if a < 2 * noise else "disagree"
    return {"market": market, "available": True, "ours": ours, "books": books, "gap": round(gap, 2),
            "gap_unit": unit, "stance": stance, "pick": pick if stance != "agree" else None,
            "strength": round(a / noise, 2) if noise else None}


def _verdict(call: str, views: list[dict], level: str, bad: list[str], record: str | None,
             model_beats_market: bool) -> dict:
    live = [v for v in views if v["available"]]
    if not live:
        return {"action": "pass", "pick": None, "grade": None, "call": call,
                "headline": "No market line to compare yet",
                "why": "Without a sportsbook price there is nothing to bet against. Check the Edge board once lines are posted."}
    top = max(live, key=lambda v: v["strength"] or 0.0)
    gap = f"{abs(top['gap']):.1f} {top['gap_unit']}"
    tail = f" {record}" if record else ""
    if top["stance"] == "agree":
        return {"action": "pass", "pick": None, "grade": None, "call": call, "headline": "No edge visible",
                "why": f"Our number ({top['ours']}) and the books' ({top['books']}) are {gap} apart, inside the model's noise."}
    if not model_beats_market:
        return {"action": "pass", "pick": None, "grade": None, "call": call,
                "headline": "The books' number is the better one here",
                "why": (f"Our number ({top['ours']}) is {gap} from the books' ({top['books']}), but in this league the model "
                        f"has not beaten the closing line, so the gap is not an edge.{tail} Value here comes from a "
                        f"sportsbook price that beats the fair price: see the Edge board.")}
    if top["stance"] == "disagree" and level != "high":
        return {"action": "pass", "pick": None, "grade": None, "call": call,
                "headline": "Wide gap: treat it as a warning, not a bet",
                "why": (f"Our number ({top['ours']}) is {gap} from the books' ({top['books']}). A gap this wide usually means "
                        f"the market knows something the model does not, such as a lineup change or an injury.{tail}")}
    if level == "low":
        return {"action": "pass", "pick": None, "grade": None, "call": call, "headline": "A gap, but not one to trust",
                "why": f"Our number ({top['ours']}) is {gap} from the books' ({top['books']}), but confidence is low: {bad[0]}.{tail}"}
    return {"action": "lean", "pick": top["pick"], "grade": None, "call": call,
            "headline": f"Lean: {top['pick']}" if top["pick"] else "A lean, no more",
            "why": (f"Our number ({top['ours']}) is {gap} from the books' ({top['books']}). That is a lean, not a bet: "
                    f"it only becomes a play if a sportsbook price beats the fair price on the Edge board.{tail}")}


def build(call: str, factors: list[dict], risks: list[str], good: list[str], bad: list[str],
          views: list[dict], record: str | None = None, model_beats_market: bool = True) -> dict:
    """Assemble the analysis object.

    call     the model's own call in a few words ("Knicks by 1").
    good/bad short confidence statements; no bad ones is high confidence,
             one is medium, two or more is low.
    views    market_view() results, the side market first.
    record   an optional measured sentence on how gaps of this size have
             fared against the closing line in this sport.
    model_beats_market  False when the league's own walk-forward record shows
             the model adds nothing beside the closing line: a gap is then
             reported, never leaned on.
    """
    level = "high" if not bad else "medium" if len(bad) == 1 else "low"
    primary = views[0] if views else market_view("line", call, None, None, "pts", 1.0)
    return {
        "verdict": _verdict(call, views, level, bad, record, model_beats_market),
        "factors": sorted(factors, key=lambda f: _SIZE_ORDER[f["size"]]),
        "risks": risks,
        "confidence": {"level": level, "reasons": bad + good},
        "market_view": primary,
        "market_views": views,
    }
