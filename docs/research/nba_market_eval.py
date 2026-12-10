"""NBA model against the closing line: walk-forward evaluation.

Research prototype for docs/research/nba-market-study.md. It imports the
product's own functions from backend/nba.py (read only) so the projections are
the product's, not a re-implementation:

  margin  mu = slope * Elo gap + home court - back-to-back (nba._fit / nba._elo_pass)
  total      = (off[h] + def[a]) / 2 + (off[a] + def[h]) / 2, exponentially weighted
               regular-season scoring rates (half-life 22 games, last 60)

Walk-forward: season S is projected with slope, home court and both spreads
fitted on the seasons before S only. Injuries cannot be reproduced (ESPN keeps
no historical injury report), so the injury adjustment is absent here.

  .venv/bin/python docs/research/nba_market_eval.py            # prints every table
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from backend import nba  # noqa: E402

# the franchise list comes from the product's disk mirror, read only: no ESPN call and no rewrite of the file
nba._TEAM_INFO = {t["name"]: t for t in json.loads(nba.TEAMS_FILE.read_text())}

LINES = ROOT / "data" / "nba" / "lines.csv"
WIN110 = 100.0 / 110.0


def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def american_to_prob(a: float) -> float:
    return 100.0 / (a + 100.0) if a > 0 else -a / (-a + 100.0)


def american_to_dec(a: float) -> float:
    return 1 + (a / 100.0 if a > 0 else 100.0 / -a)


# ------------------------------------------------------------------ data
def load() -> list[dict]:
    """Product games (nba.load_games canonicalisation) with the ESPN event id,
    the closing line and the tip-off time attached."""
    raw = nba._read_csv()
    lines = {r["espn_id"]: r for r in csv.DictReader(LINES.open())} if LINES.exists() else {}
    games = []
    for r in raw:
        g = nba.load_games([r])
        if not g:
            continue
        g = g[0]
        g["espn_id"] = r["espn_id"]
        g["ot"] = int(float(r.get("ot") or 0))
        ln = lines.get(r["espn_id"])
        f = lambda k: float(ln[k]) if ln and ln.get(k) not in (None, "") else None
        g.update({"spread": f("spread_home"), "tline": f("total"), "ml_h": f("ml_home"), "ml_a": f("ml_away"),
                  "spread_open": f("spread_home_open"), "tline_open": f("total_open"),
                  "spread_med": f("spread_home_median"), "tline_med": f("total_median"),
                  "n_books": int(ln["n_books"]) if ln else 0, "provider": ln["provider"] if ln else None,
                  "so_h": f("spread_home_odds"), "so_a": f("spread_away_odds"),
                  "oo": f("over_odds"), "uo": f("under_odds")})
        tip = ln.get("tip_utc") if ln else None
        g["tip"] = dt.datetime.fromisoformat(tip.replace("Z", "+00:00")) if tip else None
        # the US "night" a game belongs to: tips run 16:00 UTC to 05:00 UTC, so shift by 10 hours
        g["night"] = (g["tip"] - dt.timedelta(hours=10)).date() if g["tip"] else g["date"]
        games.append(g)
    games.sort(key=lambda g: g["date"])        # stable, the product's order
    return games


def rest_features(games: list[dict]) -> None:
    """Per side: nights since the last game (true US nights from tip-off times),
    back-to-back, third game in four nights, plus the product's own UTC-date
    back-to-back flag for comparison."""
    played: dict[str, list] = {}
    last_utc: dict[str, dt.date] = {}
    season_of: dict[str, int] = {}
    for g in sorted(games, key=lambda g: (g["night"], g["tip"] or dt.datetime.min.replace(tzinfo=dt.timezone.utc))):
        for side, t in (("h", g["home"]), ("a", g["away"])):
            hist = played.setdefault(t, [])
            same = [d for d in hist if season_of.get(t) == g["season"]] if hist else []
            if season_of.get(t) != g["season"]:
                hist.clear()
                same = []
            season_of[t] = g["season"]
            rest = (g["night"] - same[-1]).days if same else None
            g[f"rest_{side}"] = rest
            g[f"b2b_{side}"] = rest == 1
            g[f"g3in4_{side}"] = sum(1 for d in same if 1 <= (g["night"] - d).days <= 3) >= 2
            g[f"g4in6_{side}"] = sum(1 for d in same if 1 <= (g["night"] - d).days <= 5) >= 3
            hist.append(g["night"])
    for g in games:                                   # the product's flag: UTC dates, across seasons
        for side, t in (("h", g["home"]), ("a", g["away"])):
            g[f"pb2b_{side}"] = t in last_utc and (g["date"] - last_utc[t]).days == 1
        last_utc[g["home"]] = g["date"]
        last_utc[g["away"]] = g["date"]


def walk_forward(games: list[dict]) -> None:
    """Attach the product's projections to every game of every season that has
    at least one earlier season to fit on."""
    seasons = sorted({g["season"] for g in games})
    # ---- totals: the product's exponentially weighted regular-season rates, pre-game
    pf: dict[str, list] = {}
    pa: dict[str, list] = {}
    tot_hist: dict[int, list] = {}

    def ew(vals, default):
        v = np.array(vals[-60:], dtype=float)
        if not len(v):
            return default
        w = 0.5 ** ((len(v) - 1 - np.arange(len(v))) / nba.RECENT_HALF_LIFE)
        return float((v * w).sum() / w.sum())

    for g in games:
        s = g["season"]
        # nba.build(): regular-season games of the latest two seasons, the current one to date included
        prev = [x for ss in (s - 1, s) for x in tot_hist.get(ss, [])]
        lg_total = float(np.mean(prev)) if prev else None
        g["sd_t_prod"] = float(np.std(prev)) if len(prev) > 50 else None
        g["lg_total"] = lg_total
        if lg_total is not None:
            lg = lg_total / 2
            h, a = g["home"], g["away"]
            g["tot_prod"] = ((ew(pf.get(h, []), lg) + ew(pa.get(a, []), lg)) / 2
                             + (ew(pf.get(a, []), lg) + ew(pa.get(h, []), lg)) / 2)
            g["off_h"], g["off_a"] = ew(pf.get(h, []), lg), ew(pf.get(a, []), lg)
        else:
            g["tot_prod"] = None
        if g["stype"] == 2:
            tot_hist.setdefault(s, []).append(g["hs"] + g["as"])
            pf.setdefault(g["home"], []).append(g["hs"]); pa.setdefault(g["home"], []).append(g["as"])
            pf.setdefault(g["away"], []).append(g["as"]); pa.setdefault(g["away"], []).append(g["hs"])
    # ---- margin: the product's fit on earlier seasons, then one Elo pass
    for s in seasons[1:]:
        train = [g for g in games if g["season"] < s]
        fit = nba._fit(train)
        if fit is None:
            continue
        upto = [g for g in games if g["season"] <= s]
        recs = nba._elo_pass(upto, fit["home_elo"])["recs"]
        for g, r in zip(upto, recs):
            if g["season"] != s:
                continue
            hca = 0.0 if g["neutral"] else fit["hca_pts"]
            g["gap"] = r["gap"]
            g["mu_raw"] = fit["slope"] * r["gap"] + hca          # no rest term
            g["mu_prod"] = g["mu_raw"] - r["b2b"]                # the product's number
            g["sd_m_prod"] = fit["sd_m"]
            g["slope"], g["hca_fit"] = fit["slope"], fit["hca_pts"]


# ------------------------------------------------------------------ helpers
def ols(X: np.ndarray, y: np.ndarray):
    """Coefficients, standard errors, residual sd."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    res = y - X @ beta
    dof = max(1, len(y) - X.shape[1])
    s2 = float(res @ res) / dof
    cov = s2 * np.linalg.inv(X.T @ X)
    return beta, np.sqrt(np.diag(cov)), math.sqrt(s2)


