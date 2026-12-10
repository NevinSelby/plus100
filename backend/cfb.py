"""College football (FBS): an opponent-adjusted margin rating refitted every week,
priced through the same key-number distribution as the NFL.

Data: data/cfb/games.csv (every FBS game since 2019 from ESPN's scoreboard),
data/cfb/lines.csv (the last pre-game line ESPN stored for each) and
data/cfb/teams.json (names, logos, colours, conference by season).

What the evidence says (docs/research/cfb.md), and so what this module does:
  - A ridge margin rating with a preseason prior pulled toward the conference
    mean beats Elo with margin of victory by about 0.4 points of error.
  - The closing spread beats the model and the model earns about zero weight
    beside it; large model-versus-market gaps do worse, not better (there is no
    player information here: quarterback injuries, opt-outs and transfers are
    invisible). The page prices from the market when a line exists and shows
    the model as a second opinion; a gap is a caution, never an edge.
  - Spreads of error, the key-number weights, the early-season conference
    term, the win-probability spread and the model's weight beside the line
    are all fitted here at build, walk-forward. The four ridge strengths below
    are tuning constants chosen on 2020-22 and confirmed on 2023-26.

Sign convention: margin = home minus away; `line` is points the home side is
favoured by (the negative of the sportsbook's home handicap).
"""
from __future__ import annotations

import datetime as dt
import json
import threading
from pathlib import Path

import numpy as np
import pandas as pd

from . import analysis, edge, espn, margin, stats

DATA = Path(__file__).resolve().parent.parent / "data" / "cfb"
GAMES, LINES, TEAMS_FILE = DATA / "games.csv", DATA / "lines.csv", DATA / "teams.json"
FIT_FILE = DATA / "fit.json"       # fitted scalars, key-number weights and the report card: written offline by `python -m backend.fit`
ESPN_CFB = f"{espn.SITE}/football/college-football"
FBS_GROUP = 80
GAME_COLS = ["date", "season", "week", "stype", "espn_id", "status", "home_id", "home", "away_id", "away", "hs", "as_",
             "neutral", "conf_game", "home_fbs", "away_fbs", "home_conf", "away_conf", "home_rank", "away_rank", "ot", "note"]

# Tuning constants (assumptions in the sense that the build does not refit
# them; chosen on 2020-22, confirmed on 2023-26, re-measured each offseason
# with docs/research/cfb_eval.py).
LAM, LAM_FCS = 3.0, 1.0        # a team's prior counts as this many games (FBS, FCS)
RHO, RHO_FCS = 0.8, 0.5        # share of the distance from the conference (or FCS) mean kept over the offseason
TOT_LAM, TOT_RHO = 13.0, 0.8   # the same for the offence and defence parts
TOT_MU_PRIOR_GAMES = 150       # last season's scoring level counts as this many FBS games
HFA_START, HFA_WINDOW, HFA_SKIP = 2.5, 3, {2020}   # home field: mean of the last three fitted seasons, skipping empty stadiums
FCS_START = -28.0              # FCS level before the first season has set it
INDEP = "18"                   # ESPN's group id for FBS independents (not a conference)
EARLY_WEEKS = 4                # the conference term applies in regular-season weeks 1 to 4
EVAL_FROM = 2021               # first season predicted walk-forward (one season is needed for priors)
REPORT_FROM = 2023             # first season graded on the report card: the ridge strengths were chosen on 2020-22

BANDS = [(1, 3), (4, 7), (8, 14), (15, 24), (25, None)]
KEY_MARGINS = (3, 7, 10, 14, 17, 21, 4, 1)
GAP_FLAG = 3.0

_lock = threading.Lock()
_model: dict | None = None


# ------------------------------------------------------------------ data
def load_games() -> pd.DataFrame:
    g = pd.read_csv(GAMES, dtype={"espn_id": str, "home_id": str, "away_id": str, "home_conf": str, "away_conf": str})
    g["t"] = pd.to_datetime(g.date, utc=True)
    return g.sort_values(["t", "espn_id"]).reset_index(drop=True)


def _ridge(ih, ia, y, n, lam, prior):
    """argmin sum (y - (r_h - r_a))^2 + sum lam (r - prior)^2"""
    A = np.zeros((n, n))
    b = np.zeros(n)
    np.add.at(A, (ih, ih), 1.0)
    np.add.at(A, (ia, ia), 1.0)
    np.add.at(A, (ih, ia), -1.0)
    np.add.at(A, (ia, ih), -1.0)
    np.add.at(b, ih, y)
    np.add.at(b, ia, -y)
    A[np.diag_indices(n)] += lam
    return np.linalg.solve(A, b + lam * prior)


def _points(H, A, hs, as_, home, n, mu, half_hfa, prior):
    """Ridge on points: home = mu + o_h - d_a + half the home field, away the
    mirror. Solved through the normal equations built by index (no dense design
    matrix). Returns [offence..., defence...]."""
    M = np.zeros((2 * n, 2 * n))
    b = np.zeros(2 * n)
    yh, ya = hs - mu - half_hfa * home, as_ - mu + half_hfa * home
    for off, dfn, y in ((H, n + A, yh), (A, n + H, ya)):
        np.add.at(M, (off, off), 1.0)
        np.add.at(M, (dfn, dfn), 1.0)
        np.add.at(M, (off, dfn), -1.0)
        np.add.at(M, (dfn, off), -1.0)
        np.add.at(b, off, y)
        np.add.at(b, dfn, -y)
    M[np.diag_indices(2 * n)] += TOT_LAM
    return np.linalg.solve(M, b + TOT_LAM * prior)


