"""The sport registry: the one list every route and client reads.

A sport is what the user picks; a league is what a route serves. Football is
one sport with two leagues (NFL and College), basketball has one (NBA), tennis
one (both tours). Order here is display order. `kind` picks the client
renderer: all `margin` leagues share one payload shape
(docs/contract/CONTRACT.md, section 4), so a new one needs a module and an
entry here, nothing else.
"""
from __future__ import annotations

import importlib
from types import ModuleType

_NO_TOOLS = {"props": False, "parlays": False, "fantasy": False, "teasers": False}

SPORTS: dict[str, dict] = {
    "soccer": {"label": "Soccer", "kind": "soccer", "entity": "team",
               "leagues": [{"id": "soccer", "label": "Soccer", "module": None,
                            "tools": {**_NO_TOOLS, "props": True, "parlays": True, "fantasy": True}}]},
    "basketball": {"label": "Basketball", "kind": "margin", "entity": "team",
                   "leagues": [{"id": "nba", "label": "NBA", "module": "nba", "tools": {**_NO_TOOLS, "props": True}}]},
    "football": {"label": "Football", "kind": "margin", "entity": "team",
                 "leagues": [{"id": "nfl", "label": "NFL", "module": "nfl", "tools": {**_NO_TOOLS, "teasers": True}},
                             {"id": "cfb", "label": "College", "module": "cfb", "tools": dict(_NO_TOOLS)}]},
    "tennis": {"label": "Tennis", "kind": "tennis", "entity": "player",
               "leagues": [{"id": "tennis", "label": "Tennis", "module": "tennis", "tools": dict(_NO_TOOLS)}]},
}

_MODULES = {lg["id"]: lg["module"] for spec in SPORTS.values() for lg in spec["leagues"]}


def module(league_id: str) -> ModuleType:
    """The module behind a league's generic routes. KeyError for an unknown id
    and for soccer, whose routes live in app.py on top of data_store/model."""
    name = _MODULES[league_id]
    if name is None:
        raise KeyError(league_id)
    return importlib.import_module(f".{name}", __package__)


def module_leagues() -> list[str]:
    """Ids of the leagues that have a module of their own (everything but soccer)."""
    return [lid for lid, name in _MODULES.items() if name]


def listing() -> list[dict]:
    """Registry rows for GET /api/sports."""
    return [{"id": sid, "label": spec["label"], "kind": spec["kind"], "entity": spec["entity"],
             "leagues": [{k: v for k, v in lg.items() if k != "module"} for lg in spec["leagues"]]}
            for sid, spec in SPORTS.items()]