def boot_ci(fn, n: int, reps: int = 2000, seed: int = 7):
    rng = np.random.default_rng(seed)
    vals = [fn(rng.integers(0, n, n)) for _ in range(reps)]
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def ats_table(diff: np.ndarray, result: np.ndarray, label: str, price_side=None) -> list[dict]:
    """diff = model number minus market number (positive: model likes the
    'high' side: home / over). result = actual minus market number (positive:
    the high side won the bet, 0: push). Bets the model's side at -110."""
    rows = []
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 99), (1, 99), (2, 99), (4, 99), (5, 99), (6, 99)):
        m = (np.abs(diff) >= lo) & (np.abs(diff) < hi)
        side = np.sign(diff[m]); res = np.sign(result[m]) * side
        w, l, p = int((res > 0).sum()), int((res < 0).sum()), int((res == 0).sum())
        n = w + l
        if n == 0:
            continue
        wr = w / n
        se = math.sqrt(wr * (1 - wr) / n)
        roi = (w * WIN110 - l) / (w + l + p)
        rows.append({"market": label, "gap": f"{lo}+" if hi == 99 else f"{lo} to {hi}", "bets": w + l + p,
                     "w": w, "l": l, "push": p, "win_pct": round(100 * wr, 1),
                     "ci95": f"{100 * (wr - 1.96 * se):.1f} to {100 * (wr + 1.96 * se):.1f}",
                     "roi_pct": round(100 * roi, 1)})
    return rows


def show(rows: list[dict], title: str) -> None:
    print(f"\n## {title}")
    if not rows:
        print("(none)")
        return
    cols = list(rows[0])
    print("| " + " | ".join(cols) + " |")
    print("|" + "|".join("---" for _ in cols) + "|")
    for r in rows:
        print("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")


def r2(x, n=2):
    return None if x is None else round(float(x), n)