def _fit(g: pd.DataFrame, walk: bool = True) -> tuple[dict, pd.DataFrame]:
    """(the model as of now, walk-forward predictions for every final from
    EVAL_FROM). Past seasons are fitted whole and hand on each team's final
    rating (next year's prior), the fitted home field and the FCS level; inside
    a season every week is predicted from the finals before it. walk=False
    skips those weekly replays (the slow part): the live model does not need them."""
    teams = sorted(set(g.home_id) | set(g.away_id))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    H, A = g.home_id.map(ix).to_numpy(), g.away_id.map(ix).to_numpy()
    home = 1.0 - g.neutral.to_numpy(float)
    hf, af = g.home_fbs.to_numpy() == 1, g.away_fbs.to_numpy() == 1
    hc, ac = g.home_conf.to_numpy(), g.away_conf.to_numpy()
    hs, as_ = g.hs.to_numpy(float), g.as_.to_numpy(float)
    season, week, stype = g.season.to_numpy(), g.week.to_numpy(), g.stype.to_numpy()
    final = (g.status == "F").to_numpy()
    tsec = g.t.astype("int64").to_numpy()
    current = int(season.max())

    last, last_fcs, hfas = {}, {}, []            # team -> (season, rating); FCS team -> rating; [(season, home field)]
    last_od, fcs_od, prev_mu, fcs_mean = {}, (-8.0, -20.0), None, FCS_START
    wf = {k: np.full(len(g), np.nan) for k in ("margin", "total", "gap", "opener")}
    out: dict = {}
    for s in sorted(set(season)):
        rows_s = np.where(season == s)[0]
        conf, fbs_now = {}, np.zeros(n, bool)
        for i in rows_s:                         # membership is known in August: use every listed game
            if hf[i]:
                conf[H[i]], fbs_now[H[i]] = hc[i], True
            if af[i]:
                conf[A[i]], fbs_now[A[i]] = ac[i], True
        gs = rows_s[final[rows_s]]
        have = bool(hfas)
        cm: dict = {}
        cm_od: dict = {}
        for t, c in conf.items():
            if c != INDEP:
                if t in last:
                    cm.setdefault(c, []).append(last[t][1])
                if t in last_od:
                    cm_od.setdefault(c, []).append(last_od[t][1:])
        cm = {c: float(np.mean(v)) for c, v in cm.items()}
        cm_od = {c: np.mean(np.array(v), axis=0) for c, v in cm_od.items()}

        def make_prior(fm: float) -> np.ndarray:
            p = np.zeros(n)
            for t in range(n):
                if fbs_now[t]:
                    target = cm.get(conf[t], 0.0)
                    p[t] = target + RHO ** (s - last[t][0]) * (last[t][1] - target) if t in last else (target if have else 0.0)
                else:
                    p[t] = fm + RHO_FCS * (last_fcs.get(t, fm) - fm)
            return p

        prior = make_prior(fcs_mean)
        lamv = np.where(fbs_now, LAM, LAM_FCS)
        past_h = [v for ss, v in hfas if ss not in HFA_SKIP][-HFA_WINDOW:]
        h = float(np.mean(past_h)) if past_h else HFA_START
        m = hs[gs] - as_[gs]
        both = hf[gs] & af[gs]
        prior_od = np.zeros(2 * n)
        for t in range(n):
            if fbs_now[t]:
                tgt = cm_od.get(conf[t], np.zeros(2))
                if t in last_od:
                    k = TOT_RHO ** (s - last_od[t][0])
                    prior_od[t], prior_od[n + t] = tgt[0] + k * (last_od[t][1] - tgt[0]), tgt[1] + k * (last_od[t][2] - tgt[1])
                else:
                    prior_od[t], prior_od[n + t] = tgt
            else:
                prior_od[t], prior_od[n + t] = fcs_od
        k_fbs = int(both.sum())
        mu_now = float((hs[gs][both].sum() + as_[gs][both].sum()) / (2 * k_fbs)) if k_fbs else None
        level = {t: (last[t][1] if t in last else 0.0) if conf[t] == INDEP else cm.get(conf[t], 0.0)
                 for t in range(n) if fbs_now[t]}

        def season_mu(done: np.ndarray) -> float | None:
            fb = hf[done] & af[done]
            k = int(fb.sum())
            now = float((hs[done][fb].sum() + as_[done][fb].sum()) / (2 * k)) if k else 0.0
            if prev_mu is None:
                return now if k else None
            return (k * now + TOT_MU_PRIOR_GAMES * prev_mu) / (k + TOT_MU_PRIOR_GAMES)

        # ---- walk-forward: each week from the finals that kicked off before it
        if walk and s >= EVAL_FROM and have:
            keys = sorted({(stype[i], week[i]) for i in rows_s}, key=lambda k: min(tsec[i] for i in rows_s if (stype[i], week[i]) == k))
            for st, wk in keys:
                rows_w = rows_s[(stype[rows_s] == st) & (week[rows_s] == wk)]
                done = gs[tsec[gs] < tsec[rows_w].min()]
                r = _ridge(H[done], A[done], (hs[done] - as_[done]) - h * home[done], n, lamv, prior) if len(done) else prior
                wf["margin"][rows_w] = r[H[rows_w]] - r[A[rows_w]] + h * home[rows_w]
                played = np.bincount(np.concatenate([H[done], A[done]]), minlength=n)
                wf["opener"][rows_w] = (played[H[rows_w]] == 0) | (played[A[rows_w]] == 0)
                mu_w = season_mu(done)
                if mu_w is not None:
                    od = _points(H[done], A[done], hs[done], as_[done], home[done], n, mu_w, h / 2, prior_od) if len(done) else prior_od
                    wf["total"][rows_w] = 2 * mu_w + od[H[rows_w]] + od[A[rows_w]] - od[n + H[rows_w]] - od[n + A[rows_w]]
                for i in rows_w:
                    if st == 2 and wk <= EARLY_WEEKS and H[i] in level and A[i] in level and (conf[H[i]] != conf[A[i]] or conf[H[i]] == INDEP):
                        wf["gap"][i] = level[H[i]] - level[A[i]]

        if s == current:
            r = _ridge(H[gs], A[gs], m - h * home[gs], n, lamv, prior) if len(gs) else prior
            mu = season_mu(gs)
            od = _points(H[gs], A[gs], hs[gs], as_[gs], home[gs], n, mu, h / 2, prior_od) if len(gs) and mu is not None else prior_od
            played = np.bincount(np.concatenate([H[gs], A[gs]]), minlength=n)
            centre = float(r[fbs_now].mean())
            out = {"season": int(s), "hfa": h, "mu": mu, "games": int(len(gs)), "fcs_mean": fcs_mean,
                   "rating": {teams[t]: float(r[t] - centre) for t in range(n)},      # a side yet to play sits at its prior
                   "off": {teams[t]: float(od[t]) for t in range(n)}, "def": {teams[t]: float(od[n + t]) for t in range(n)},
                   "played": {teams[t]: int(played[t]) for t in range(n) if played[t]},
                   "fbs": {teams[t] for t in range(n) if fbs_now[t]},
                   "conf": {teams[t]: c for t, c in conf.items()},
                   "level": {teams[t]: v for t, v in level.items()}}
            break

        # ---- a finished season: fit it whole, keep what the next one needs
        sel = both & (hc[gs] == ac[gs]) & (hc[gs] != INDEP) & (home[gs] == 1)       # conference games at a home site
        seen = np.zeros(n, bool)
        seen[H[gs]] = seen[A[gs]] = True
        h_est = h
        for _ in range(4):
            r = _ridge(H[gs], A[gs], m - h_est * home[gs], n, lamv, prior)
            h_est = float((m - (r[H[gs]] - r[A[gs]]))[sel].mean())
            if not have:                                   # first season: learn the FCS level from the data
                fcs_mean = float((r - r[fbs_now].mean())[seen & ~fbs_now].mean())
                prior = make_prior(fcs_mean)
        r = r - r[fbs_now].mean()                          # FBS average = 0
        for t in range(n):
            if fbs_now[t]:
                last[t] = (s, float(r[t]))
            elif seen[t]:
                last_fcs[t] = float(r[t])
        if (seen & ~fbs_now).any():
            fcs_mean = float(r[seen & ~fbs_now].mean())
        hfas.append((s, h_est))
        od = _points(H[gs], A[gs], hs[gs], as_[gs], home[gs], n, mu_now, h / 2, prior_od)
        o_off, d_off = od[:n][fbs_now].mean(), od[n:][fbs_now].mean()
        for t in range(n):
            if fbs_now[t]:
                last_od[t] = (s, float(od[t] - o_off), float(od[n + t] - d_off))
        if (seen & ~fbs_now).any():
            fcs_od = (float(od[:n][seen & ~fbs_now].mean() - o_off), float(od[n:][seen & ~fbs_now].mean() - d_off))
        prev_mu = mu_now
    return out, pd.DataFrame(wf, index=g.index)


