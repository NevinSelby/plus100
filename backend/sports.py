"""The sport registry: the one list every route and client reads.

A sport is what the user picks; a league is what a route serves. Football is
one sport with two leagues (NFL and College), basketball has one (NBA), tennis
one (both tours). Order here is display order. `kind` picks the client
renderer: all `margin` leagues share one payload shape
(docs/contract/CONTRACT.md, section 4), so a new one needs a module and an
entry here, nothing else.
"""
from __future__ import annotations

import ctypes
import gc
import importlib
import threading
from types import ModuleType

_NO_TOOLS = {"props": False, "parlays": False, "teasers": False}

SPORTS: dict[str, dict] = {
    "soccer": {"label": "Soccer", "kind": "soccer", "entity": "team",
               "leagues": [{"id": "soccer", "label": "Soccer", "module": None,
                            "tools": {**_NO_TOOLS, "props": True, "parlays": True}}]},
    "basketball": {"label": "Basketball", "kind": "margin", "entity": "team",
                   "leagues": [{"id": "nba", "label": "NBA", "module": "nba", "tools": {**_NO_TOOLS, "props": True}}]},
    "football": {"label": "Football", "kind": "margin", "entity": "team",
                 "leagues": [{"id": "nfl", "label": "NFL", "module": "nfl", "tools": {**_NO_TOOLS, "props": True, "teasers": True}},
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


BUILD = threading.Lock()      # one heavy build at a time across the whole process: the host has 512 MB


def release_memory() -> None:
    """Hand the memory a build used and freed back to the system (on Linux the
    allocator otherwise keeps it, and several builds add up to the host's limit)."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass                      # not glibc: nothing to trim


def ready(league_id: str) -> ModuleType:
    """A league's module with its model built. Builds are serialised and each
    one releases its working memory before the next request is served."""
    mod = module(league_id)
    if mod._model is None:
        with BUILD:
            if mod._model is None:
                mod.model()
                release_memory()
    return mod


def module_leagues() -> list[str]:
    """Ids of the leagues that have a module of their own (everything but soccer)."""
    return [lid for lid, name in _MODULES.items() if name]


def listing() -> list[dict]:
    """Registry rows for GET /api/sports."""
    return [{"id": sid, "label": spec["label"], "kind": spec["kind"], "entity": spec["entity"],
             "leagues": [{k: v for k, v in lg.items() if k != "module"} for lg in spec["leagues"]]}
            for sid, spec in SPORTS.items()]