# ------------------------------------------------------------------ analysis
def main() -> None:
    games = load()
    rest_features(games)
    walk_forward(games)
    out: dict = {}

    # ---- A. coverage of the backfilled lines
    cov = []
    for s in sorted({g["season"] for g in games}):
        gs = [g for g in games if g["season"] == s]
        wl = [g for g in gs if g["spread"] is not None and g["tline"] is not None]
        prov: dict[str, int] = {}
        for g in wl:
            prov[g["provider"]] = prov.get(g["provider"], 0) + 1
        ml = sum(1 for g in wl if g["ml_h"] is not None and g["ml_a"] is not None)
        cov.append({"season": nba.season_label(s), "games": len(gs), "with_line": len(wl),
                    "with_moneyline": ml,
                    "median_books": int(np.median([g["n_books"] for g in wl])) if wl else 0,
                    "providers": "; ".join(f"{k}: {v}" for k, v in sorted(prov.items(), key=lambda x: -x[1]))})
    show(cov, "A. Closing-line coverage (data/nba/lines.csv)")

    G = [g for g in games if g.get("mu_prod") is not None and g["spread"] is not None
         and g["tline"] is not None and g.get("tot_prod") is not None]
    print(f"\nwalk-forward games with a closing line: {len(G)} "
          f"({nba.season_label(min(g['season'] for g in G))} to {nba.season_label(max(g['season'] for g in G))})")
    margin = np.array([g["hs"] - g["as"] for g in G], dtype=float)
    total = np.array([g["hs"] + g["as"] for g in G], dtype=float)
    mkt_m = np.array([-g["spread"] for g in G])
    mkt_t = np.array([g["tline"] for g in G])
    mod_m = np.array([g["mu_prod"] for g in G])
    mod_t = np.array([g["tot_prod"] for g in G])
    season = np.array([g["season"] for g in G])
    reg = np.array([g["stype"] == 2 for g in G])
    n = len(G)

    # agreement between the row's book and the cross-book median (seasons with several books)
    multi = [g for g in G if g["n_books"] >= 3]
    if multi:
        d_sp = np.array([g["spread"] - g["spread_med"] for g in multi]); d_t = np.array([g["tline"] - g["tline_med"] for g in multi])
        print(f"row book vs cross-book median on {len(multi)} games with 3+ books: spread differs by more than 0.5 in "
              f"{100 * (np.abs(d_sp) > 0.5).mean():.1f}%, total by more than 1 in {100 * (np.abs(d_t) > 1).mean():.1f}%")

    # ---- B. accuracy
    acc = []
    for lab, mask in [("all", np.ones(n, bool))] + [(nba.season_label(s), season == s) for s in sorted(set(season))] \
            + [("regular season", reg), ("playoffs", ~reg)]:
        if mask.sum() == 0:
            continue
        acc.append({"sample": lab, "games": int(mask.sum()),
                    "margin_mae_model": r2(np.abs(mod_m - margin)[mask].mean()),
                    "margin_mae_close": r2(np.abs(mkt_m - margin)[mask].mean()),
                    "total_mae_model": r2(np.abs(mod_t - total)[mask].mean()),
                    "total_mae_close": r2(np.abs(mkt_t - total)[mask].mean()),
                    "model_vs_close_margin_mad": r2(np.abs(mod_m - mkt_m)[mask].mean()),
                    "model_vs_close_total_mad": r2(np.abs(mod_t - mkt_t)[mask].mean()),
                    "total_bias_model": r2((mod_t - total)[mask].mean()),
                    "total_bias_close": r2((mkt_t - total)[mask].mean())})
    show(acc, "B. Mean absolute error, product projection against the closing line (walk-forward)")
    # winner picking
    pick_mod = ((mod_m > 0) == (margin > 0)).mean(); pick_mkt = ((mkt_m > 0) == (margin > 0))[mkt_m != 0].mean()
    print(f"straight-up winner: model {100 * pick_mod:.1f}%, closing favourite {100 * pick_mkt:.1f}% "
          f"(pick'em lines excluded for the market)")

    # ---- C. betting the model's side when it disagrees with the close
    rows = ats_table(mod_m - mkt_m, margin - mkt_m, "spread") + ats_table(mod_t - mkt_t, total - mkt_t, "total")
    show(rows, "C. Betting the model's side against the closing number at -110 (all walk-forward games)")
    rows = []
    for s in sorted(set(season)):
        m = season == s
        for r in ats_table((mod_m - mkt_m)[m], (margin - mkt_m)[m], "spread") + ats_table((mod_t - mkt_t)[m], (total - mkt_t)[m], "total"):
            if r["gap"] in ("2+", "3+"):
                rows.append({"season": nba.season_label(s), **r})
    show(rows, "C2. Same, by season (gaps of 2+ and 3+)")
    # direction split for totals (model over vs model under)
    rows = []
    for lab, m in (("model says over", mod_t - mkt_t >= 3), ("model says under", mod_t - mkt_t <= -3),
                   ("model likes home", mod_m - mkt_m >= 3), ("model likes away", mod_m - mkt_m <= -3)):
        if "over" in lab or "under" in lab:
            res = np.sign(total - mkt_t)[m] * np.sign(mod_t - mkt_t)[m]
        else:
            res = np.sign(margin - mkt_m)[m] * np.sign(mod_m - mkt_m)[m]
        w, l = int((res > 0).sum()), int((res < 0).sum())
        rows.append({"side (gap 3+)": lab, "bets": int(m.sum()), "w": w, "l": l,
                     "win_pct": r2(100 * w / max(1, w + l), 1),
                     "roi_pct": r2(100 * (w * WIN110 - l) / max(1, m.sum()), 1)})
    show(rows, "C3. Direction of the disagreement (gap 3+)")

    # ---- D. regression weight beside the close
    rows = []
    one = np.ones(n)
    for lab, y, mk, md in (("margin", margin, mkt_m, mod_m), ("total", total, mkt_t, mod_t)):
        b, se, sd = ols(np.column_stack([one, mk, md]), y)
        b1, se1, sd1 = ols(np.column_stack([one, mk]), y)
        b2, se2, sd2 = ols(np.column_stack([one, md]), y)
        # constrained blend y ~ mk + w (md - mk)
        d = md - mk
        w = float((d @ (y - mk)) / (d @ d))
        ci = boot_ci(lambda i: float((d[i] @ (y[i] - mk[i])) / (d[i] @ d[i])), n)
        rmse = lambda pred: float(np.sqrt(((y - pred) ** 2).mean()))
        rows.append({"target": lab, "games": n,
                     "coef_close": f"{b[1]:.3f} (se {se[1]:.3f})", "coef_model": f"{b[2]:.3f} (se {se[2]:.3f})",
                     "intercept": f"{b[0]:.2f} (se {se[0]:.2f})",
                     "blend_weight_model": f"{w:.3f} (95% {ci[0]:.3f} to {ci[1]:.3f})",
                     "rmse_close": r2(rmse(mk), 3), "rmse_model": r2(rmse(md), 3),
                     "rmse_best_blend": r2(rmse(mk + w * d), 3),
                     "close_alone_slope": f"{b1[1]:.3f} (se {se1[1]:.3f})",
                     "model_alone_slope": f"{b2[1]:.3f} (se {se2[1]:.3f})"})
        out[f"w_model_{lab}"] = w
    show(rows, "D. Regression of the result on the closing number and the model (walk-forward projections)")
    rows = []
    for s in sorted(set(season)):
        m = season == s
        r = {"season": nba.season_label(s), "games": int(m.sum())}
        for lab, y, mk, md in (("margin", margin, mkt_m, mod_m), ("total", total, mkt_t, mod_t)):
            d = (md - mk)[m]
            r[f"w_model_{lab}"] = r2((d @ (y - mk)[m]) / (d @ d), 3)
        rows.append(r)
    show(rows, "D2. Constrained model weight by season")

    # ---- E. spread of results around the closing numbers
    rows = []
    em, et = margin - mkt_m, total - mkt_t
    for lab, mask in [("all", np.ones(n, bool))] + [(nba.season_label(s), season == s) for s in sorted(set(season))] \
            + [("regular season", reg), ("playoffs", ~reg)]:
        if mask.sum() < 30:
            continue
        a, b = em[mask], et[mask]
        kurt = lambda v: float(((v - v.mean()) ** 4).mean() / v.var() ** 2 - 3)
        rows.append({"sample": lab, "games": int(mask.sum()),
                     "sd_margin_vs_close": r2(a.std()), "mean": r2(a.mean()), "excess_kurtosis": r2(kurt(a)),
                     "sd_total_vs_close": r2(b.std()), "mean_t": r2(b.mean()), "excess_kurtosis_t": r2(kurt(b)),
                     "sd_margin_vs_model": r2((margin - mod_m)[mask].std()),
                     "sd_total_vs_model": r2((total - mod_t)[mask].std()),
                     "product_sd_margin": r2(np.mean([g["sd_m_prod"] for g, k in zip(G, mask) if k])),
                     "product_sd_total": r2(np.mean([g["sd_t_prod"] for g, k in zip(G, mask) if k and g["sd_t_prod"]]))})
    show(rows, "E. Standard deviation of the result around the closing number and around the model")
    sdm, sdt = float(em.std()), float(et.std())
    out["sd_margin_close"], out["sd_total_close"] = sdm, sdt
    rows = []
    for k in (3, 5, 7, 10, 15, 20, 25):
        rows.append({"within_points": k, "margin_actual_pct": r2(100 * (np.abs(em) <= k).mean(), 1),
                     "margin_normal_pct": r2(100 * (ncdf(k / sdm) - ncdf(-k / sdm)), 1),
                     "total_actual_pct": r2(100 * (np.abs(et) <= k).mean(), 1),
                     "total_normal_pct": r2(100 * (ncdf(k / sdt) - ncdf(-k / sdt)), 1)})
    show(rows, "E2. Is a normal curve adequate? Share of results within k points of the close")
    # spread size dependence
    rows = []
    for lo, hi in ((0, 3), (3, 6), (6, 9), (9, 12), (12, 30)):
        m = (np.abs(mkt_m) >= lo) & (np.abs(mkt_m) < hi)
        rows.append({"abs_spread": f"{lo} to {hi}", "games": int(m.sum()), "sd_margin_vs_close": r2(em[m].std()),
                     "fav_cover_pct": r2(100 * ((em * np.sign(mkt_m))[m] > 0).sum() / max(1, ((em * np.sign(mkt_m))[m] != 0).sum()), 1)})
    show(rows, "E3. Spread of the margin by size of the closing spread")
    rows = []
    q = np.quantile(mkt_t, [0, .25, .5, .75, 1])
    for i in range(4):
        m = (mkt_t >= q[i]) & (mkt_t <= q[i + 1] if i == 3 else mkt_t < q[i + 1])
        rows.append({"closing_total": f"{q[i]:.1f} to {q[i + 1]:.1f}", "games": int(m.sum()), "sd_total_vs_close": r2(et[m].std()),
                     "over_pct": r2(100 * (et[m] > 0).sum() / max(1, (et[m] != 0).sum()), 1)})
    show(rows, "E4. Spread of the total by size of the closing total")
    ot = np.array([g["ot"] > 0 for g in G])
    print(f"overtime games: {100 * ot.mean():.1f}%; sd of total vs close without them {et[~ot].std():.2f}, with {et.std():.2f}; "
          f"home covered {100 * (em > 0).sum() / (em != 0).sum():.1f}%, over {100 * (et > 0).sum() / (et != 0).sum():.1f}%, "
          f"spread pushes {100 * (em == 0).mean():.1f}%, total pushes {100 * (et == 0).mean():.1f}%")

    # ---- F. probabilities: moneyline, spread and total in the product's blend form
    ml = np.array([g["ml_h"] is not None and g["ml_a"] is not None for g in G])
    ph, pa_ = np.array([american_to_prob(g["ml_h"]) if k else np.nan for g, k in zip(G, ml)]), \
        np.array([american_to_prob(g["ml_a"]) if k else np.nan for g, k in zip(G, ml)])
    p_mkt = ph / (ph + pa_)
    vig = (ph + pa_ - 1)
    sane = ml & (vig > 0) & (vig < 0.12)
    p_mod = np.array([1 - ncdf(-g["mu_prod"] / g["sd_m_prod"]) for g in G])
    won = (margin > 0).astype(float)
    brier = lambda p, y: float(((p - y) ** 2).mean())
    ll = lambda p, y: float(-(y * np.log(np.clip(p, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-6, 1))).mean())
    rows = []
    ws = np.linspace(0, 1, 21)

    def best_w(pm, pk, y):
        bs = [brier(w * pk + (1 - w) * pm, y) for w in ws]
        i = int(np.argmin(bs))
        return float(ws[i]), bs

    w_ml, bs_ml = best_w(p_mod[sane], p_mkt[sane], won[sane])
    rows.append({"market": "moneyline", "games": int(sane.sum()), "brier_model": r2(brier(p_mod[sane], won[sane]), 4),
                 "brier_close": r2(brier(p_mkt[sane], won[sane]), 4), "logloss_model": r2(ll(p_mod[sane], won[sane]), 4),
                 "logloss_close": r2(ll(p_mkt[sane], won[sane]), 4), "best_market_weight": w_ml,
                 "brier_at_0.75": r2(bs_ml[15], 4), "brier_at_1.00": r2(bs_ml[20], 4)})
    # spread at the closing line: market says 50/50 (de-vigged where both prices exist)
    nz = em != 0
    cover = (em > 0).astype(float)
    p_sp_mod = np.array([1 - ncdf(-(g["mu_prod"] + g["spread"]) / g["sd_m_prod"]) for g in G])
    w_sp, bs_sp = best_w(p_sp_mod[nz], np.full(nz.sum(), 0.5), cover[nz])
    rows.append({"market": "spread at the close", "games": int(nz.sum()), "brier_model": r2(brier(p_sp_mod[nz], cover[nz]), 4),
                 "brier_close": 0.25, "logloss_model": r2(ll(p_sp_mod[nz], cover[nz]), 4), "logloss_close": r2(math.log(2), 4),
                 "best_market_weight": w_sp, "brier_at_0.75": r2(bs_sp[15], 4), "brier_at_1.00": r2(bs_sp[20], 4)})
    nzt = et != 0
    over = (et > 0).astype(float)
    p_t_mod = np.array([1 - ncdf((g["tline"] - g["tot_prod"]) / (g["sd_t_prod"] or 19.0)) for g in G])
    w_t, bs_t = best_w(p_t_mod[nzt], np.full(nzt.sum(), 0.5), over[nzt])
    rows.append({"market": "total at the close", "games": int(nzt.sum()), "brier_model": r2(brier(p_t_mod[nzt], over[nzt]), 4),
                 "brier_close": 0.25, "logloss_model": r2(ll(p_t_mod[nzt], over[nzt]), 4), "logloss_close": r2(math.log(2), 4),
                 "best_market_weight": w_t, "brier_at_0.75": r2(bs_t[15], 4), "brier_at_1.00": r2(bs_t[20], 4)})
    show(rows, "F. Probability blend p = w * market + (1 - w) * model, the form bestbets.grade_groups uses")
    print("Brier by market weight (0, 0.25, 0.5, 0.75, 0.9, 1.0):")
    for lab, bs in (("moneyline", bs_ml), ("spread", bs_sp), ("total", bs_t)):
        print(f"  {lab}: " + ", ".join(f"{bs[i]:.4f}" for i in (0, 5, 10, 15, 18, 20)))
    # what the product would have flagged: edge on p_blend at -110 (decimal 1.909) with w = 0.75
    rows = []
    for lab, pm, y, nzm in (("spread", p_sp_mod, cover, nz), ("total", p_t_mod, over, nzt)):
        for w in (0.75, 0.5, 0.0):
            pb = w * 0.5 + (1 - w) * pm
            side_hi = pb >= 0.5
            p_side = np.where(side_hi, pb, 1 - pb)
            edge = p_side * (1 + WIN110) - 1
            for thr in (0.01, 0.02, 0.03, 0.05):
                m = (edge > thr) & nzm
                wins = np.where(side_hi, y, 1 - y)[m]
                if m.sum() == 0:
                    continue
                rows.append({"market": lab, "market_weight": w, "edge_over": f"{100 * thr:.0f}%", "bets": int(m.sum()),
                             "share_of_games": r2(100 * m.sum() / nzm.sum(), 1), "win_pct": r2(100 * wins.mean(), 1),
                             "claimed_win_pct": r2(100 * p_side[m].mean(), 1),
                             "roi_pct": r2(100 * (wins.mean() * (1 + WIN110) - 1), 1)})
    show(rows, "F2. What the scanner's rule would have flagged at the closing number, -110 both sides")
    # implied sd linking moneyline to spread
    z = np.array([math.sqrt(2) * _erfinv(2 * p - 1) for p in p_mkt[sane]])
    sp = mkt_m[sane]
    k = float((sp @ z) / (z @ z))
    print(f"moneyline to spread: closing spread = {k:.2f} * z(de-vigged moneyline probability) on {int(sane.sum())} games "
          f"(the sd the market itself uses to turn a spread into a win probability)")
    out["sd_ml_implied"] = k

    # ---- G. situational effects
    situational(games, out)
    # ---- H to K. opening lines, a better-built version of the same model, moneyline calibration, the worth of a point
    opening(G)
    improved(games)
    moneyline_calibration(G, p_mkt, p_mod, sane, won, mkt_m, margin)
    point_value(em, et, sdm, sdt)
    (Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "research" / "nba_market_eval.json").write_text(json.dumps(out, indent=1))