def _scalars(q: pd.DataFrame) -> dict:
    """The fitted scalars on a set of walk-forward rows: the early-season
    conference slope, the spreads of error and the win-probability spread."""
    early = q[q.wf_gap.notna()]
    slope = float((early.wf_gap * (early.res - early.wf_margin)).sum() / (early.wf_gap ** 2).sum()) if len(early) > 100 else 0.0
    pred = q.wf_margin + slope * q.wf_gap.fillna(0.0)
    err = q.res - pred
    opener = q.wf_opener == 1
    sd_margin = float(np.sqrt((err[~opener] ** 2).mean()))
    won, preds = (q.res > 0).astype(int).tolist(), pred.tolist()
    return {"early_slope": slope, "sd_margin": sd_margin,
            "sd_opener": float(np.sqrt((err[opener] ** 2).mean())) if opener.sum() >= 100 else sd_margin,
            "sd_win": min((x / 4 for x in range(48, 97)), key=lambda sd: stats.log_loss([stats.ncdf(v / sd) for v in preds], won))}


def _measure(g: pd.DataFrame, wf: pd.DataFrame) -> dict:
    """Two things, kept apart on purpose.
    For pricing: the scalars, spreads and key-number weights fitted on every
    walk-forward row there is.
    For the report card: seasons from REPORT_FROM only (the ridge strengths
    were chosen on earlier seasons), each graded with scalars fitted on the
    seasons before it, so nothing is graded on games it was fitted on."""
    lines = pd.read_csv(LINES, dtype={"espn_id": str}).set_index("espn_id")
    q = g.join(wf.add_prefix("wf_"))
    q = q[(q.status == "F") & q.wf_margin.notna() & (q.home_fbs == 1) & (q.away_fbs == 1)].copy()
    q["res"] = q.hs - q.as_
    q["tot"] = q.hs + q.as_
    q = q.join(lines[["spread", "total"]].rename(columns={"spread": "home_spread", "total": "total_line"}), on="espn_id")
    q["line"] = -q.home_spread                                # points the home side was favoured by
    out = _scalars(q)
    tq = q[q.wf_total.notna()]
    k = q.dropna(subset=["line"])
    kt = k.dropna(subset=["total_line", "wf_total"])
    out.update(sd_total=float(np.sqrt(((tq.tot - tq.wf_total) ** 2).mean())),
               sd_market=float(np.sqrt(((k.res - k.line) ** 2).mean())),
               sd_total_market=float(np.sqrt(((kt.tot - kt.total_line) ** 2).mean())))
    out["weights"] = stats.fit_key_weights(k.res.astype(int).tolist(), k.line.tolist(), out["sd_market"])

    parts = []
    for season in sorted(x for x in q.season.unique() if x >= REPORT_FROM):
        sc = _scalars(q[q.season < season])
        r = q[q.season == season].copy()
        r["pred"] = r.wf_margin + sc["early_slope"] * r.wf_gap.fillna(0.0)
        r["prob"] = [stats.ncdf(v / sc["sd_win"]) for v in r.pred]
        parts.append(r)
    r = pd.concat(parts)
    won = (r.res > 0).astype(int).tolist()
    probs = r.prob.tolist()
    rt = r[r.wf_total.notna()]
    out.update(n=len(r), window=f"{int(r.season.min())} to {int(r.season.max())} seasons, walk-forward",
               accuracy=sum((p > 0.5) == bool(o) for p, o in zip(probs, won)) / len(won), brier=stats.brier(probs, won),
               mae=float((r.res - r.pred).abs().mean()), total_mae=float((rt.tot - rt.wf_total).abs().mean()),
               calibration=stats.calibration(probs, won))
    k = r.dropna(subset=["line"])
    out["mae_market"] = float((k.res - k.line).abs().mean())
    out["mae_same_games"] = float((k.res - k.pred).abs().mean())
    out["accuracy_market"] = float(((k.line > 0) == (k.res > 0))[k.line != 0].mean())
    out["model_weight"] = stats.ols_two(k.res.tolist(), k.pred.tolist(), k.line.tolist())[0]
    gap = k[(k.pred - k.line).abs() >= GAP_FLAG]
    side = np.sign(gap.pred - gap.line) * (gap.res - gap.line)
    out["gap_wins"], out["gap_losses"] = int((side > 0).sum()), int((side < 0).sum())
    out["noise"] = float((k.pred - k.line).abs().median())
    out["n_lines"] = len(k)
    kt = k.dropna(subset=["total_line", "wf_total"])
    out["total_mae_market"] = float((kt.tot - kt.total_line).abs().mean())
    out["total_weight"] = stats.ols_two(kt.tot.tolist(), kt.wf_total.tolist(), kt.total_line.tolist())[0]
    out["noise_total"] = float((kt.wf_total - kt.total_line).abs().median())
    return out


