"""NBA player props: walk-forward evaluation of the product's projection method.

Research prototype for docs/research/nba-market-study.md. The product's own
blend (backend/nba._blend_stats) is called directly; the team model that scales
a player's averages to the matchup comes from nba_market_eval.walk_forward.

  .venv/bin/python docs/research/nba_props_eval.py <logs_dir>

<logs_dir> holds leaders_<season>.json and log_<athlete>_<season>.json as
written by docs/research/nba_props_fetch.py (ESPN team leaders and game logs).

Every projection for a game uses only games played before it. Who is
evaluated follows the product's own rule without hindsight: for each team and
game, the eight players on the team with the most minutes a game BEFORE that
game (this season to date, last season before a first game), whether or not
they then played; those of the eight who played are evaluated (a player who
sat out has no line and no result, and nobody is promoted in his place, as in
the product). "On the team" = in the pool (the twelve players per franchise
with the most minutes a game on ESPN's leaders list) with a game for that team
on or before the date and another on or after it. What cannot be reproduced:
the injury report on the day (ESPN keeps no history), so the injury term of the
team projection is absent.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
from backend import nba  # noqa: E402
import nba_market_eval as me  # noqa: E402

LOGS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "nba" / "props_logs"
PROP_LINES = ROOT / "data" / "nba" / "prop_lines.csv.gz"       # written by nba_proplines_backfill.py
STATS = ("points", "rebounds", "assists", "threes")
KEY = {"points": "pts", "rebounds": "reb", "assists": "ast", "threes": "tpm", "minutes": "min"}
GRID = {"points": (-8, -6, -4, -2, 0, 2, 4, 6, 8), "rebounds": (-3, -2, -1, 0, 1, 2, 3),
        "assists": (-3, -2, -1, 0, 1, 2, 3), "threes": (-2, -1, 0, 1, 2)}
ncdf = me.ncdf
show, r2 = me.show, me.r2


# ------------------------------------------------------------------ data
def load_log(aid: str, season: int) -> list[dict]:
    """Regular season and playoffs, games actually played, oldest first, in
    the product's own shape (espn.nba_gamelog) plus the fields the study needs."""
    f = LOGS / f"log_{aid}_{season}.json"
    if not f.exists():
        return []
    out = []
    for r in json.loads(f.read_text()):
        if r["kind"] == "pre" or not (r["min"] or 0) > 0 or r["pts"] is None or r["tpm"] is None:
            continue
        out.append({"date": r["date"], "dt": r["dt"], "eid": r["eid"], "kind": r["kind"], "home": r["home"],
                    "team": r["team"], "opp": r["opp"], "minutes": r["min"], "points": r["pts"],
                    "rebounds": r["reb"], "assists": r["ast"], "threes": r["tpm"],
                    "fga": r["fga"], "tpa": r["tpa"], "fta": r["fta"]})
    out.sort(key=lambda g: g["dt"] or g["date"])
    return out


def sample(season: int, per_team: int = 12, min_games: int = 5) -> list[tuple]:
    """(athlete id, minutes a game) for the per_team players with the most
    minutes a game on each franchise's ESPN leaders list, each player once."""
    L = json.loads((LOGS / f"leaders_{season}.json").read_text())
    out, seen = [], set()
    for tid, cats in L.items():
        k = 0
        for aid, mpg in sorted(cats.get("minutesPerGame", []), key=lambda x: -x[1]):
            if aid in seen or not aid:
                continue
            lg = [g for g in load_log(aid, season) if g["kind"] == "reg"]
            if len(lg) < min_games:
                continue
            seen.add(aid); out.append((aid, mpg)); k += 1
            if k == per_team:
                break
    return out


# ------------------------------------------------------------------ projections
def ew_matrix(n: int, hl: float) -> np.ndarray:
    """W[i, j] = weight of game j in the projection of game i (j < i)."""
    i, j = np.indices((n, n))
    W = 0.5 ** ((i - 1 - j) / hl)
    return np.where(j < i, W, 0.0)


def records(season: int, games_by_id: dict, per_team: int = 12, min_games: int = 5, live: bool = True) -> list[dict]:
    """One record per player-game of `season` with the product's projection
    and everything the alternatives need. live=True keeps, per team and game,
    the eight players with the most minutes a game before that game (the
    product's rotation rule); live=False keeps the whole pool (hindsight)."""
    recs = []
    clamp = lambda f: max(1 - nba.FACTOR_CAP, min(1 + nba.FACTOR_CAP, f))
    hist: dict[str, tuple] = {}        # athlete -> (game datetimes, teams, minutes, last season's minutes a game)
    for aid, mpg in sample(season, per_team, min_games):
        cur_all, prev = load_log(aid, season), load_log(aid, season - 1)
        hist[aid] = ([g["dt"] or g["date"] for g in cur_all], [g["team"] for g in cur_all],
                     np.cumsum([0.0] + [g["minutes"] for g in cur_all]),
                     float(np.mean([g["minutes"] for g in prev])) if prev else 0.0)
        n = len(cur_all)
        X = np.array([[g[k] for k in STATS + ("minutes",)] for g in cur_all], dtype=float)
        Xp = np.array([[g[k] for k in STATS + ("minutes",)] for g in prev], dtype=float) if prev else np.zeros((0, 5))
        for i, g in enumerate(cur_all):
            game = games_by_id.get(g["eid"])
            if game is None or game.get("mu_prod") is None or game.get("tot_prod") is None:
                continue                              # All-Star exhibitions and anything outside the team model
            cur = cur_all[:i]
            pv = prev if len(cur) < 40 else []        # the product stops reading last season at 40 games
            if len(cur) + len(pv) < 5:
                continue
            st = nba._blend_stats(cur, pv)
            tot, mu = game["tot_prod"], game["mu_prod"]
            is_home = game["home_id"] == g["team"] if game.get("home_id") else g["home"]
            proj = (tot + mu) / 2 if is_home else (tot - mu) / 2
            off = game["off_h"] if is_home else game["off_a"]
            f_team, f_pace = clamp(proj / off), clamp(tot / game["lg_total"])
            mkt_pts = None
            if game["spread"] is not None and game["tline"] is not None:
                mkt_pts = (game["tline"] - game["spread"]) / 2 if is_home else (game["tline"] + game["spread"]) / 2
            last10 = np.vstack([Xp, X[:i]])[-10:]
            rec = {"aid": aid, "mpg": mpg, "eid": g["eid"], "team": g["team"], "home": is_home, "kind": g["kind"],
                   "season": season, "date": g["date"], "dt": g["dt"] or g["date"], "i": i, "n_cur": len(cur), "n_prev": len(prev),
                   "f_team": f_team, "f_pace": f_pace, "f_team_raw": proj / off,
                   "f_mkt": (mkt_pts / off) if mkt_pts else None,
                   "abs_spread": abs(game["spread"]) if game["spread"] is not None else None,
                   "fav": (None if game["spread"] is None else (game["spread"] < 0) == is_home),
                   "b2b": game.get("b2b_h" if is_home else "b2b_a"),
                   "min_proj": st["minutes"][0], "min_act": g["minutes"],
                   "mpg_before": float(X[:i, 4].mean()) if i >= 1 else (float(Xp[:, 4].mean()) if len(Xp) else 0.0),
                   "min_last3": float(X[max(0, i - 3):i, 4].mean()) if i >= 1 else None,
                   "std_mean": {k: (float(X[:i, j].mean()) if i >= 1 else float(Xp[:, j].mean()) if len(Xp) else None)
                                for j, k in enumerate(STATS)},
                   "last10": {k: float(last10[:, j].mean()) for j, k in enumerate(STATS)},
                   "base": {k: st[k][0] for k in STATS}, "base_sd": {k: st[k][1] for k in STATS},
                   "act": {k: g[k] for k in STATS}}
            rec["mean"] = {k: rec["base"][k] * (f_pace if k == "rebounds" else f_team) for k in STATS}
            rec["sd_raw"] = {k: rec["base_sd"][k] * (f_pace if k == "rebounds" else f_team) for k in STATS}
            recs.append(rec)
    if live:
        import bisect
        on_team: dict[str, list] = {}  # team -> [(athlete, first game for it, last game for it)]
        for aid, (dts, teams, _, _) in hist.items():
            for t in set(teams):
                own = [d for d, tt in zip(dts, teams) if tt == t]
                on_team.setdefault(t, []).append((aid, own[0], own[-1]))
        rotation: dict[tuple, set] = {}
        for r in recs:
            key = (r["team"], r["eid"])
            if key in rotation:
                continue
            cands = []
            for aid, first, last in on_team.get(r["team"], []):
                if not (first <= r["dt"] <= last):
                    continue
                dts, _, cum, prev_mpg = hist[aid]
                k = bisect.bisect_left(dts, r["dt"])           # games this season before this one
                cands.append((cum[k] / k if k else prev_mpg, aid))
            rotation[key] = {a for _, a in sorted(cands, reverse=True)[:nba.ROTATION]}
        recs = [r for r in recs if r["aid"] in rotation[(r["team"], r["eid"])]]
    # the product floors each spread at the median spread for that stat across the two rotations of the game
    by_game: dict[str, list] = {}
    for r in recs:
        by_game.setdefault(r["eid"], []).append(r)
    for rs in by_game.values():
        floors = {k: float(np.median([r["sd_raw"][k] for r in rs])) for k in STATS}
        for r in rs:
            r["sd"] = {k: max(r["sd_raw"][k], floors[k], 1e-6) for k in STATS}
            r["n_in_game"] = len(rs)
    return recs