def opening(G: list[dict]) -> None:
    """The opening number (ESPN keeps one from 2023-24): how far the line moves,
    whether the model deserves weight beside the opener, whether it predicts
    the move, and what betting its side at the opener would have returned."""
    O = [g for g in G if g["spread_open"] is not None and g["tline_open"] is not None
         and abs(g["spread_open"]) <= 30 and 150 <= g["tline_open"] <= 300]
    print(f"\n\n# Opening lines: {len(O)} walk-forward games carry an opening spread and total "
          f"({nba.season_label(min(g['season'] for g in O))} to {nba.season_label(max(g['season'] for g in O))})")
    arr = lambda f: np.array([f(g) for g in O], dtype=float)
    margin, total = arr(lambda g: g["hs"] - g["as"]), arr(lambda g: g["hs"] + g["as"])
    op_m, op_t = arr(lambda g: -g["spread_open"]), arr(lambda g: g["tline_open"])
    cl_m, cl_t = arr(lambda g: -g["spread"]), arr(lambda g: g["tline"])
    md_m, md_t = arr(lambda g: g["mu_prod"]), arr(lambda g: g["tot_prod"])
    rows = []
    for lab, y, o, c, m in (("margin", margin, op_m, cl_m, md_m), ("total", total, op_t, cl_t, md_t)):
        d = m - o
        w = float((d @ (y - o)) / (d @ d))
        ci = boot_ci(lambda i: float((d[i] @ (y[i] - o[i])) / (d[i] @ d[i])), len(O))
        mv = c - o
        b, se, _ = ols(np.column_stack([np.ones(len(O)), d]), mv)
        r = float(np.corrcoef(d, mv)[0, 1])
        dc = c - o
        wc = float((dc @ (y - o)) / (dc @ dc)) if (dc @ dc) > 0 else None
        rows.append({"target": lab, "games": len(O), "mae_open": r2(np.abs(y - o).mean(), 3), "mae_close": r2(np.abs(y - c).mean(), 3),
                     "mae_model": r2(np.abs(y - m).mean(), 3), "mean_abs_move_open_to_close": r2(np.abs(mv).mean(), 2),
                     "moved_1_plus_pct": r2(100 * (np.abs(mv) >= 1).mean(), 1), "moved_2_plus_pct": r2(100 * (np.abs(mv) >= 2).mean(), 1),
                     "model_weight_beside_open": f"{w:.3f} (95% {ci[0]:.3f} to {ci[1]:.3f})",
                     "close_weight_beside_open": r2(wc, 3),
                     "move_per_point_of_model_gap": f"{b[1]:.3f} (se {se[1]:.3f})", "corr_gap_with_move": r2(r, 3)})
    show(rows, "H1. Opening number, closing number and the model")
    rows = ats_table(md_m - op_m, margin - op_m, "spread at the opener") + ats_table(md_t - op_t, total - op_t, "total at the opener")
    show([r for r in rows if r["gap"] in ("1 to 2", "2 to 3", "3+", "1+", "2+", "5+")],
         "H2. Betting the model's side at the OPENING number at -110")
    # closing line value of those bets: did the number move the model's way?
    rows = []
    for lab, o, c, m in (("spread", op_m, cl_m, md_m), ("total", op_t, cl_t, md_t)):
        for k in (1, 2, 3, 5):
            sel = np.abs(m - o) >= k
            side = np.sign((m - o)[sel]); mv = (c - o)[sel] * side
            rows.append({"market": lab, "gap": f"{k}+", "bets": int(sel.sum()), "mean_move_toward_model_pts": r2(mv.mean(), 3),
                         "moved_toward_pct": r2(100 * (mv > 0).mean(), 1), "moved_away_pct": r2(100 * (mv < 0).mean(), 1),
                         "unchanged_pct": r2(100 * (mv == 0).mean(), 1)})
    show(rows, "H3. Closing line value of the model's side taken at the opener")
    # following the move itself: bet the side the line moved toward, at the close
    rows = []
    for lab, y, o, c in (("spread", margin, op_m, cl_m), ("total", total, op_t, cl_t)):
        mv = c - o
        for k in (1, 2, 3):
            sel = np.abs(mv) >= k
            res = np.sign((y - c)[sel]) * np.sign(mv[sel])
            w_, l_ = int((res > 0).sum()), int((res < 0).sum())
            res_o = np.sign((y - o)[sel]) * np.sign(mv[sel])
            wo, lo = int((res_o > 0).sum()), int((res_o < 0).sum())
            rows.append({"market": lab, "line_moved": f"{k}+", "games": int(sel.sum()),
                         "with_the_move_at_close_win_pct": r2(100 * w_ / max(1, w_ + l_), 1),
                         "with_the_move_at_open_win_pct": r2(100 * wo / max(1, wo + lo), 1)})
    show(rows, "H4. Line moves: the side the market moved toward, graded at the closing and at the opening number")