def fit_all() -> dict:
    """Everything slow: the weekly walk-forward replay and what is fitted from
    it. Runs offline; its result ships as FIT_FILE."""
    g = load_games()
    _mdl, wf = _fit(g)
    ev = _measure(g, wf)
    return {**ev, "weights": {str(k): v for k, v in ev["weights"].items()}, "fitted": dt.date.today().isoformat()}


def build() -> dict:
    """The live model: this season's ratings refitted from every final (one
    chain of ridge solves), priced with the stored scalars and weights."""
    g = load_games()
    mdl, _wf = _fit(g, walk=False)
    try:
        ev = json.loads(FIT_FILE.read_text())
    except (OSError, ValueError):
        ev = fit_all()                               # a fresh checkout without the shipped file
    ev["weights"] = {int(k): v for k, v in ev["weights"].items()}
    meta_teams = json.loads(TEAMS_FILE.read_text())
    info, confs = meta_teams["teams"], meta_teams["conferences"]
    cur = g[(g.season == mdl["season"]) & (g.status == "F")]
    record: dict = {}
    for hid, aid, a_, b_ in zip(cur.home_id, cur.away_id, cur.hs, cur.as_):
        for team, won in ((hid, a_ > b_), (aid, b_ > a_)):
            rec = record.setdefault(team, [0, 0])
            rec[0 if won else 1] += 1
    rank: dict = {}
    for r in g[g.season == mdl["season"]].itertuples():      # the latest poll rank each side carried
        for team, rk in ((r.home_id, r.home_rank), (r.away_id, r.away_rank)):
            rank[team] = int(rk) if not pd.isna(rk) else None
    names = dict(zip(g.home_id, g.home)) | dict(zip(g.away_id, g.away))
    cards = {}
    for tid in set(mdl["rating"]):
        t = info.get(tid, {})
        cards[tid] = {"id": tid, "name": t.get("name") or names.get(tid, tid), "abbr": t.get("abbr") or (names.get(tid, tid)[:4].upper()),
                      "logo": t.get("logo"), "color": f"#{t['color']}" if t.get("color") else None,
                      "alt": f"#{t['alt_color']}" if t.get("alt_color") else None,
                      "conference": (confs.get(mdl["conf"].get(tid, ""), {}) or {}).get("short"),
                      "full": t.get("full") or names.get(tid, tid)}
    by_name = {}
    for tid, c in cards.items():
        for key in (c["name"], c["full"], c["abbr"]):
            by_name.setdefault(key.lower(), tid)
    done = g[g.status == "F"]
    return {**mdl, "g": g, "ev": ev, "cards": cards, "by_name": by_name,
            "record": {t: f"{w}-{l}" for t, (w, l) in record.items()}, "rank": rank,
            "model_weight": max(0.0, min(1.0, ev["model_weight"])), "total_weight": max(0.0, min(1.0, ev["total_weight"])),
            "data_from": str(done.date.min())[:10], "data_to": str(done.date.max())[:10], "n_games": int(len(done))}


def model(force: bool = False) -> dict:
    global _model
    with _lock:
        if _model is None or force:
            _model = build()
        return _model


# ------------------------------------------------------------------ live schedule and lines
def _scoreboards() -> list[dict]:
    """The current week's events and, in bowl season, the postseason's."""
    out = []
    for params in ({}, {"seasontype": 3, "week": 1}):
        d = espn.get(f"{ESPN_CFB}/scoreboard", ttl=1800, params={"groups": FBS_GROUP, "limit": 300, **params}, pick=_slim)
        out += (d or {}).get("events") or []
    return out