def alt_projections(season: int, games_by_id: dict, grid: list[tuple]) -> dict:
    """Alternatives in the product's own form (exponentially weighted mean of
    this season, shrunk toward last season's as n / (n + prior games)), for a
    grid of (half-life, prior games, stop reading last season at 40 games).
    Returns {(aid, eid): {combo: [4 means]}} for the same player-games."""
    out: dict = {}
    for aid, _ in sample(season):
        cur_all, prev = load_log(aid, season), load_log(aid, season - 1)
        n = len(cur_all)
        X = np.array([[g[k] for k in STATS + ("minutes",)] for g in cur_all], dtype=float)
        Xp = np.array([[g[k] for k in STATS + ("minutes",)] for g in prev], dtype=float) if prev else np.zeros((0, 5))
        cache: dict = {}
        for hl, pg, cut in grid:
            if hl not in cache:
                W = ew_matrix(n, hl)
                s = W.sum(1, keepdims=True)
                cm = np.divide(W @ X, s, out=np.zeros((n, 5)), where=s > 0)
                wp = 0.5 ** ((len(Xp) - 1 - np.arange(len(Xp))) / hl) if len(Xp) else None
                pm = (wp[:, None] * Xp).sum(0) / wp.sum() if len(Xp) else None
                cache[hl] = (cm, pm)
            cm, pm = cache[hl]
            for i, g in enumerate(cur_all):
                if g["eid"] not in games_by_id:
                    continue
                if pm is None and i == 0:
                    continue
                use_prev = pm is not None and not (cut and i >= 40)
                if i == 0:
                    m = pm
                elif use_prev:
                    w = i / (i + pg) if pg > 0 else 1.0
                    m = w * cm[i] + (1 - w) * pm
                else:
                    m = cm[i]
                out.setdefault((aid, g["eid"]), {})[(hl, pg, cut)] = m
    return out


def rate_projections(season: int, games_by_id: dict, grid: list[tuple]) -> dict:
    """Minutes times per-minute rate: minutes with a short half-life, the rate
    (stat per minute) with a long one, each shrunk toward last season with the
    given number of prior games. grid = (minutes half-life, rate half-life,
    prior games for minutes, prior games for the rate)."""
    out: dict = {}
    for aid, _ in sample(season):
        cur_all, prev = load_log(aid, season), load_log(aid, season - 1)
        n = len(cur_all)
        X = np.array([[g[k] for k in STATS + ("minutes",)] for g in cur_all], dtype=float)
        Xp = np.array([[g[k] for k in STATS + ("minutes",)] for g in prev], dtype=float) if prev else np.zeros((0, 5))
        for hm, hr, pgm, pgr in grid:
            Wm, Wr = ew_matrix(n, hm), ew_matrix(n, hr)
            sm = Wm.sum(1)
            cur_min = np.divide(Wm @ X[:, 4], sm, out=np.zeros(n), where=sm > 0)
            num, den = Wr @ X[:, :4], Wr @ X[:, 4]
            if len(Xp):
                wpm = 0.5 ** ((len(Xp) - 1 - np.arange(len(Xp))) / hm)
                wpr = 0.5 ** ((len(Xp) - 1 - np.arange(len(Xp))) / hr)
                p_min = float((wpm * Xp[:, 4]).sum() / wpm.sum())
                p_rate = (wpr[:, None] * Xp[:, :4]).sum(0) / (wpr * Xp[:, 4]).sum()
            for i, g in enumerate(cur_all):
                if g["eid"] not in games_by_id:
                    continue
                if i == 0 and not len(Xp):
                    continue
                if len(Xp):
                    wm = i / (i + pgm) if pgm > 0 else (1.0 if i else 0.0)
                    mins = wm * cur_min[i] + (1 - wm) * p_min
                    # prior for the rate enters as pseudo-minutes at last season's rate
                    eff_n = Wr[i].sum()
                    pseudo = pgr * p_min * (1.0 if eff_n > 0 else 1.0)
                    rate = (num[i] + pseudo * p_rate * 1.0) / (den[i] + pseudo) if (den[i] + pseudo) > 0 else p_rate
                else:
                    mins = cur_min[i]
                    rate = num[i] / den[i] if den[i] > 0 else np.zeros(4)
                out.setdefault((aid, g["eid"]), {})[(hm, hr, pgm, pgr)] = np.append(rate * mins, mins)
    return out


# ------------------------------------------------------------------ distributions
def pois_sf(line: float, mu: float) -> float:
    """P(X > line) for Poisson(mu), line a half-integer."""
    k = int(math.floor(line))
    p = c = math.exp(-mu)
    for j in range(1, k + 1):
        p *= mu / j
        c += p
    return max(0.0, 1.0 - c)


def nb_pmf(k: int, mu: float, r: float) -> float:
    p = r / (r + mu)
    return math.exp(math.lgamma(k + r) - math.lgamma(r) - math.lgamma(k + 1) + r * math.log(p) + k * math.log(1 - p))


def nb_sf(line: float, mu: float, r: float) -> float:
    k = int(math.floor(line))
    return max(0.0, 1.0 - sum(nb_pmf(j, mu, r) for j in range(0, k + 1)))


def r_of(kind: str, mu: float, par: float) -> float:
    """NB1: variance = par * mu (par > 1). NB2: variance = mu + mu^2 / par."""
    return mu / (par - 1.0) if kind == "nb1" else par


def logpmf(dist: str, y: int, mu: float, par: float | None = None) -> float:
    if dist == "poisson":
        return -mu + y * math.log(mu) - math.lgamma(y + 1)
    if dist in ("nb1", "nb2"):
        return math.log(max(nb_pmf(y, mu, r_of(dist, mu, par)), 1e-300))
    # normal with sd = par, discretised to the integer, mass below zero lumped at 0
    lo = -1e9 if y == 0 else (y - 0.5 - mu) / par
    return math.log(max(ncdf((y + 0.5 - mu) / par) - (0.0 if y == 0 else ncdf(lo)), 1e-300))


def p_over(dist: str, line: float, mu: float, par: float | None = None) -> float:
    if dist == "poisson":
        return pois_sf(line, mu)
    if dist in ("nb1", "nb2"):
        return nb_sf(line, mu, r_of(dist, mu, par))
    return 1 - ncdf((line - mu) / par)