def improved(games: list[dict]) -> None:
    """Would a better-built version of the same model earn a weight? Margin with
    the back-to-back fitted on true nights, total with a fitted slope and a
    fitted playoff offset; every coefficient fitted on earlier seasons only."""
    W = [g for g in games if g.get("mu_raw") is not None and g.get("tot_prod") is not None]
    seasons = sorted({g["season"] for g in W})
    sym = lambda g: float(bool(g.get("b2b_a"))) - float(bool(g.get("b2b_h")))
    for s in seasons:
        tr = [g for g in W if g["season"] < s]
        te = [g for g in W if g["season"] == s]
        if len(tr) < 1000:
            for g in te:
                g["mu_fit"] = g["tot_fit"] = None
            continue
        # margin: residual of the rest-blind projection on the symmetric back-to-back term (regular season)
        trr = [g for g in tr if g["stype"] == 2 and not g["neutral"]]
        x = np.array([sym(g) for g in trr]); y = np.array([g["hs"] - g["as"] - g["mu_raw"] for g in trr])
        c = float((x @ y) / (x @ x))
        # total: actual = a + b * (projection - league total) + league total, plus a playoff offset
        reg = [g for g in tr if g["stype"] == 2]
        X = np.column_stack([np.ones(len(reg)), [g["tot_prod"] - g["lg_total"] for g in reg]])
        b, _, _ = ols(X, np.array([g["hs"] + g["as"] - g["lg_total"] for g in reg], dtype=float))
        po = [g for g in tr if g["stype"] == 3]
        off = float(np.mean([g["hs"] + g["as"] - (g["lg_total"] + b[0] + b[1] * (g["tot_prod"] - g["lg_total"])) for g in po])) if len(po) >= 50 else 0.0
        for g in te:
            g["mu_fit"] = g["mu_raw"] + c * sym(g)
            g["tot_fit"] = g["lg_total"] + b[0] + b[1] * (g["tot_prod"] - g["lg_total"]) + (off if g["stype"] == 3 else 0.0)
            g["fit_pars"] = (c, float(b[0]), float(b[1]), off)
    T = [g for g in W if g.get("mu_fit") is not None and g["spread"] is not None and g["tline"] is not None]
    print(f"\n\n# A better-built version of the same model: {len(T)} games "
          f"({nba.season_label(min(g['season'] for g in T))} to {nba.season_label(max(g['season'] for g in T))}), coefficients from earlier seasons only")
    rows = []
    for s in sorted({g["season"] for g in T}):
        c, b0, b1, off = next(g["fit_pars"] for g in T if g["season"] == s)
        rows.append({"season": nba.season_label(s), "b2b_cost_pts": r2(c), "total_intercept": r2(b0), "total_slope": r2(b1, 3), "playoff_total_offset": r2(off)})
    show(rows, "I0. Coefficients fitted on the seasons before each season")
    arr = lambda f, gs=T: np.array([f(g) for g in gs], dtype=float)
    rows = []
    for lab, gs in (("all", T), ("regular season", [g for g in T if g["stype"] == 2]), ("playoffs", [g for g in T if g["stype"] == 3])):
        y_m, y_t = arr(lambda g: g["hs"] - g["as"], gs), arr(lambda g: g["hs"] + g["as"], gs)
        mk, tk = arr(lambda g: -g["spread"], gs), arr(lambda g: g["tline"], gs)
        row = {"sample": lab, "games": len(gs)}
        for nm, key_m, key_t in (("product", "mu_prod", "tot_prod"), ("refitted", "mu_fit", "tot_fit")):
            mm, tt = arr(lambda g: g[key_m], gs), arr(lambda g: g[key_t], gs)
            d = mm - mk; dt_ = tt - tk
            row.update({f"margin_mae_{nm}": r2(np.abs(y_m - mm).mean(), 3), f"total_mae_{nm}": r2(np.abs(y_t - tt).mean(), 3),
                        f"total_bias_{nm}": r2((tt - y_t).mean(), 2),
                        f"w_margin_{nm}": r2((d @ (y_m - mk)) / (d @ d), 3), f"w_total_{nm}": r2((dt_ @ (y_t - tk)) / (dt_ @ dt_), 3)})
        row["margin_mae_close"], row["total_mae_close"] = r2(np.abs(y_m - mk).mean(), 3), r2(np.abs(y_t - tk).mean(), 3)
        rows.append(row)
    show(rows, "I1. Product projection against the refitted one (w = weight beside the closing number)")
    y_m, y_t = arr(lambda g: g["hs"] - g["as"]), arr(lambda g: g["hs"] + g["as"])
    mk, tk = arr(lambda g: -g["spread"]), arr(lambda g: g["tline"])
    n = len(T)
    for lab, y, k, m in (("margin", y_m, mk, arr(lambda g: g["mu_fit"])), ("total", y_t, tk, arr(lambda g: g["tot_fit"]))):
        d = m - k
        ci = boot_ci(lambda i: float((d[i] @ (y[i] - k[i])) / (d[i] @ d[i])), n)
        print(f"refitted {lab}: weight beside the close {float((d @ (y - k)) / (d @ d)):.3f} (95% {ci[0]:.3f} to {ci[1]:.3f})")
    rows = ats_table(arr(lambda g: g["mu_fit"]) - mk, y_m - mk, "spread, refitted") + ats_table(arr(lambda g: g["tot_fit"]) - tk, y_t - tk, "total, refitted")
    show([r for r in rows if r["gap"] in ("1 to 2", "2 to 3", "3+", "5+")], "I2. Betting the refitted model's side against the closing number at -110")