def _slim(d: dict) -> dict:
    """The fields of a scoreboard page this module reads (a full page is megabytes)."""
    def comp(c: dict) -> dict:
        return {"date": c.get("date"), "neutralSite": c.get("neutralSite"), "conferenceCompetition": c.get("conferenceCompetition"),
                "status": {"type": {k: (c.get("status") or {}).get("type", {}).get(k) for k in ("name", "completed")},
                           "period": (c.get("status") or {}).get("period")},
                "notes": [{"headline": n.get("headline")} for n in (c.get("notes") or [])[:1]],
                "odds": [{"spread": o.get("spread"), "overUnder": o.get("overUnder"), "details": o.get("details"),
                          "provider": {"name": (o.get("provider") or {}).get("name")}} for o in (c.get("odds") or [])[:1] if o],
                "competitors": [{"homeAway": x.get("homeAway"), "score": x.get("score"), "curatedRank": x.get("curatedRank"),
                                 "team": {k: (x.get("team") or {}).get(k) for k in ("id", "location", "displayName", "conferenceId")}}
                                for x in c.get("competitors") or []]}
    return {"events": [{"id": e.get("id"), "season": e.get("season"), "week": e.get("week") or {}, "competitions": [comp(e["competitions"][0])]}
                       for e in d.get("events") or [] if e.get("competitions")]}


def _live_lines() -> dict[str, dict]:
    """espn id -> {line, total, text}: the line ESPN shows for games still to play."""
    out = {}
    for ev in _scoreboards():
        o = ((ev["competitions"][0].get("odds") or [{}])[0]) or {}
        if o.get("spread") is not None or o.get("overUnder") is not None:
            out[str(ev["id"])] = {"line": None if o.get("spread") is None else -float(o["spread"]),
                                  "total": o.get("overUnder"), "text": o.get("details"),
                                  "provider": (o.get("provider") or {}).get("name") or "ESPN line"}
    return out


def _parse_event(ev: dict, fbs: dict) -> dict | None:
    comp = ev["competitions"][0]
    sides = {c["homeAway"]: c for c in comp["competitors"]}
    if "home" not in sides or "away" not in sides:
        return None
    h, a = sides["home"], sides["away"]
    hid, aid = str(h["team"]["id"]), str(a["team"]["id"])
    if int(hid) <= 0 or int(aid) <= 0:                     # placeholder playoff slots
        return None
    st = comp["status"]["type"]
    name = st.get("name", "")
    status = ("F" if st.get("completed") and name in ("STATUS_FINAL", "STATUS_FORFEIT")
              else "S" if name in ("STATUS_SCHEDULED", "STATUS_IN_PROGRESS", "STATUS_HALFTIME", "STATUS_END_PERIOD", "STATUS_DELAYED")
              else "X")                                    # postponed or cancelled: never played

    def rank(c):
        r = (c.get("curatedRank") or {}).get("current")
        return r if isinstance(r, int) and 1 <= r <= 25 else ""

    notes = comp.get("notes") or []
    final = status == "F"
    return {"date": comp["date"], "season": ev["season"]["year"], "week": ev.get("week", {}).get("number", ""),
            "stype": ev["season"]["type"], "espn_id": str(ev["id"]), "status": status,
            "home_id": hid, "home": h["team"].get("location") or h["team"].get("displayName"),
            "away_id": aid, "away": a["team"].get("location") or a["team"].get("displayName"),
            "hs": int(float(h.get("score") or 0)) if final else "", "as_": int(float(a.get("score") or 0)) if final else "",
            "neutral": int(bool(comp.get("neutralSite"))), "conf_game": int(bool(comp.get("conferenceCompetition"))),
            "home_fbs": int(hid in fbs), "away_fbs": int(aid in fbs),
            "home_conf": fbs.get(hid, h["team"].get("conferenceId", "")), "away_conf": fbs.get(aid, a["team"].get("conferenceId", "")),
            "home_rank": rank(h), "away_rank": rank(a),
            "ot": max(0, int(comp["status"].get("period") or 0) - 4) if final else "",
            "note": (notes[0].get("headline") or "").strip() if notes else ""}


def _drop_model() -> None:
    """Forget the built model: the next request rebuilds it from the files."""
    global _model
    with _lock:
        _model = None


def refresh() -> bool:
    """Fold the current scoreboards into games.csv (new finals, new fixtures)
    and keep the line each upcoming game carries. True when a result changed."""
    events = _scoreboards()
    if not events:
        return False
    info = json.loads(TEAMS_FILE.read_text())["teams"]
    season = str(events[0]["season"]["year"])
    fbs = {tid: t["conf_by_season"][season] for tid, t in info.items() if season in t.get("conf_by_season", {})}
    rows = [r for r in (_parse_event(ev, fbs) for ev in events) if r]
    g = pd.read_csv(GAMES, dtype=str, keep_default_na=False)
    before = dict(zip(g.espn_id, g.status))
    fresh = pd.DataFrame(rows, columns=GAME_COLS).astype(str)
    g = pd.concat([g[~g.espn_id.isin(fresh.espn_id)], fresh]).sort_values(["date", "espn_id"])
    g.to_csv(GAMES, index=False)
    live = _live_lines()
    if live:
        ln = pd.read_csv(LINES, dtype=str, keep_default_na=False)
        add = pd.DataFrame([{"espn_id": k, "spread": -v["line"] if v["line"] is not None else "", "total": v["total"] or ""}
                            for k, v in live.items()], columns=ln.columns).astype(str).replace("nan", "")
        pd.concat([ln[~ln.espn_id.isin(add.espn_id)], add]).to_csv(LINES, index=False)
    changed = any(before.get(r["espn_id"]) != r["status"] for r in rows)
    if changed:
        _drop_model()
    return changed