def skew_sf(line: float, mu: float, sd: float, skew: float) -> float:
    """P(X > line) for a normal curve with the first skewness correction
    (Edgeworth): the centre moves toward the median, the tails are unchanged."""
    z = (line - mu) / sd
    cdf = ncdf(z) - skew / 6.0 * (z * z - 1.0) * math.exp(-z * z / 2.0) / math.sqrt(2.0 * math.pi)
    return min(1.0, max(0.0, 1.0 - cdf))


def fit_dispersion(recs: list[dict], stat: str, mean_key: str = "mean") -> dict:
    """Per-stat dispersion by maximum likelihood on a grid: NB1 (variance =
    phi * mean), NB2 (variance = mean + mean^2 / r) and a normal whose sd is
    sqrt(phi_n * mean)."""
    rows = [(int(r["act"][stat]), r[mean_key][stat]) for r in recs if r[mean_key][stat] >= nba.MIN_PROP_MEAN]
    best = {}
    for kind, grid in (("nb1", np.arange(1.02, 6.01, 0.02)), ("nb2", np.exp(np.linspace(math.log(0.5), math.log(400), 140)))):
        ll = [sum(logpmf(kind, y, mu, float(p)) for y, mu in rows) for p in grid]
        best[kind] = float(grid[int(np.argmax(ll))])
    y = np.array([a for a, _ in rows], dtype=float); mu = np.array([m for _, m in rows])
    best["pearson_phi"] = float(((y - mu) ** 2 / mu).mean())
    grid = np.arange(0.6, 6.01, 0.02)
    ll = [sum(logpmf("normal", int(a), m, math.sqrt(p * m)) for a, m in rows) for p in grid]
    best["normal_phi"] = float(grid[int(np.argmax(ll))])
    # variance as a straight line in the mean: squared miss regressed on the projected mean
    b, _, _ = me.ols(np.column_stack([np.ones(len(mu)), mu]), (y - mu) ** 2)
    best["curve"] = (float(b[0]), float(b[1]))
    z = (y - mu) / np.sqrt(np.maximum(b[0] + b[1] * mu, 0.05))
    best["skew"] = float(((z - z.mean()) ** 3).mean() / z.std() ** 3)
    return best


def curve_sd(disp_k: dict, mu: float) -> float:
    a, b = disp_k["curve"]
    return math.sqrt(max(a + b * mu, 0.05))


# ------------------------------------------------------------------ report
def mae_table(recs: list[dict], alts: dict, rates: dict, title: str, combos: dict, rate_combo=None) -> None:
    rows = []
    for k_i, k in enumerate(STATS):
        act = np.array([r["act"][k] for r in recs])
        col = lambda f: np.array([f(r) for r in recs], dtype=float)
        e = lambda pred: float(np.abs(pred - act).mean())
        row = {"stat": k, "player_games": len(recs), "mean_actual": r2(act.mean()),
               "product": r2(e(col(lambda r: r["mean"][k])), 3),
               "product_no_matchup_scaling": r2(e(col(lambda r: r["base"][k])), 3),
               "season_to_date_mean": r2(e(col(lambda r: r["std_mean"][k])), 3),
               "last_10_mean": r2(e(col(lambda r: r["last10"][k])), 3)}
        for lab, c in combos.items():
            row[lab] = r2(e(col(lambda r: alts[(r["aid"], r["eid"])][c][k_i])), 3)
        if rate_combo:
            row["minutes_x_rate"] = r2(e(col(lambda r: rates[(r["aid"], r["eid"])][rate_combo][k_i])), 3)
        row["product_bias"] = r2(float((col(lambda r: r["mean"][k]) - act).mean()), 3)
        rows.append(row)
    show(rows, title)


def calibration(recs: list[dict], disp: dict, title: str, nearest_only: bool, scale: dict | None = None, quiet: bool = False) -> dict:
    """Reliability of P(over) per stat and distribution. Lines: the half-point
    nearest the projection (floor(mean) + 0.5, the product's own line) or a
    grid of half-points around it."""
    bins = [(0, .1), (.1, .2), (.2, .3), (.3, .4), (.4, .45), (.45, .5), (.5, .55), (.55, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1.01)]
    summary = {}
    if scale:
        recs = [{**r, "mean": {k: r["mean"][k] * scale[k] for k in STATS}} for r in recs]
    for k in STATS:
        dists = {"normal (product sd)": lambda L, r: p_over("normal", L, r["mean"][k], r["sd"][k]),
                 "poisson": lambda L, r: p_over("poisson", L, r["mean"][k]),
                 "neg. binomial, var = phi * mean": lambda L, r: p_over("nb1", L, r["mean"][k], disp[k]["nb1"]),
                 "neg. binomial, var = mean + mean^2 / r": lambda L, r: p_over("nb2", L, r["mean"][k], disp[k]["nb2"]),
                 "normal, own sd without the floor": lambda L, r: p_over("normal", L, r["mean"][k], max(r["sd_raw"][k], 1e-6)),
                 "normal, var = a + b * mean": lambda L, r: p_over("normal", L, r["mean"][k], curve_sd(disp[k], r["mean"][k])),
                 "same with the skew term": lambda L, r: skew_sf(L, r["mean"][k], curve_sd(disp[k], r["mean"][k]), disp[k]["skew"])}
        P = {d: [] for d in dists}; Y = []
        for r in recs:
            mu = r["mean"][k]
            if mu < nba.MIN_PROP_MEAN:
                continue
            L0 = math.floor(mu) + 0.5
            for d in ((0,) if nearest_only else GRID[k]):
                L = L0 + d
                if L < 0.5:
                    continue
                Y.append(1.0 if r["act"][k] > L else 0.0)
                for name, f in dists.items():
                    P[name].append(f(L, r))
        Y = np.array(Y)
        rows = []
        for lo, hi in bins:
            row = {"predicted_over": f"{int(lo * 100)} to {int(min(hi, 1) * 100)}%"}
            for name in dists:
                p = np.array(P[name]); m = (p >= lo) & (p < hi)
                row[name] = f"{100 * Y[m].mean():.1f}% (said {100 * p[m].mean():.1f}%, n {int(m.sum())})" if m.sum() >= 40 else f"n {int(m.sum())}"
            rows.append(row)
        if not quiet:
            show(rows, f"{title}: {k}")
        srow = []
        for name in dists:
            p = np.clip(np.array(P[name]), 1e-6, 1 - 1e-6)
            ece = sum(abs(Y[(p >= lo) & (p < hi)].mean() - p[(p >= lo) & (p < hi)].mean()) * ((p >= lo) & (p < hi)).sum()
                      for lo, hi in bins if ((p >= lo) & (p < hi)).sum()) / len(p)
            # calibration slope: logistic regression of the outcome on logit(p) by Newton steps
            x = np.log(p / (1 - p)); a = 0.0; b = 1.0
            for _ in range(30):
                q = 1 / (1 + np.exp(-(a + b * x))); w = q * (1 - q)
                g0, g1 = (Y - q).sum(), ((Y - q) * x).sum()
                h00, h01, h11 = w.sum(), (w * x).sum(), (w * x * x).sum()
                det = h00 * h11 - h01 * h01
                if abs(det) < 1e-9:
                    break
                a += (h11 * g0 - h01 * g1) / det; b += (h00 * g1 - h01 * g0) / det
            conf = (p >= 0.55) | (p <= 0.45)
            side = np.where(p >= 0.5, Y, 1 - Y); ps = np.where(p >= 0.5, p, 1 - p)
            b60 = (ps >= 0.575) & (ps < 0.625)
            srow.append({"distribution": name, "calls": len(p), "brier": r2(((p - Y) ** 2).mean(), 4),
                         "log_loss": r2(-(Y * np.log(p) + (1 - Y) * np.log(1 - p)).mean(), 4),
                         "calibration_error": r2(100 * ece, 2), "slope": r2(b, 3),
                         "calls_of_57.5_to_62.5": int(b60.sum()),
                         "said": r2(100 * ps[b60].mean(), 1) if b60.sum() else None,
                         "right": r2(100 * side[b60].mean(), 1) if b60.sum() else None,
                         "calls_55_plus": int(conf.sum()),
                         "said_55": r2(100 * ps[conf].mean(), 1) if conf.sum() else None,
                         "right_55": r2(100 * side[conf].mean(), 1) if conf.sum() else None})
        show(srow, f"{title}: {k}, summary (calibration error = mean absolute gap in percentage points; slope 1 = honest, below 1 = overconfident)")
        summary[k] = srow
    return summary