def moneyline_calibration(G, p_mkt, p_mod, sane, won, mkt_m, margin) -> None:
    rows = []
    for lo, hi in ((0, .2), (.2, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .7), (.7, .8), (.8, 1.01)):
        row = {"home_win_probability": f"{int(lo * 100)} to {int(min(hi, 1) * 100)}%"}
        for nm, p in (("closing moneyline (de-vigged)", p_mkt), ("model", p_mod)):
            m = sane & (p >= lo) & (p < hi)
            row[nm] = f"said {100 * p[m].mean():.1f}%, won {100 * won[m].mean():.1f}% (n {int(m.sum())})" if m.sum() >= 30 else f"n {int(m.sum())}"
        rows.append(row)
    show(rows, "J1. Calibration of the home win probability")
    # the sd that best turns a margin number into a win probability (maximum likelihood on the results)
    grid = np.arange(9.0, 20.01, 0.1)

    def best_sd(mu):
        ll = [float(np.sum(np.log(np.clip(np.where(won > 0, [ncdf(x / s_) for x in mu], [1 - ncdf(x / s_) for x in mu]), 1e-9, 1)))) for s_ in grid]
        return float(grid[int(np.argmax(ll))])

    mod_m = np.array([g["mu_prod"] for g in G])
    print(f"sd that best turns a number into a win probability (maximum likelihood on {len(G)} results): "
          f"closing spread {best_sd(mkt_m):.1f}, model margin {best_sd(mod_m):.1f} "
          f"(the product uses its residual sd, {np.mean([g['sd_m_prod'] for g in G]):.1f})")
    vig = np.array([american_to_prob(g["ml_h"]) + american_to_prob(g["ml_a"]) - 1 if (g["ml_h"] is not None and g["ml_a"] is not None) else np.nan for g in G])
    print(f"bookmaker margin on the closing moneyline: median {100 * np.nanmedian(vig[sane]):.2f}%")