# ------------------------------------------------------------------ lookups
def _resolve(name: str, m: dict) -> str:
    key = (name or "").strip()
    if key in m["cards"]:
        return key
    return m["by_name"][key.lower()]


def _rating_text(x: float) -> str:
    return f"{x:+.1f} pts"


def _card(tid: str, m: dict) -> dict:
    c = {k: v for k, v in m["cards"][tid].items() if k != "full"}
    rating = m["rating"].get(tid, m["fcs_mean"])
    return {**c, "elo": round(rating, 1), "rating_text": _rating_text(rating), "record": m["record"].get(tid),
            "rank": m["rank"].get(tid)}


def teams() -> list[dict]:
    m = model()
    return sorted((_card(t, m) for t in m["fbs"]), key=lambda c: c["name"])


def upcoming(days: int = 14) -> list[dict]:
    m = model()
    g = m["g"]
    now = pd.Timestamp.now(tz="UTC")
    todo = g[(g.status == "S") & (g.t >= now - pd.Timedelta(hours=5)) & (g.t <= now + pd.Timedelta(days=days))]
    lines = _live_lines()
    out = []
    for r in todo.itertuples():
        ln = lines.get(r.espn_id, {})
        out.append({"home_id": r.home_id, "away_id": r.away_id, "home": m["cards"][r.home_id]["name"], "away": m["cards"][r.away_id]["name"],
                    "home_team": _card(r.home_id, m), "away_team": _card(r.away_id, m),
                    "kickoff": r.date, "date": r.date[:10], "live": r.t <= now, "neutral": bool(r.neutral),
                    "book_line": ln.get("text"), "book_total": ln.get("total"), "league": "College Football",
                    "week": None if pd.isna(r.week) else int(r.week), "round": r.note if isinstance(r.note, str) and r.note else None})
    return out


def h2h(home: str, away: str, n: int = 8) -> list[dict]:
    m = model()
    h, a = _resolve(home, m), _resolve(away, m)
    g = m["g"]
    q = g[(g.status == "F") & (((g.home_id == h) & (g.away_id == a)) | ((g.home_id == a) & (g.away_id == h)))].tail(n)
    return [{"date": r.date[:10], "home": r.home, "away": r.away, "score": f"{int(r.hs)}-{int(r.as_)}"} for r in q.itertuples()][::-1]


# ------------------------------------------------------------------ prediction
def _numbers(h: str, a: str, neutral: bool, m: dict) -> dict:
    """The model's own numbers for a pairing and, when the game is on the
    schedule, its facts (site, week, line)."""
    g, ev = m["g"], m["ev"]
    todo = g[(g.status == "S") & (g.home_id == h) & (g.away_id == a)]
    row = todo.iloc[0] if len(todo) else None
    if row is not None:
        neutral = bool(row.neutral)
    hfa = 0.0 if neutral else m["hfa"]
    rh, ra = m["rating"].get(h, m["fcs_mean"]), m["rating"].get(a, m["fcs_mean"])
    early = 0.0
    L, C = m["level"], m["conf"]
    if row is not None and int(row.stype) == 2 and int(row.week) <= EARLY_WEEKS and h in L and a in L and (C[h] != C[a] or C[h] == INDEP):
        early = ev["early_slope"] * (L[h] - L[a])
    opener = m["played"].get(h, 0) == 0 or m["played"].get(a, 0) == 0
    total = None
    if m["mu"] is not None:
        O, D = m["off"], m["def"]
        total = float(2 * m["mu"] + O.get(h, 0.0) + O.get(a, 0.0) - D.get(h, 0.0) - D.get(a, 0.0))
    return {"row": row, "neutral": neutral, "hfa": hfa, "early": early, "opener": opener, "rh": rh, "ra": ra,
            "model_mu": float(rh - ra + hfa + early), "model_total": total,
            "sd_model": ev["sd_opener"] if opener else ev["sd_margin"]}