def log_scores(recs: list[dict], disp: dict, title: str) -> None:
    rows = []
    for k in STATS:
        rs = [r for r in recs if r["mean"][k] >= nba.MIN_PROP_MEAN]
        f = lambda fn: r2(float(np.mean([fn(r) for r in rs])), 4)
        z = np.array([(r["act"][k] - r["mean"][k]) / r["sd"][k] for r in rs])
        res = np.array([r["act"][k] - r["mean"][k] for r in rs]); mu = np.array([r["mean"][k] for r in rs])
        rows.append({"stat": k, "player_games": len(rs),
                     "normal_product_sd": f(lambda r: logpmf("normal", int(r["act"][k]), r["mean"][k], r["sd"][k])),
                     "poisson": f(lambda r: logpmf("poisson", int(r["act"][k]), r["mean"][k])),
                     "nb_var_phi_mean": f(lambda r: logpmf("nb1", int(r["act"][k]), r["mean"][k], disp[k]["nb1"])),
                     "nb_var_mean_plus_sq": f(lambda r: logpmf("nb2", int(r["act"][k]), r["mean"][k], disp[k]["nb2"])),
                     "normal_own_sd_no_floor": f(lambda r: logpmf("normal", int(r["act"][k]), r["mean"][k], max(r["sd_raw"][k], 1e-6))),
                     "normal_var_a_plus_b_mean": f(lambda r: logpmf("normal", int(r["act"][k]), r["mean"][k], curve_sd(disp[k], r["mean"][k]))),
                     "sd_of_z_product": r2(z.std(), 3), "share_abs_z_over_2_pct": r2(100 * (np.abs(z) > 2).mean(), 1),
                     "variance_over_mean": r2(float((res ** 2 / mu).mean()), 2),
                     "skewness_of_residual": r2(float(((res - res.mean()) ** 3).mean() / res.std() ** 3), 2),
                     "zero_pct": r2(100 * np.mean([r["act"][k] == 0 for r in rs]), 1)})
    show(rows, title)


def _teammates(recs: list[dict], R: list[dict], label: str = "") -> None:
    """recs = the whole pool (who played is read from it, not from the eight evaluated);
    a leading teammate is one of the three with the most minutes a game before the date."""
    by_team_game: dict = {}
    for r in recs:
        by_team_game.setdefault((r["team"], r["eid"]), set()).add(r["aid"])
    # a team's leading players at each date: the three sampled players with the most minutes a game who
    # have played for it in the previous 21 days
    hist: dict = {}
    for r in sorted(recs, key=lambda r: r["date"]):
        hist.setdefault(r["team"], []).append((r["date"], r["aid"], r["mpg_before"]))
    import datetime as dt
    rows_by = {0: [], 1: [], 2: []}
    for r in R:
        d = dt.date.fromisoformat(r["date"])
        recent = {a: m for (ds, a, m) in hist[r["team"]] if 0 < (d - dt.date.fromisoformat(ds)).days <= 21 and a != r["aid"]}
        top = sorted(recent, key=lambda a: -recent[a])[:3]
        if len(top) < 3:
            continue
        out_n = sum(1 for a in top if a not in by_team_game[(r["team"], r["eid"])])
        rows_by[min(out_n, 2)].append(r)
    rows = []
    for nn, rs in rows_by.items():
        if len(rs) < 50:
            continue
        row = {"leading_teammates_missing": f"{nn}{'+' if nn == 2 else ''}", "player_games": len(rs),
               "minutes_miss": r2(np.mean([r["min_act"] - r["min_proj"] for r in rs]))}
        for k in STATS:
            v = np.array([r["act"][k] - r["mean"][k] for r in rs])
            row[f"{k}_miss"] = f"{v.mean():+.2f} (se {v.std() / math.sqrt(len(v)):.2f})"
            row[f"{k}_miss_pct_of_mean"] = r2(100 * v.mean() / np.mean([r["mean"][k] for r in rs]), 1)
        rows.append(row)
    show(rows, f"M4. When a team's three leading-minutes players (other than the player) sit out: actual minus projected{label}")


def role_change_fix(tune: list[dict], ev: list[dict]) -> None:
    """Last three games' minutes against the projected minutes: the slope is
    fitted on the tuning season and applied to the evaluation season, every
    stat scaled with the corrected minutes."""
    ok = lambda r: r["kind"] == "reg" and r["min_last3"] is not None and r["n_cur"] >= 5 and r["min_proj"] > 0
    T, E = [r for r in tune if ok(r)], [r for r in ev if ok(r)]
    gap = lambda rs: np.array([r["min_last3"] - r["min_proj"] for r in rs])
    miss = lambda rs: np.array([r["min_act"] - r["min_proj"] for r in rs])
    c = float((gap(T) @ miss(T)) / (gap(T) @ gap(T)))
    ce = float((gap(E) @ miss(E)) / (gap(E) @ gap(E)))
    g = gap(E); mp = np.array([r["min_proj"] for r in E]); adj = mp + c * g
    rows = []
    for lab, m in (("all", np.ones(len(E), bool)), ("last three within 3 minutes of the projection", np.abs(g) < 3),
                   ("3 to 6 minutes apart", (np.abs(g) >= 3) & (np.abs(g) < 6)), ("6 or more minutes apart", np.abs(g) >= 6)):
        row = {"player_games": lab, "n": int(m.sum()), "share_pct": r2(100 * m.mean(), 1),
               "minutes_mae_product": r2(np.abs(miss(E))[m].mean(), 3),
               "minutes_mae_corrected": r2(np.abs(np.array([r["min_act"] for r in E]) - adj)[m].mean(), 3)}
        for k in STATS:
            act = np.array([r["act"][k] for r in E]); mu = np.array([r["mean"][k] for r in E])
            row[f"{k}_mae_product"] = r2(np.abs(act - mu)[m].mean(), 3)
            row[f"{k}_mae_corrected"] = r2(np.abs(act - mu * adj / mp)[m].mean(), 3)
        rows.append(row)
    show(rows, f"M2b. Role-change correction: minutes = projection + {c:.2f} * (last three games minus projection); slope fitted on the "
               f"tuning season ({len(T)} player-games; the evaluation season's own slope is {ce:.2f}), applied to the evaluation season")