def point_value(em, et, sdm, sdt) -> None:
    """What a better number than the close is worth: cover rate of a bet that
    gets x extra points on the closing line (a push counts as half)."""
    rows = []
    for x in (0.5, 1.0, 1.5, 2.0, 3.0):
        hm = ((em + x > 0).mean() + 0.5 * (em + x == 0).mean() + (-(em) + x > 0).mean() + 0.5 * (-(em) + x == 0).mean()) / 2
        tm = ((et + x > 0).mean() + 0.5 * (et + x == 0).mean() + (-(et) + x > 0).mean() + 0.5 * (-(et) + x == 0).mean()) / 2
        rows.append({"extra_points_on_the_close": x, "spread_cover_pct": r2(100 * hm, 2), "normal_curve_says": r2(100 * ncdf(x / sdm), 2),
                     "total_cover_pct": r2(100 * tm, 2), "normal_curve_says_total": r2(100 * ncdf(x / sdt), 2)})
    show(rows, "K1. Worth of a better number than the close (both sides pooled; break-even at -110 is 52.38%)")
    print(f"per point near the close: spread {100 * ((np.abs(em) <= 2).mean()) / 5:.2f}% of results per integer margin within 2 of the number "
          f"(normal curve {100 / (sdm * math.sqrt(2 * math.pi)):.2f}%), total {100 * ((np.abs(et) <= 2).mean()) / 5:.2f}% "
          f"(normal curve {100 / (sdt * math.sqrt(2 * math.pi)):.2f}%)")


def _erfinv(y: float) -> float:
    # Winitzki approximation refined by two Newton steps: plenty for a probit
    a = 0.147
    x = math.copysign(math.sqrt(math.sqrt((2 / (math.pi * a) + math.log(1 - y * y) / 2) ** 2 - math.log(1 - y * y) / a)
                                - (2 / (math.pi * a) + math.log(1 - y * y) / 2)), y)
    for _ in range(2):
        x -= (math.erf(x) - y) / (2 / math.sqrt(math.pi) * math.exp(-x * x))
    return x