def predict(home: str, away: str, neutral: bool = False, date=None) -> dict:
    """`date` is accepted for interface parity; the schedule decides the
    game's own facts when the pairing is on it."""
    m = model()
    h, a = _resolve(home, m), _resolve(away, m)
    ev = m["ev"]
    x = _numbers(h, a, neutral, m)
    row = x["row"]
    hc, ac = _card(h, m), _card(a, m)
    hname, aname = hc["name"], ac["name"]
    live = _live_lines().get(row.espn_id) if row is not None else None
    line = live["line"] if live else None
    tline = live["total"] if live else None
    w = ev["weights"]
    fbs_game = h in m["fbs"] and a in m["fbs"]
    if line is not None:
        anchored = stats.anchor_mu(line, ev["sd_market"], w)
        mu, sigma = anchored + m["model_weight"] * (x["model_mu"] - line), ev["sd_market"]
    else:
        mu, sigma = x["model_mu"], x["sd_model"]
    model_total = x["model_total"] if x["model_total"] is not None else 2 * 27.0
    total_mu = margin.best_estimate(model_total, tline, m["total_weight"])
    total_sigma = ev["sd_total_market"] if tline is not None else ev["sd_total"]
    fields, _pmf, _tpmf = margin.tables(hname, aname, mu, sigma, total_mu, total_sigma, band_edges=BANDS,
                                        spread_step=3.5, total_step=3.5, close_within=7, key_weights=w, key_margins=KEY_MARGINS)
    market = {"line": line, "total": tline, "text": live["text"], "provider": live["provider"]} if live else None
    note = "College football has no public injury report, so absences are not in the number."

    def side(card: dict, tid: str) -> dict:
        return {**card, "rest_days": None, "injuries": [], "injuries_unavailable": True, "injuries_note": note,
                "games_played": m["played"].get(tid, 0)}

    adjustments = [{"key": "home_field", "label": "Home field", "value": round(x["hfa"], 2), "unit": "pts", "basis": "fitted", "applies_to": "margin"},
                   {"key": "conference", "label": "Early-season conference term", "value": round(x["early"], 2), "unit": "pts",
                    "basis": "fitted", "applies_to": "margin"}]
    gap_r = x["rh"] - x["ra"]
    model_spread = f"{(hc if x['model_mu'] >= 0 else ac)['abbr']} -{abs(x['model_mu']):.1f}"
    factors = [
        analysis.factor("rating", "Team ratings", f"{hname} {_rating_text(x['rh'])}, {aname} {_rating_text(x['ra'])} against the average FBS team",
                        "home" if gap_r >= 0 else "away", analysis.sized(gap_r, 4, 10), "fitted", gap_r, "pts"),
        analysis.factor("home_field", "Home field", "Neutral site: no home edge" if x["neutral"] else f"Worth {x['hfa']:.1f} points, the mean of the last three fitted seasons",
                        "neutral" if x["neutral"] else "home", analysis.sized(x["hfa"], 1.5, 3), "fitted", x["hfa"], "pts"),
    ]
    if abs(x["early"]) >= 0.05:
        factors.append(analysis.factor("conference", "Conference strength", "Early in the season each side's conference still tells part of the story",
                                       "home" if x["early"] > 0 else "away", analysis.sized(x["early"], 1, 2.5), "fitted", x["early"], "pts"))
    for card in (hc, ac):
        if card.get("rank"):
            factors.append(analysis.factor("rank", "Poll rank", f"{card['name']} are ranked {card['rank']} in the poll (context only)", "neutral", "small", "reported"))
    good, bad = [], []
    (good if row is not None else bad).append("the game is on the schedule" if row is not None else "this pairing is not on the schedule")
    (bad if x["opener"] else good).append("a side has not played yet this season, so its rating is a preseason prior" if x["opener"]
                                          else f"{min(m['played'].get(h, 0), m['played'].get(a, 0))} or more games played by each side this season")
    if not fbs_game:
        bad.append("an FCS side is involved, rated from few games against FBS teams")
    if row is not None and int(row.stype) == 3:
        bad.append("bowl and playoff games carry opt-outs and long layoffs the ratings cannot see")
    views = [analysis.market_view("spread", model_spread, live["text"] if live and line is not None else None,
                                  None if line is None else x["model_mu"] - line, "pts", ev["noise"],
                                  pick=None if line is None else f"{(hname if x['model_mu'] > line else aname)} {(-line if x['model_mu'] > line else line):+g}"),
             analysis.market_view("total", f"{model_total:.1f}", None if tline is None else f"{tline:g}",
                                  None if tline is None else model_total - tline, "pts", ev["noise_total"],
                                  pick=None if tline is None else f"{'Over' if model_total > tline else 'Under'} {tline:g}")]
    read = analysis.build(
        f"{(hname if x['model_mu'] >= 0 else aname)} by {abs(x['model_mu']):.1f} on our ratings", factors,
        ["No player information exists for college football: a quarterback injury, an opt-out or a transfer is invisible to the ratings.",
         "A gap of five or more points from the books' number has been a warning in this league, not an opportunity."],
        good, bad, views, record=margin.record_text(ev["gap_wins"], ev["gap_losses"], GAP_FLAG),
        model_beats_market=m["model_weight"] > 0.25)
    priced_from = (f"the market line, moved toward our ratings by the weight their record has earned ({m['model_weight']:.0%})"
                   if line is not None else "our ratings, because no market line is posted")
    explain = [
        {"title": "Ratings", "text": f"Every team carries a rating in points against the average FBS side, refitted each week from every result this season "
                                     f"with the opponents it came against. A team's preseason prior is last year's rating pulled toward its conference. "
                                     f"{hname} {_rating_text(x['rh'])}, {aname} {_rating_text(x['ra'])}."},
        {"title": "Home field", "text": ("This game is at a neutral site, so no home edge applies. " if x["neutral"] else f"Home field is worth {x['hfa']:.1f} points. ")
                                        + (f"Early in the season the gap between the two conferences adds {x['early']:+.1f}. " if abs(x["early"]) >= 0.05 else "")
                                        + f"Our ratings make it {model_spread}."},
        {"title": "The market", "text": (f"The books have {live['text']}" + (f" with a total of {tline:g}" if tline is not None else "") + ". " if live else "No line is posted for this pairing. ")
                                        + f"On {ev['n_lines']:,} games replayed without peeking, the closing spread missed by {ev['mae_market']:.1f} points on average and our ratings by "
                                          f"{ev['mae_same_games']:.1f}; beside the line our number earned a weight of {ev['model_weight']:.2f}. So this page prices from {priced_from}."},
        {"title": "From a number to chances", "text": f"College results scatter widely: about {sigma:.1f} points around the number. The curve is reweighted by how often each margin has really "
                                                      f"occurred (3, 7, 10, 14 and 17 are the common ones): here the game ends exactly 3 apart {fields['key_numbers'][0]['prob']:.1%} of the time. "
                                                      f"Summing it gives {fields['win_prob']['home']:.1%} for {hname}."},
        {"title": "The total", "text": f"Each side's offence and defence against the season's scoring level give {model_total:.1f} points on our numbers"
                                       + (f"; the books' total is {tline:g}." if tline is not None else ".") + f" Totals scatter by about {total_sigma:.1f} points."},
        {"title": "How good is this?", "text": f"Over {ev['n']:,} FBS games ({ev['window']}), our ratings picked {ev['accuracy']:.1%} of winners and missed the margin by {ev['mae']:.1f} points. "
                                               f"The closing line is the better number; the ratings are a second opinion."},
    ]
    caveats = [note]
    if row is None:
        caveats.append("This pairing is not on the schedule: the numbers use current ratings and the site you chose.")
    return {
        "sport": "cfb", "league": "College Football", "market": market, "home": side(hc, h), "away": side(ac, a),
        "neutral_venue": x["neutral"], "date": row.date[:10] if row is not None else None,
        **fields, "half_time": None, "basis": "market" if line is not None else "model",
        "model_view": {"margin": round(x["model_mu"], 1), "total": round(model_total, 1),
                       "home_win": round(stats.ncdf(x["model_mu"] / ev["sd_win"]), 4), "spread": model_spread},
        "adjustments": adjustments,
        "inputs": {"rating_gap": round(gap_r, 2), "home_field_pts": round(x["hfa"], 2), "sd_margin": round(sigma, 1),
                   "sd_total": round(total_sigma, 1), "model_weight": round(m["model_weight"], 3), "games": m["n_games"],
                   "seasons": m["season"] - int(m["data_from"][:4]) + 1},
        "explain": explain, "analysis": read, "round": row.note if row is not None and isinstance(row.note, str) and row.note else None,
        "elo_history": {"home": [], "away": []}, "h2h": h2h(h, a), "caveats": caveats,
    }