def minutes_study(recs: list[dict], pool: list[dict], label: str = "", only_m4: bool = False) -> None:
    R = [r for r in recs if r["kind"] == "reg"]
    mres = np.array([r["min_act"] - r["min_proj"] for r in R])
    if only_m4:
        _teammates(pool, R, label)
        return
    print(f"\nminutes: projected (product blend) vs actual on {len(R)} player-games: MAE {np.abs(mres).mean():.2f}, "
          f"sd {mres.std():.2f}, bias {mres.mean():+.2f}; within 3 minutes {100 * (np.abs(mres) <= 3).mean():.0f}%, "
          f"off by 8+ {100 * (np.abs(mres) >= 8).mean():.0f}%")
    rows = []
    for k in STATS:
        act = np.array([r["act"][k] for r in R]); mu = np.array([r["mean"][k] for r in R])
        res = act - mu
        rate = mu / np.array([r["min_proj"] for r in R])
        x = rate * mres                                   # what the minutes miss alone would explain
        c = float((x @ res) / (x @ x))
        oracle = mu * np.array([r["min_act"] / r["min_proj"] for r in R])
        rows.append({"stat": k, "mae_product": r2(np.abs(res).mean(), 3), "mae_if_minutes_were_known": r2(np.abs(act - oracle).mean(), 3),
                     "share_of_error_variance_from_minutes_pct": r2(100 * (1 - ((res - c * x) ** 2).mean() / (res ** 2).mean()), 1),
                     "corr_residual_with_minutes_miss": r2(float(np.corrcoef(res, mres)[0, 1]), 3),
                     "stat_change_per_extra_minute_vs_own_rate": r2(c, 2)})
    show(rows, "M1. How much of the projection error is minutes (hindsight: actual minutes are not known before tip-off)")
    # predictable part 1: recent minutes differ from the weighted projection
    Rr = [r for r in R if r["min_last3"] is not None and r["n_cur"] >= 5]
    d3 = np.array([r["min_last3"] - r["min_proj"] for r in Rr]); mr = np.array([r["min_act"] - r["min_proj"] for r in Rr])
    b = float((d3 @ mr) / (d3 @ d3))
    rows = []
    for lo, hi in ((-99, -6), (-6, -3), (-3, -1), (-1, 1), (1, 3), (3, 6), (6, 99)):
        m = (d3 >= lo) & (d3 < hi)
        if m.sum() < 30:
            continue
        row = {"last3_minutes_minus_projection": f"{lo} to {hi}".replace("-99", "below").replace("99", "above"), "player_games": int(m.sum()),
               "mean_minutes_miss": r2(mr[m].mean())}
        for k in STATS:
            row[f"{k}_miss"] = r2(np.mean([r["act"][k] - r["mean"][k] for r, mm in zip(Rr, m) if mm]))
        rows.append(row)
    show(rows, f"M2. Role changes: last three games' minutes against the product's projected minutes (slope of the minutes miss on the gap: {b:.2f})")
    # predictable part 2: blowouts, by the closing spread
    rows = []
    St = [r for r in R if r["abs_spread"] is not None and r["min_proj"] >= 30]
    for lo, hi in ((0, 4), (4, 8), (8, 12), (12, 40)):
        for fav in (True, False):
            rs = [r for r in St if lo <= r["abs_spread"] < hi and r["fav"] == fav]
            if len(rs) < 50:
                continue
            rows.append({"closing_spread": f"{lo} to {hi}", "side": "favourite" if fav else "underdog", "player_games": len(rs),
                         "minutes_miss": r2(np.mean([r["min_act"] - r["min_proj"] for r in rs])),
                         "points_miss": r2(np.mean([r["act"]["points"] - r["mean"]["points"] for r in rs])),
                         "se_points": r2(np.std([r["act"]["points"] - r["mean"]["points"] for r in rs]) / math.sqrt(len(rs))),
                         "rebounds_miss": r2(np.mean([r["act"]["rebounds"] - r["mean"]["rebounds"] for r in rs])),
                         "assists_miss": r2(np.mean([r["act"]["assists"] - r["mean"]["assists"] for r in rs]))})
    show(rows, "M3. Blowout risk: players projected for 30+ minutes, by the closing spread of their game")
    _teammates(pool, R, label)
    # back-to-back and home/away
    rows = []
    for lab, f in (("second night of a back-to-back", lambda r: r["b2b"] is True), ("rested", lambda r: r["b2b"] is False),
                   ("home", lambda r: r["home"]), ("away", lambda r: not r["home"])):
        rs = [r for r in R if f(r)]
        row = {"spot": lab, "player_games": len(rs), "minutes_miss": r2(np.mean([r["min_act"] - r["min_proj"] for r in rs]))}
        for k in STATS:
            v = np.array([r["act"][k] - r["mean"][k] for r in rs])
            row[f"{k}_miss"] = f"{v.mean():+.2f} (se {v.std() / math.sqrt(len(v)):.2f})"
        rows.append(row)
    show(rows, "M5. Back-to-backs and venue: actual minus projected")


def matchup_study(recs: list[dict]) -> None:
    R = [r for r in recs if r["kind"] == "reg"]
    rows = []
    for k in STATS:
        act = np.array([r["act"][k] for r in R]); base = np.array([r["base"][k] for r in R])
        f = np.array([r["f_pace"] if k == "rebounds" else r["f_team"] for r in R])
        x = base * (f - 1); y = act - base
        c = float((x @ y) / (x @ x)); se = float(np.sqrt(((y - c * x) ** 2).mean() / (x @ x)))
        row = {"stat": k, "player_games": len(R), "product_factor_coef": f"{c:.2f} (se {se:.2f})",
               "mean_abs_factor_move_pct": r2(100 * np.abs(f - 1).mean(), 2)}
        M = [r for r in R if r["f_mkt"] is not None]
        actm = np.array([r["act"][k] for r in M]); basem = np.array([r["base"][k] for r in M])
        fm = np.clip(np.array([r["f_mkt"] for r in M]), 0.8, 1.2)
        xm = basem * (fm - 1); ym = actm - basem
        cm = float((xm @ ym) / (xm @ xm)); sem = float(np.sqrt(((ym - cm * xm) ** 2).mean() / (xm @ xm)))
        fp = np.array([r["f_pace"] if k == "rebounds" else r["f_team"] for r in M])
        row.update({"market_team_total_factor_coef": f"{cm:.2f} (se {sem:.2f})", "games_with_line": len(M),
                    "mae_no_factor": r2(np.abs(ym).mean(), 3), "mae_product_factor": r2(np.abs(actm - basem * fp).mean(), 3),
                    "mae_market_factor": r2(np.abs(actm - basem * fm).mean(), 3),
                    "mae_market_factor_at_fitted_coef": r2(np.abs(actm - basem * (1 + cm * (fm - 1))).mean(), 3)})
        rows.append(row)
    show(rows, "P5. Is the matchup scaling earned? Coefficient 1 = the factor is right, 0 = it adds nothing "
               "(product factor: model team points / team scoring rate; market factor: closing implied team points / team scoring rate)")


# ------------------------------------------------------------------ against real prop lines
def load_prop_lines() -> dict:
    """(event, athlete, stat) -> the book's main line with both prices."""
    import csv
    import gzip
    out: dict = {}
    if not PROP_LINES.exists():
        return out
    with gzip.open(PROP_LINES, "rt") as fh:
        for r in csv.DictReader(fh):
            o, u = float(r["over_american"]), float(r["under_american"])
            po, pu = me.american_to_prob(o), me.american_to_prob(u)
            out[(r["espn_id"], r["athlete_id"], r["stat"])] = {
                "line": float(r["line"]), "p_over": po / (po + pu), "vig": po + pu - 1,
                "dec_over": me.american_to_dec(o), "dec_under": me.american_to_dec(u),
                "open": float(r["open_line"]) if r["open_line"] else None}
    return out


def _logit_fit(X: np.ndarray, y: np.ndarray):
    """Logistic regression by Newton steps: coefficients and standard errors."""
    b = np.zeros(X.shape[1])
    for _ in range(40):
        q = 1 / (1 + np.exp(-(X @ b)))
        H = X.T @ (X * (q * (1 - q))[:, None])
        step = np.linalg.solve(H, X.T @ (y - q))
        b += step
        if np.abs(step).max() < 1e-8:
            break
    return b, np.sqrt(np.diag(np.linalg.inv(H)))


def recommended_p_over(k: str, line: float, mean: float, disp: dict, level: dict) -> float:
    """The distribution the study recommends per stat: points on a normal curve
    whose variance is a line in the mean, with the skew term; the three count
    stats on a negative binomial with variance = phi * mean. The mean carries
    the level correction."""
    mu = mean * level[k]
    if k == "points":
        return skew_sf(line, mu, curve_sd(disp[k], mu), disp[k]["skew"])
    return p_over("nb1", line, mu, disp[k]["nb1"])


