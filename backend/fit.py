"""Fit every league offline and store the result beside its data.

The slow work (parameter searches, walk-forward replays, the tennis rating
walk) takes seconds on a laptop and minutes on a small host, so the server
never does it: it loads these files and only replays ratings. Run before a
deploy, from the repository root:

    python -m backend.fit
"""
import json
import time

from . import sports

if __name__ == "__main__":
    for league in sports.module_leagues():
        mod = sports.module(league)
        t = time.time()
        mod.FIT_FILE.write_text(json.dumps(mod.fit_all(), default=float))
        print(f"{league}: fitted in {time.time() - t:.1f}s -> {mod.FIT_FILE.name} ({mod.FIT_FILE.stat().st_size // 1024} KB)")