# ------------------------------------------------------------------ market and reports
def grade_odds(key: str | None = None) -> dict:
    """The college football Edge board: prices against the sharp-weighted fair
    price; the model is a second opinion."""
    m = model()
    ev = m["ev"]
    weight = {"h2h": 1.0 - m["model_weight"], "spreads": 1.0 - m["model_weight"], "totals": 1.0 - m["total_weight"], "*": 1.0}

    def per_event(event: dict) -> dict | None:
        try:
            h, a = _resolve(event.get("home_team"), m), _resolve(event.get("away_team"), m)
        except KeyError:
            return None
        if h not in m["fbs"] or a not in m["fbs"]:
            return None
        x = _numbers(h, a, False, m)
        pmf = stats.margin_pmf(x["model_mu"], x["sd_model"], ev["weights"])
        tpmf = stats.total_pmf(x["model_total"] or 54.0, ev["sd_total"])
        return margin.edge_spec(event["home_team"], event["away_team"], pmf, tpmf, sigma=ev["sd_market"], total_sigma=ev["sd_total_market"],
                                market_weight=weight, key_weights=ev["weights"], extra={"home_id": h, "away_id": a})

    return edge.edges("cfb", ["americanfootball_ncaaf"], "h2h,spreads,totals", key, per_event=per_event, window_h=10 * 24)


def meta() -> dict:
    m = model()
    ev = m["ev"]
    return {"games": m["n_games"], "data_from": m["data_from"], "data_to": m["data_to"], "season": str(m["season"]),
            "eval": {"window": ev["window"], "games": ev["n"], "accuracy": round(ev["accuracy"], 4), "brier": round(ev["brier"], 4),
                     "spread_mae": round(ev["mae"], 2), "method": "every week predicted from the finals before it"},
            "fit": {"home_field_pts": round(m["hfa"], 2), "sd_margin": round(ev["sd_margin"], 2), "sd_margin_opener": round(ev["sd_opener"], 2),
                    "sd_total": round(ev["sd_total"], 2), "sd_win": ev["sd_win"], "early_slope": round(ev["early_slope"], 3),
                    "model_weight": round(m["model_weight"], 3), "key_weights": {str(k): round(ev["weights"][k], 2) for k in KEY_MARGINS},
                    "teams": len(m["fbs"]), "games": m["games"]}}


def report() -> dict:
    m = model()
    ev = m["ev"]
    n_gap = ev["gap_wins"] + ev["gap_losses"]
    return {
        "sport": "cfb", "window": ev["window"], "n": ev["n"],
        "headline": [{"label": "Winners picked", "value": f"{ev['accuracy']:.1%}"},
                     {"label": "Our margin error", "value": f"{ev['mae']:.1f} pts"},
                     {"label": "Closing line error", "value": f"{ev['mae_market']:.1f} pts"},
                     {"label": "Closing favourite won", "value": f"{ev['accuracy_market']:.1%}"}],
        "calibration": ev["calibration"],
        "vs_market": {"available": True,
                      "note": "The closing line is the better number, and big gaps from it have lost. The model is a second opinion.",
                      "rows": [{"label": "Weight the model earns beside the closing spread", "value": f"{ev['model_weight'] + 0.0:.2f}".replace("-0.00", "0.00")},
                               {"label": f"Our side when {GAP_FLAG:g}+ points from the close", "value": f"{ev['gap_wins']}-{ev['gap_losses']} ({ev['gap_wins'] / n_gap:.1%})"},
                               {"label": "Total error, ours and the closing total", "value": f"{ev['total_mae']:.1f} and {ev['total_mae_market']:.1f} pts"}]},
        "method": "Every week is predicted from the finals that kicked off before it, with priors from earlier seasons only.",
        "notes": [f"The four ridge strengths were chosen on 2020-22, so the card grades {REPORT_FROM} onward only; every other fitted number "
                  "used on a season comes from the seasons before it.",
                  "The stored line is the last value ESPN kept before kick-off, from one sportsbook in recent seasons.",
                  "There is no injury, depth-chart or weather input for college football.",
                  f"Constants were fitted and this card was graded on {ev['fitted']}; ratings are refitted from every result."],
    }