def market_study(recs: list[dict], lines: dict, disp: dict, level: dict, label: str, fitted_on: str) -> None:
    """The product's projection and the recommended distribution against the
    book's own closing prop line. disp and level come from the OTHER season."""
    logit = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6)))
    brier = lambda p, y: float(((p - y) ** 2).mean())
    ll = lambda p, y: float(-(y * np.log(np.clip(p, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-6, 1))).mean())
    ws = np.linspace(0, 1, 21)
    t1, t2, t3, t4 = [], [], [], []
    n_games = len({r["eid"] for r in recs if any((r["eid"], r["aid"], k) in lines for k in STATS)})
    print(f"\n\n# Against the book's own prop lines{label}: {n_games} games with a stored ESPN BET line for an evaluated player; "
          f"distribution parameters and level correction fitted on {fitted_on}")
    for k in STATS:
        M = [(r, lines[(r["eid"], r["aid"], k)]) for r in recs if (r["eid"], r["aid"], k) in lines and r["mean"][k] >= nba.MIN_PROP_MEAN]
        push = sum(1 for r, ln in M if r["act"][k] == ln["line"])
        M = [(r, ln) for r, ln in M if r["act"][k] != ln["line"]]
        if len(M) < 200:
            continue
        L = np.array([ln["line"] for _, ln in M]); act = np.array([r["act"][k] for r, _ in M], dtype=float)
        y = (act > L).astype(float)
        pm = np.array([ln["p_over"] for _, ln in M])
        mean = np.array([r["mean"][k] for r, _ in M])
        pp = np.array([p_over("normal", ln["line"], r["mean"][k], r["sd"][k]) for r, ln in M])
        pr = np.array([recommended_p_over(k, ln["line"], r["mean"][k], disp, level) for r, ln in M])
        do, du = np.array([ln["dec_over"] for _, ln in M]), np.array([ln["dec_under"] for _, ln in M])
        d = mean * level[k] - L
        w_pts = float((d @ (act - L)) / (d @ d)); se_pts = float(np.std(act - L - w_pts * d) / math.sqrt(d @ d))

        def best_w(pmod):
            sc = [ll(w * pm + (1 - w) * pmod, y) for w in ws]
            return float(ws[int(np.argmin(sc))]), sc

        wp, scp = best_w(pp); wr, scr = best_w(pr)
        bl, sel = _logit_fit(np.column_stack([np.ones(len(y)), logit(pm), logit(pr)]), y)
        t1.append({"stat": k, "lines": len(M), "players": len({r["aid"] for r, _ in M}), "pushes_dropped": push,
                   "median_book_margin_pct": r2(100 * float(np.median([ln["vig"] for _, ln in M])), 1),
                   "mean_line": r2(L.mean()), "mean_projection": r2(mean.mean()), "mean_actual": r2(act.mean()),
                   "over_rate_pct": r2(100 * y.mean(), 1), "book_over_pct (no margin)": r2(100 * pm.mean(), 1),
                   "mae_line": r2(np.abs(act - L).mean(), 3), "mae_projection": r2(np.abs(act - mean).mean(), 3),
                   "projection_vs_line_mean_abs_gap": r2(np.abs(mean - L).mean(), 3)})
        t2.append({"stat": k, "lines": len(M), "logloss_book": r2(ll(pm, y), 4), "logloss_product_normal": r2(ll(pp, y), 4),
                   "logloss_recommended": r2(ll(pr, y), 4), "logloss_coin": r2(math.log(2), 4),
                   "best_book_weight_beside_product": wp, "best_book_weight_beside_recommended": wr,
                   "logloss_at_0.75_recommended": r2(scr[15], 4),
                   "logit_coef_book": f"{bl[1]:.2f} (se {sel[1]:.2f})", "logit_coef_model": f"{bl[2]:.2f} (se {sel[2]:.2f})",
                   "weight_of_projection_beside_line (points of the stat)": f"{w_pts:.3f} (se {se_pts:.3f})"})
        # betting at the book's own prices
        for nm, pmod in (("product normal", pp), ("recommended", pr)):
            for w in (0.0, 0.5, 0.75):
                pb = w * pm + (1 - w) * pmod
                eo, eu = pb * do - 1, (1 - pb) * du - 1
                over_side = eo >= eu
                edge = np.where(over_side, eo, eu)
                won = np.where(over_side, y, 1 - y); dec = np.where(over_side, do, du); psaid = np.where(over_side, pb, 1 - pb)
                for thr in (0.0, 0.03, 0.06, 0.10):
                    m = edge > thr
                    if m.sum() < 30:
                        continue
                    ret = won[m] * dec[m] - 1
                    t3.append({"stat": k, "probability_from": nm, "book_weight": w, "edge_over_pct": int(thr * 100), "bets": int(m.sum()),
                               "share_of_lines_pct": r2(100 * m.mean(), 1), "over_share_pct": r2(100 * over_side[m].mean(), 0),
                               "said_win_pct": r2(100 * psaid[m].mean(), 1), "won_pct": r2(100 * won[m].mean(), 1),
                               "roi_pct": r2(100 * ret.mean(), 1), "roi_se": r2(100 * ret.std() / math.sqrt(m.sum()), 1)})
        blind_o, blind_u = (y * do - 1).mean(), ((1 - y) * du - 1).mean()
        t1[-1].update({"roi_every_over_pct": r2(100 * blind_o, 1), "roi_every_under_pct": r2(100 * blind_u, 1)})
        for lo, hi in ((0, .3), (.3, .4), (.4, .45), (.45, .5), (.5, .55), (.55, .6), (.6, .7), (.7, 1.01)):
            row = {"stat": k, "said_over": f"{int(lo * 100)} to {int(min(hi, 1) * 100)}%"}
            for nm, pmod in (("book (no margin)", pm), ("product normal", pp), ("recommended", pr)):
                m = (pmod >= lo) & (pmod < hi)
                row[nm] = f"{100 * y[m].mean():.1f}% (said {100 * pmod[m].mean():.1f}%, n {int(m.sum())})" if m.sum() >= 40 else f"n {int(m.sum())}"
            t4.append(row)
    show(t1, f"L1. The book's line, the projection and the result{label}")
    show(t2, f"L2. Over probability at the book's line: who is better, and the weight each deserves{label}")
    show(t4, f"L3. Calibration at the book's line{label}")
    show(t3, f"L4. Betting the model's side at the book's own prices{label} (ROI per unit staked)")