def situational(games: list[dict], out: dict) -> None:
    S = [g for g in games if g["stype"] == 2 and not g["neutral"] and g.get("mu_raw") is not None
         and g["rest_h"] is not None and g["rest_a"] is not None]
    L = [g for g in S if g["spread"] is not None and g["tline"] is not None]
    print(f"\n\n# Situational effects: {len(S)} regular-season non-neutral walk-forward games, {len(L)} with a closing line")
    arr = lambda gs, f: np.array([f(g) for g in gs], dtype=float)
    # rest distribution
    rows = []
    for lab, key in (("back-to-back (2nd night)", "b2b"), ("third game in four nights", "g3in4"), ("fourth game in six nights", "g4in6")):
        rows.append({"situation": lab, "home_games_pct": r2(100 * np.mean([g[f"{key}_h"] for g in S]), 1),
                     "away_games_pct": r2(100 * np.mean([g[f"{key}_a"] for g in S]), 1)})
    show(rows, "G0. How often each rest spot occurs (true US nights from tip-off times)")
    agree = np.mean([(g["b2b_h"] == g["pb2b_h"]) and (g["b2b_a"] == g["pb2b_a"]) for g in S])
    miss = sum(1 for g in S for s in "ha" if g[f"b2b_{s}"] and not g[f"pb2b_{s}"])
    false = sum(1 for g in S for s in "ha" if g[f"pb2b_{s}"] and not g[f"b2b_{s}"])
    true = sum(1 for g in S for s in "ha" if g[f"b2b_{s}"])
    print(f"product back-to-back flag (UTC dates) vs true nights: {true} true team back-to-backs, the product misses {miss} "
          f"and flags {false} that are not; both sides right in {100 * agree:.1f}% of games")
    out["b2b_true"], out["b2b_missed"], out["b2b_false"] = true, miss, false

    def fit_rows(gs, y, base_cols, feats, label):
        X = np.column_stack(base_cols + [arr(gs, f) for _, f in feats])
        b, se, sd = ols(X, y)
        k0 = len(base_cols)
        return [{"model": label, "term": nm, "points": r2(b[k0 + i]), "se": r2(se[k0 + i]), "t": r2(b[k0 + i] / se[k0 + i], 1),
                 "n": int(arr(gs, f).astype(bool).sum()) if set(np.unique(arr(gs, f))) <= {0.0, 1.0} else len(gs)}
                for i, (nm, f) in enumerate(feats)]

    b2b_feats = [("home side on a back-to-back", lambda g: g["b2b_h"]), ("away side on a back-to-back", lambda g: g["b2b_a"])]
    sym = [("tired side (home b2b minus away b2b), per side", lambda g: float(g["b2b_a"]) - float(g["b2b_h"]))]
    rows = []
    # (1) the model's own regression with the back-to-back fitted instead of assumed
    y = arr(S, lambda g: g["hs"] - g["as"]); one = np.ones(len(S)); gap = arr(S, lambda g: g["gap"])
    rows += fit_rows(S, y, [one, gap], b2b_feats, "margin ~ Elo gap + home court + b2b flags (true nights)")
    rows += fit_rows(S, y, [one, gap], sym, "margin ~ Elo gap + home court + symmetric b2b (true nights)")
    rows += fit_rows(S, y, [one, gap], [("symmetric b2b, product's UTC-date flag", lambda g: float(g["pb2b_a"]) - float(g["pb2b_h"]))],
                     "margin ~ Elo gap + home court + symmetric b2b (product flag)")
    # (2) what the closing line charges
    yl = arr(L, lambda g: -g["spread"]); onel = np.ones(len(L)); gapl = arr(L, lambda g: g["gap"])
    rows += fit_rows(L, yl, [onel, gapl], sym, "closing spread ~ Elo gap + home court + symmetric b2b (what the market charges)")
    # (3) residual against the close
    ya = arr(L, lambda g: g["hs"] - g["as"] + g["spread"])
    rows += fit_rows(L, ya, [onel], sym, "result minus closing spread ~ symmetric b2b (anything left after the market)")
    rows += fit_rows(L, ya, [onel], b2b_feats, "result minus closing spread ~ b2b flags")
    show(rows, "G1. Back-to-back effect on the margin, in points (positive symmetric term = cost to the tired side)")
    sym_b = [r for r in rows if r["model"].startswith("margin ~ Elo gap + home court + symmetric b2b (true")][0]
    out["b2b_fit_pts"], out["b2b_fit_se"] = sym_b["points"], sym_b["se"]

    # per season stability of the fitted symmetric b2b
    rows = []
    for s in sorted({g["season"] for g in S}):
        gs = [g for g in S if g["season"] == s]
        if len(gs) < 300:
            continue
        ys = arr(gs, lambda g: g["hs"] - g["as"])
        r = fit_rows(gs, ys, [np.ones(len(gs)), arr(gs, lambda g: g["gap"])], sym, "x")[0]
        ls = [g for g in gs if g["spread"] is not None]
        rm = fit_rows(ls, arr(ls, lambda g: -g["spread"]), [np.ones(len(ls)), arr(ls, lambda g: g["gap"])], sym, "x")[0] if len(ls) > 300 else {}
        rows.append({"season": nba.season_label(s), "games": len(gs), "fitted_b2b_pts": r["points"], "se": r["se"],
                     "market_b2b_pts": rm.get("points"), "market_se": rm.get("se")})
    show(rows, "G2. Fitted back-to-back cost by season")

    # other rest spots, added on top of the b2b term
    extra = [("tired side b2b (sym)", lambda g: float(g["b2b_a"]) - float(g["b2b_h"])),
             ("third game in four nights (sym)", lambda g: float(g["g3in4_a"]) - float(g["g3in4_h"])),
             ("fourth game in six nights (sym)", lambda g: float(g["g4in6_a"]) - float(g["g4in6_h"])),
             ("3+ nights of rest (sym, for the rested side)", lambda g: float((g["rest_h"] or 0) >= 4) - float((g["rest_a"] or 0) >= 4))]
    rows = fit_rows(S, y, [one, gap], extra, "margin ~ Elo gap + home court + all rest terms")
    rows += fit_rows(L, yl, [onel, gapl], extra, "closing spread ~ same terms (market price)")
    rows += fit_rows(L, ya, [onel], extra, "result minus closing spread ~ same terms")
    show(rows, "G3. Other rest spots (each term is home-positive: points gained by the home side)")
    # rest advantage as one number
    radv = lambda g: float(np.clip(min(g["rest_h"], 4) - min(g["rest_a"], 4), -3, 3))
    rows = fit_rows(S, y, [one, gap], [("rest advantage, per night (home minus away, nights capped at 4)", radv)], "margin ~ Elo gap + home court + rest advantage")
    rows += fit_rows(L, yl, [onel, gapl], [("rest advantage, per night", radv)], "closing spread ~ same (market price)")
    rows += fit_rows(L, ya, [onel], [("rest advantage, per night", radv)], "result minus closing spread ~ same")
    show(rows, "G4. Rest advantage as a single term")
    rows = []
    for d in (-3, -2, -1, 0, 1, 2, 3):
        gs = [g for g in L if radv(g) == d]
        if len(gs) < 30:
            continue
        v = arr(gs, lambda g: g["hs"] - g["as"] + g["spread"]); vm = arr(gs, lambda g: g["hs"] - g["as"] - g["mu_raw"])
        rows.append({"rest_advantage_home": d, "games": len(gs), "mean_vs_close": r2(v.mean()), "se": r2(v.std() / math.sqrt(len(gs))),
                     "home_cover_pct": r2(100 * (v > 0).sum() / max(1, (v != 0).sum()), 1),
                     "mean_vs_rest_blind_model": r2(vm.mean()), "se_m": r2(vm.std() / math.sqrt(len(gs)))})
    show(rows, "G5. Mean residual by rest advantage (home nights minus away nights)")

    # totals and back-to-backs
    yt = arr(L, lambda g: g["hs"] + g["as"] - g["tline"])
    tfe = [("home side on a back-to-back", lambda g: g["b2b_h"]), ("away side on a back-to-back", lambda g: g["b2b_a"]),
           ("both on a back-to-back", lambda g: g["b2b_h"] and g["b2b_a"])]
    rows = fit_rows(L, yt, [onel], tfe[:2], "total minus closing total ~ b2b flags")
    T = [g for g in S if g.get("tot_prod") is not None]
    rows += fit_rows(T, arr(T, lambda g: g["hs"] + g["as"] - g["tot_prod"]), [np.ones(len(T))], tfe[:2], "total minus model total ~ b2b flags")
    show(rows, "G6. Back-to-backs and the total")

    # does fitting change accuracy? walk-forward: fit the symmetric b2b on earlier seasons only
    rows = []
    for s in sorted({g["season"] for g in S}):
        tr = [g for g in S if g["season"] < s]; te = [g for g in S if g["season"] == s]
        if len(tr) < 1000 or len(te) < 300:
            continue
        ytr = arr(tr, lambda g: g["hs"] - g["as"] - g["mu_raw"]); xtr = arr(tr, sym[0][1])
        c = float((xtr @ ytr) / (xtr @ xtr))
        yte = arr(te, lambda g: g["hs"] - g["as"]); xte = arr(te, sym[0][1]); raw = arr(te, lambda g: g["mu_raw"])
        prod = arr(te, lambda g: g["mu_prod"])
        rows.append({"season": nba.season_label(s), "games": len(te), "b2b_fitted_on_earlier_seasons": r2(c),
                     "mae_no_rest_term": r2(np.abs(yte - raw).mean(), 3), "mae_product_1.4_utc_flag": r2(np.abs(yte - prod).mean(), 3),
                     "mae_1.4_true_nights": r2(np.abs(yte - raw - 1.4 * xte).mean(), 3),
                     "mae_fitted_true_nights": r2(np.abs(yte - raw - c * xte).mean(), 3)})
    show(rows, "G7. Does the back-to-back term change accuracy? (walk-forward)")

    # home court by season
    allreg = [g for g in games if g["stype"] == 2 and not g["neutral"]]
    rows = []
    for s in sorted({g["season"] for g in allreg}):
        gs = [g for g in allreg if g["season"] == s]
        m = arr(gs, lambda g: g["hs"] - g["as"])
        ls = [g for g in gs if g["spread"] is not None]
        fitted = None
        ws = [g for g in gs if g.get("gap") is not None]
        if len(ws) > 300:
            b, se, _ = ols(np.column_stack([np.ones(len(ws)), arr(ws, lambda g: g["gap"])]), arr(ws, lambda g: g["hs"] - g["as"]))
            fitted = f"{b[0]:.2f} (se {se[0]:.2f})"
        rows.append({"season": nba.season_label(s), "games": len(gs), "home_win_pct": r2(100 * (m > 0).mean(), 1),
                     "mean_home_margin": r2(m.mean()), "se": r2(m.std() / math.sqrt(len(gs))),
                     "market_home_court (mean closing home spread)": r2(-np.mean([g["spread"] for g in ls])) if ls else None,
                     "intercept_given_elo_gap": fitted,
                     "product_fit_used_that_season": r2(np.mean([g["hca_fit"] for g in gs if g.get("hca_fit") is not None])) if any(g.get("hca_fit") is not None for g in gs) else None})
    show(rows, "G8. Home court by season (regular season, non-neutral)")


if __name__ == "__main__":
    main()