def main() -> None:
    games = me.load()
    me.rest_features(games)
    me.walk_forward(games)
    tid = {t["name"]: t["id"] for t in nba._team_info().values()}
    by_id = {}
    for g in games:
        g["home_id"] = tid.get(g["home"])
        by_id[g["espn_id"]] = g
    EVAL, TUNE = 2026, 2025
    print(f"# Player props study. Evaluation season {nba.season_label(EVAL)}, tuning season {nba.season_label(TUNE)}")
    rec = {s: records(s, by_id) for s in (TUNE, EVAL)}
    for s in (TUNE, EVAL):
        rs = rec[s]
        print(f"{nba.season_label(s)}: {len({r['aid'] for r in rs})} players from {len({r['team'] for r in rs})} franchises, "
              f"{len(rs)} projected player-games ({sum(1 for r in rs if r['kind'] == 'reg')} regular season, "
              f"{sum(1 for r in rs if r['kind'] == 'post')} playoffs); median sampled players per game "
              f"{int(np.median([r['n_in_game'] for r in rs]))}")

    hind = records(EVAL, by_id, per_team=8, min_games=20, live=False)
    rows = []
    for lab, rs in (("product rule: top eight by minutes a game before each game", [r for r in rec[EVAL] if r["kind"] == "reg"]),
                    ("hindsight: top eight by minutes a game over the whole season", [r for r in hind if r["kind"] == "reg"])):
        row = {"who_is_evaluated": lab, "players": len({r["aid"] for r in rs}), "player_games": len(rs),
               "minutes_bias (projected minus actual)": r2(np.mean([r["min_proj"] - r["min_act"] for r in rs]), 2)}
        for k in STATS:
            v = np.array([r["mean"][k] - r["act"][k] for r in rs])
            row[f"{k}_bias"] = f"{v.mean():+.3f} (se {v.std() / math.sqrt(len(v)):.3f})"
            row[f"{k}_mae"] = r2(np.abs(v).mean(), 3)
        rows.append(row)
    show(rows, f"P0. Who is evaluated matters: projection bias (projected minus actual), {nba.season_label(EVAL)} regular season")

    grid = [(hl, pg, cut) for hl in (6.0, 10.0, 15.0, 22.0, 30.0, 45.0, 1e9) for pg in (0.0, 6.0, 12.0, 20.0, 30.0, 45.0) for cut in (True, False)]
    rgrid = [(hm, hr, 12.0, pgr) for hm in (4.0, 6.0, 10.0, 15.0) for hr in (15.0, 30.0, 60.0, 1e9) for pgr in (6.0, 12.0, 25.0)]
    alts = {s: alt_projections(s, by_id, grid) for s in (TUNE, EVAL)}
    rates = {s: rate_projections(s, by_id, rgrid) for s in (TUNE, EVAL)}

    def sel(s, lo, hi=999):
        return [r for r in rec[s] if r["kind"] == "reg" and lo <= r["n_cur"] < hi and (r["aid"], r["eid"]) in alts[s]
                and (15.0, 12.0, True) in alts[s][(r["aid"], r["eid"])] and r["std_mean"]["points"] is not None]

    # ---- shrinkage: choose on the tuning season, report on the evaluation season
    def grid_mae(s, rs, table, combos):
        res = {}
        for c in combos:
            pred = np.array([table[(r["aid"], r["eid"])][c][:4] for r in rs]); act = np.array([[r["act"][k] for k in STATS] for r in rs])
            res[c] = np.abs(pred - act).mean(0)
        return res

    tune_rs, eval_rs = sel(TUNE, 0), sel(EVAL, 0)
    gm_t, gm_e = grid_mae(TUNE, tune_rs, alts[TUNE], grid), grid_mae(EVAL, eval_rs, alts[EVAL], grid)
    rows = []
    best_per_stat = {}
    for j, k in enumerate(STATS):
        c_best = min(grid, key=lambda c: gm_t[c][j])
        best_per_stat[k] = c_best
        prod = (15.0, 12.0, True)
        rows.append({"stat": k, "best_on_tuning_season (half-life, prior games, stop at 40)": f"{c_best[0]:g}, {c_best[1]:g}, {c_best[2]}".replace("1e+09", "none"),
                     "tuning_mae_best": r2(gm_t[c_best][j], 4), "tuning_mae_product_15_12_cut": r2(gm_t[prod][j], 4),
                     "eval_mae_best": r2(gm_e[c_best][j], 4), "eval_mae_product_15_12_cut": r2(gm_e[prod][j], 4),
                     "eval_gain_pct": r2(100 * (1 - gm_e[c_best][j] / gm_e[prod][j]), 2)})
    show(rows, f"S1. Shrinkage grid in the product's own form (no matchup scaling), chosen on {nba.season_label(TUNE)} "
               f"({len(tune_rs)} player-games), checked on {nba.season_label(EVAL)} ({len(eval_rs)})")
    # one setting for all stats: sum of MAE scaled by each stat's product MAE
    prod = (15.0, 12.0, True)
    score = lambda gm, c: float(np.mean(gm[c] / gm[prod]))
    ranked = sorted(grid, key=lambda c: score(gm_t, c))
    rows = [{"half_life": f"{c[0]:g}".replace("1e+09", "none"), "prior_games": c[1], "stop_reading_last_season_at_40": c[2],
             "tuning_mae_vs_product": r2(score(gm_t, c), 4), "eval_mae_vs_product": r2(score(gm_e, c), 4),
             **{f"eval_{k}": r2(gm_e[c][j], 3) for j, k in enumerate(STATS)},
             "eval_points_bias": r2(float(np.mean([alts[EVAL][(r["aid"], r["eid"])][c][0] - r["act"]["points"] for r in eval_rs])), 3),
             "eval_assists_bias": r2(float(np.mean([alts[EVAL][(r["aid"], r["eid"])][c][2] - r["act"]["assists"] for r in eval_rs])), 3)}
            for c in ranked[:6] + [prod]]
    show(rows, "S2. Best single settings (MAE relative to the product's 15 / 12 / stop-at-40, averaged over the four stats)")
    # half-life profile at prior 12 no cut, and prior profile at best half-life
    rows = [{"half_life": f"{hl:g}".replace("1e+09", "none"), **{f"tune_{k}": r2(gm_t[(hl, 12.0, False)][j], 3) for j, k in enumerate(STATS)},
             **{f"eval_{k}": r2(gm_e[(hl, 12.0, False)][j], 3) for j, k in enumerate(STATS)}} for hl in (6.0, 10.0, 15.0, 22.0, 30.0, 45.0, 1e9)]
    show(rows, "S3. Half-life profile (prior 12 games, last season kept all year)")
    bh = ranked[0][0]
    rows = [{"prior_games": pg, **{f"tune_{k}": r2(gm_t[(bh, pg, False)][j], 3) for j, k in enumerate(STATS)},
             **{f"eval_{k}": r2(gm_e[(bh, pg, False)][j], 3) for j, k in enumerate(STATS)}} for pg in (0.0, 6.0, 12.0, 20.0, 30.0, 45.0)]
    show(rows, f"S4. Prior-games profile at half-life {bh:g} (last season kept all year)".replace("1e+09", "none"))
    # early season: where the prior matters
    for lab, lo, hi in (("first 10 games of a player's season", 0, 10), ("games 11 to 40", 10, 40), ("after game 40", 40, 999)):
        t_rs, e_rs = sel(TUNE, lo, hi), sel(EVAL, lo, hi)
        gt, ge = grid_mae(TUNE, t_rs, alts[TUNE], grid), grid_mae(EVAL, e_rs, alts[EVAL], grid)
        cands = [prod, ranked[0], (bh, 6.0, False), (bh, 20.0, False), (bh, 45.0, False)]
        rows = [{"setting (half-life, prior, stop at 40)": f"{c[0]:g}, {c[1]:g}, {c[2]}".replace("1e+09", "none"),
                 **{f"eval_{k}": r2(ge[c][j], 3) for j, k in enumerate(STATS)}, "eval_vs_product": r2(float(np.mean(ge[c] / ge[prod])), 4)}
                for c in dict.fromkeys(cands)]
        show(rows, f"S5. {lab}: {len(e_rs)} player-games in {nba.season_label(EVAL)}")
    # minutes x rate
    rm_t, rm_e = grid_mae(TUNE, tune_rs, rates[TUNE], rgrid), grid_mae(EVAL, eval_rs, rates[EVAL], rgrid)
    rranked = sorted(rgrid, key=lambda c: float(np.mean(rm_t[c] / gm_t[prod])))
    rows = [{"minutes_half_life": c[0], "rate_half_life": f"{c[1]:g}".replace("1e+09", "none"), "prior_games_rate": c[3],
             "tuning_mae_vs_product": r2(float(np.mean(rm_t[c] / gm_t[prod])), 4),
             "eval_mae_vs_product": r2(float(np.mean(rm_e[c] / gm_e[prod])), 4),
             **{f"eval_{k}": r2(rm_e[c][j], 3) for j, k in enumerate(STATS)}} for c in rranked[:5]]
    show(rows, "S6. Minutes times per-minute rate (minutes prior 12 games), best on the tuning season")
    # minutes projection itself
    rows = []
    for s, rs in ((TUNE, tune_rs), (EVAL, eval_rs)):
        act = np.array([r["min_act"] for r in rs])
        row = {"season": nba.season_label(s), "player_games": len(rs), "product_blend_15_12": r2(np.abs(np.array([r["min_proj"] for r in rs]) - act).mean(), 3)}
        for hm in (4.0, 6.0, 10.0, 15.0):
            row[f"half_life_{hm:g}"] = r2(np.abs(np.array([rates[s][(r["aid"], r["eid"])][(hm, 30.0, 12.0, 12.0)][4] for r in rs]) - act).mean(), 3)
        rows.append(row)
    show(rows, "S7. Minutes projection MAE by half-life (prior 12 games)")

    # ---- P1. accuracy against the naive baselines
    best_one = ranked[0]
    combos = {"tuned_single_setting": best_one}
    main_rs = sel(EVAL, 5)
    mae_table(main_rs, alts[EVAL], rates[EVAL], f"P1. MAE, {nba.season_label(EVAL)} regular season, players with 5+ games this season "
              f"(tuned = half-life {best_one[0]:g}, prior {best_one[1]:g}, stop at 40 {best_one[2]})".replace("1e+09", "none"),
              combos, rate_combo=rranked[0])
    early = sel(EVAL, 0, 5)
    mae_table(early, alts[EVAL], rates[EVAL], f"P1b. MAE, first five games of a player's season ({nba.season_label(EVAL)}; "
              "season-to-date falls back to last season's mean before the first game)", combos, rate_combo=rranked[0])
    post = [r for r in rec[EVAL] if r["kind"] == "post" and (r["aid"], r["eid"]) in alts[EVAL] and prod in alts[EVAL][(r["aid"], r["eid"])]]
    if post:
        mae_table(post, alts[EVAL], rates[EVAL], f"P1c. MAE, {nba.season_label(EVAL)} playoffs", combos, rate_combo=rranked[0])
    # per-player paired comparison: on how many players does the product beat each baseline
    rows = []
    for k in STATS:
        w_std = w_l10 = n = 0
        for aid in {r["aid"] for r in main_rs}:
            rs = [r for r in main_rs if r["aid"] == aid]
            if len(rs) < 20:
                continue
            e = lambda key: np.mean([abs(r[key][k] - r["act"][k]) for r in rs])
            n += 1; w_std += e("mean") < e("std_mean"); w_l10 += e("mean") < e("last10")
        rows.append({"stat": k, "players": n, "product_beats_season_mean_pct": r2(100 * w_std / n, 1), "product_beats_last10_pct": r2(100 * w_l10 / n, 1)})
    show(rows, "P1d. Share of players on whom the product's MAE beats each baseline")

    # ---- P2-P4. distributions
    tune_all = [r for r in rec[TUNE] if r["kind"] == "reg"]
    eval_all = [r for r in rec[EVAL] if r["kind"] == "reg"]
    disp = {k: fit_dispersion(tune_all, k) for k in STATS}
    disp_eval = {k: fit_dispersion(eval_all, k) for k in STATS}
    show([{"stat": k, "nb_phi (var = phi * mean)": r2(disp[k]["nb1"]), "nb_r (var = mean + mean^2 / r)": r2(disp[k]["nb2"]),
           "normal curve (var = a + b * mean)": f"a {disp[k]['curve'][0]:.2f}, b {disp[k]['curve'][1]:.2f}",
           "same_curve_on_eval_season": f"a {disp_eval[k]['curve'][0]:.2f}, b {disp_eval[k]['curve'][1]:.2f}",
           "skew of the standardised miss": f"{disp[k]['skew']:.2f} ({nba.season_label(EVAL)}: {disp_eval[k]['skew']:.2f})",
           "pearson variance / mean": r2(disp[k]["pearson_phi"]),
           "same_fit_on_eval_season_phi": r2(disp_eval[k]["nb1"]), "same_fit_on_eval_season_r": r2(disp_eval[k]["nb2"])} for k in STATS],
         f"P2. Dispersion fitted on {nba.season_label(TUNE)} ({len(tune_all)} player-games) by maximum likelihood")
    # variance against the mean, by bucket
    for k in STATS:
        mu = np.array([r["mean"][k] for r in eval_all]); act = np.array([r["act"][k] for r in eval_all]); sdp = np.array([r["sd"][k] for r in eval_all])
        sdr = np.array([r["sd_raw"][k] for r in eval_all])
        qs = np.quantile(mu[mu >= nba.MIN_PROP_MEAN], [0, .2, .4, .6, .8, 1.0])
        rows = []
        for a, b in zip(qs[:-1], qs[1:]):
            m = (mu >= a) & (mu <= b) & (mu >= nba.MIN_PROP_MEAN)
            v = ((act - mu)[m] ** 2).mean()
            rows.append({"projected_mean": f"{a:.1f} to {b:.1f}", "player_games": int(m.sum()), "actual_sd": r2(math.sqrt(v)),
                         "product_sd": r2(float(np.sqrt((sdp[m] ** 2).mean()))),
                         "own_sd_no_floor": r2(float(np.sqrt((sdr[m] ** 2).mean()))),
                         "curve_sd": r2(float(np.sqrt(np.mean([curve_sd(disp[k], x) ** 2 for x in mu[m]])))),
                         "poisson_sd": r2(float(np.sqrt(mu[m].mean()))),
                         "nb_phi_sd": r2(float(np.sqrt(disp[k]["nb1"] * mu[m].mean()))),
                         "nb_r_sd": r2(float(np.sqrt(mu[m].mean() + (mu[m] ** 2).mean() / disp[k]["nb2"]))),
                         "variance_over_mean": r2(v / mu[m].mean())})
        show(rows, f"P2b. Spread against the projected mean, {k} ({nba.season_label(EVAL)})")
    log_scores(eval_all, disp, f"P3. Mean log score of the actual count (higher is better), {nba.season_label(EVAL)} regular season, dispersion from {nba.season_label(TUNE)}")
    s_near = calibration(eval_all, disp, "P4a. Calibration at the nearest half-point line (the product's own line)", nearest_only=True)
    s_grid = calibration(eval_all, disp, "P4b. Calibration on a grid of half-point lines around the projection", nearest_only=False)

    # the same calls after a level correction fitted on the tuning season (actual / projected, per stat)
    level = {k: float(sum(r["act"][k] for r in tune_all) / sum(r["mean"][k] for r in tune_all)) for k in STATS}
    level_e = {k: float(sum(r["act"][k] for r in eval_all) / sum(r["mean"][k] for r in eval_all)) for k in STATS}
    show([{"stat": k, f"actual / projected, {nba.season_label(TUNE)}": r2(level[k], 4), f"actual / projected, {nba.season_label(EVAL)}": r2(level_e[k], 4)} for k in STATS],
         "P4c. Level of the projection: total actual over total projected")
    calibration(eval_all, disp, f"P4d. Nearest half-point line after the level correction from {nba.season_label(TUNE)}", nearest_only=True, scale=level, quiet=True)
    calibration(eval_all, disp, f"P4e. Grid of half-point lines after the level correction from {nba.season_label(TUNE)}", nearest_only=False, scale=level, quiet=True)

    matchup_study(rec[EVAL])
    pool = {s_: records(s_, by_id, live=False) for s_ in (TUNE, EVAL)}
    minutes_study(rec[EVAL], pool[EVAL], f" ({nba.season_label(EVAL)})")
    role_change_fix(rec[TUNE], rec[EVAL])
    minutes_study(rec[TUNE], pool[TUNE], f" ({nba.season_label(TUNE)})", only_m4=True)
    lines = load_prop_lines()
    if lines:
        market_study(rec[TUNE], lines, disp_eval, level_e, f" ({nba.season_label(TUNE)})", nba.season_label(EVAL))
        market_study(rec[EVAL], lines, disp, level, f" ({nba.season_label(EVAL)}, first weeks only)", nba.season_label(TUNE))
    else:
        print("\nno data/nba/prop_lines.csv.gz: the comparison with real prop lines is skipped")
    out = {"disp": disp, "best_single": list(best_one), "best_per_stat": {k: list(v) for k, v in best_per_stat.items()},
           "near": s_near, "grid": s_grid}
    (LOGS.parent / "nba_props_eval.json").write_text(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
