#!/usr/bin/env python3
"""Walk-forward evaluation of college football (FBS) rating models on the real backfill.

Reads data/cfb/games.csv (and data/cfb/lines.csv when present). Needs only numpy and pandas.

Rule for every number: a game is predicted using only games that finished before
its own ESPN week began (the bowl "week" is one batch, so no bowl sees another
bowl). Hyper-parameters are chosen on the DEV seasons (2020 to 2022, with 2019 as
burn-in) and the headline numbers are reported on the TEST seasons (2023 to
2026), which took no part in any choice.

Models
  elo     Elo with a margin-of-victory multiplier, home field in Elo points,
          regression between seasons, one pooled FCS rating
  ridge   opponent-adjusted margin rating in points, refit every week:
              minimise  sum (margin - hfa*home - (r_home - r_away))^2
                        + lam * sum (r_team - prior_team)^2
          prior_team = conference mean + rho * (last rating - conference mean)
  hybrid  linear blend of the two predicted margins
  totals  the same ridge on points scored and allowed (offence and defence parts)
  fpi     ESPN's Football Power Index as it stood before each game (data/cfb/fpi_weekly.csv):
          an outside benchmark, a blend partner for the model, and a candidate preseason prior

Run:  python cfb_eval.py            prints tables, writes cfb_eval_results.json
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
DATA = REPO / "data" / "cfb"
OUT = Path(__file__).resolve().parent / "cfb_eval_results.json"
DEV = (2020, 2021, 2022)
TEST = (2023, 2024, 2025, 2026)
FCS = "FCS"
INDEP = "18"                       # ESPN group id of "FBS Independents": not a real conference

_erf = np.vectorize(math.erf, otypes=[float])


def power_flags(g):
    """(home is power conference, away is power conference). ESPN group ids: 1 ACC, 4 Big 12, 5 Big Ten, 8 SEC,
    and 9 Pac-12 up to 2023 (after that the Pac-12 is two teams, then a rebuilt league of former Mountain West sides)."""
    def flag(conf):
        return (conf.isin({"1", "4", "5", "8"}) | ((conf == "9") & (g.season <= 2023))).to_numpy()
    return flag(g.home_conf), flag(g.away_conf)


def phi(x):
    return 0.5 * (1.0 + _erf(np.asarray(x, float) / math.sqrt(2.0)))


# ------------------------------------------------------------------ data

def load():
    g = pd.read_csv(DATA / "games.csv", dtype={"espn_id": str, "home_id": str, "away_id": str,
                                               "home_conf": str, "away_conf": str})
    g = g[g.status == "F"].copy()
    g["t"] = pd.to_datetime(g.date, utc=True)
    g = g.sort_values(["t", "espn_id"]).reset_index(drop=True)
    g["m"] = (g.hs - g.as_).astype(float)
    g["tot"] = (g.hs + g.as_).astype(float)
    g["both"] = (g.home_fbs == 1) & (g.away_fbs == 1)
    g["home"] = 1.0 - g.neutral
    g["same_conf"] = g.both & (g.home_conf == g.away_conf) & (g.home_conf != INDEP)
    key = g.season.astype(str) + "_" + g.stype.astype(str) + "_" + g.week.astype(str).str.zfill(3)
    order = g.groupby(key).t.min().sort_values()
    g["batch"] = key.map({k: i for i, k in enumerate(order.index)})   # one ESPN week, in time order
    lf = DATA / "lines.csv"
    if lf.exists():
        g = g.merge(pd.read_csv(lf, dtype={"espn_id": str}), on="espn_id", how="left")
    return g


def keys(g, fcs):
    """Team key per side. fcs='pooled': every non-FBS side is one team called FCS; 'individual': its own id."""
    if fcs == "pooled":
        return (pd.Series(np.where(g.home_fbs == 1, g.home_id, FCS), index=g.index),
                pd.Series(np.where(g.away_fbs == 1, g.away_id, FCS), index=g.index))
    return g.home_id, g.away_id


# ------------------------------------------------------------------ elo

def run_elo(g, K=40.0, H=40.0, regress=0.2, fcs0=1150.0, mov=True, conf_mean=False):
    """Sequential Elo. Returns the pre-game rating gap (home minus away, home field included)."""
    hk, ak = keys(g, "pooled")
    R, conf_of, season, out = {}, {}, None, np.zeros(len(g))
    first = g.season.iloc[0]
    for i, (s, h, a, m, home, hc, ac) in enumerate(zip(g.season, hk, ak, g.m, g.home, g.home_conf, g.away_conf)):
        if s != season:
            if season is not None:
                fb = [k for k in R if k != FCS]
                mean = float(np.mean([R[k] for k in fb]))
                cm = {}
                for k in fb:
                    cm.setdefault(conf_of.get(k), []).append(R[k])
                cm = {c: float(np.mean(v)) for c, v in cm.items()}
                for k in fb:
                    target = cm[conf_of[k]] if (conf_mean and conf_of[k] != INDEP) else mean
                    R[k] = target + (1.0 - regress) * (R[k] - target)
            season = s
        for k, c in ((h, hc), (a, ac)):
            if k not in R:
                if k == FCS:
                    R[k] = fcs0
                elif s == first:
                    R[k] = 1500.0
                else:                                   # new to FBS: start at its new conference's mean
                    peers = [R[x] for x in R if x != FCS and conf_of.get(x) == c]
                    R[k] = float(np.mean(peers)) if peers else 1400.0
            conf_of[k] = c
        d = R[h] - R[a] + H * home
        out[i] = d
        e = 1.0 / (1.0 + 10.0 ** (-d / 400.0))
        sc = 1.0 if m > 0 else (0.0 if m < 0 else 0.5)
        mult = 1.0
        if mov:
            dw = d if m > 0 else -d
            mult = math.log(abs(m) + 1.0) * 2.2 / (0.001 * dw + 2.2)
        delta = K * mult * (sc - e)
        R[h] += delta
        R[a] -= delta
    return out


# ------------------------------------------------------------------ ridge

def solve_ridge(ih, ia, y, n, lam, prior, w=None):
    """argmin sum w (y - (r_h - r_a))^2 + sum lam (r - prior)^2    (lam is a vector, one value per team)"""
    A = np.zeros((n, n))
    b = np.zeros(n)
    w = np.ones(len(y)) if w is None else w
    np.add.at(A, (ih, ih), w)
    np.add.at(A, (ia, ia), w)
    np.add.at(A, (ih, ia), -w)
    np.add.at(A, (ia, ih), -w)
    np.add.at(b, ih, w * y)
    np.add.at(b, ia, -w * y)
    A[np.diag_indices(n)] += lam
    return np.linalg.solve(A, b + lam * prior)


def run_ridge(g, lam=3.0, rho=0.7, cap=0.0, conf_prior=True, fcs="individual", lam_fcs=1.0,
              hfa="conf", decay=None, hfa_window=3, return_state=False, kappa=1.0, kappa_fcs=1.0,
              ext=None, ext_w=0.0):
    """Weekly-refit ridge margin rating; predicted home margin for every game (NaN in the first season).

    conf_prior  True: a team's preseason prior is pulled toward its conference's mean; False: toward 0
    fcs         'individual' (each FCS side has its own rating, prior = the FCS mean) or 'pooled'
    hfa         'conf' = fitted on same-conference true-home games of earlier seasons,
                'all' = on every FBS v FBS true-home game, or a number
    decay       None, or weeks: a game `a` weeks old gets weight exp(-a / decay)
    kappa       the conference mean in the preseason prior is multiplied by this: above 1 means
                "the gaps between conferences keep widening over the offseason". kappa_fcs: the same
                for the FCS mean (FCS sides sit about 30 points below the FBS average)
    ext, ext_w  an outside preseason rating {season: {team_id: points}} and the weight it gets in the prior
    """
    hk, ak = keys(g, fcs)
    teams = sorted(set(hk) | set(ak))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    H, A = hk.map(ix).to_numpy(), ak.map(ix).to_numpy()
    m = np.clip(g.m.to_numpy(), -cap, cap) if cap else g.m.to_numpy()
    home, season, batch = g.home.to_numpy(), g.season.to_numpy(), g.batch.to_numpy()
    hcs, acs = g.home_conf.to_numpy(), g.away_conf.to_numpy()
    hf, af = g.home_fbs.to_numpy(), g.away_fbs.to_numpy()
    both, same = g.both.to_numpy(), g.same_conf.to_numpy()
    pred = np.full(len(g), np.nan)
    last, last_fcs, hfas, state = {}, {}, [], {}
    fcs_mean = -28.0                                   # start value only: re-estimated in the burn-in season
    for s in sorted(set(season)):
        gs = np.where(season == s)[0]
        conf, fbs_now = {}, np.zeros(n, bool)
        for i in gs:
            if hf[i]:
                conf[H[i]], fbs_now[H[i]] = hcs[i], True
            if af[i]:
                conf[A[i]], fbs_now[A[i]] = acs[i], True
        have = bool(hfas)
        cm = {}
        for t, c in conf.items():
            if t in last and c != INDEP:
                cm.setdefault(c, []).append(last[t][1])
        cm = {c: float(np.mean(v)) for c, v in cm.items()}

        def make_prior(fm):
            p = np.zeros(n)
            fm_k = fm * kappa_fcs if have else fm
            for t in range(n):
                if teams[t] == FCS:
                    p[t] = last[t][1] * (kappa_fcs if have else 1.0) if t in last else fm
                elif fbs_now[t]:
                    target = cm.get(conf[t], 0.0) if conf_prior else 0.0
                    if t in last:
                        k = rho ** (s - last[t][0])              # a season off (2020 opt-outs) shrinks twice
                        p[t] = kappa * target + k * (last[t][1] - target)
                        if ext and ext_w and teams[t] in ext.get(int(s), {}):
                            p[t] = (1.0 - ext_w) * p[t] + ext_w * ext[int(s)][teams[t]]
                    else:
                        p[t] = kappa * cm.get(conf[t], 0.0) if have else 0.0   # new to FBS: its conference's mean
                else:
                    p[t] = fm_k + 0.5 * (last_fcs.get(t, fm) - fm)
            return p

        prior = make_prior(fcs_mean)
        lamv = np.full(n, float(lam))
        if fcs == "individual":
            lamv[~fbs_now] = lam_fcs
        if isinstance(hfa, (int, float)):
            h = float(hfa)
        else:
            past_h = [v for ss, v in hfas if ss != 2020][-hfa_window:]      # 2020 had empty stadiums
            h = float(np.mean(past_h)) if past_h else 2.5
        if have:
            for b in sorted(np.unique(batch[gs])):
                cur, past = gs[batch[gs] == b], gs[batch[gs] < b]
                if len(past):
                    w = np.exp(-(b - batch[past]) / decay) if decay else None
                    r = solve_ridge(H[past], A[past], m[past] - h * home[past], n, lamv, prior, w)
                else:
                    r = prior
                pred[cur] = r[H[cur]] - r[A[cur]] + h * home[cur]
        # end-of-season fit: ratings carried into next season's prior, home field fitted for later seasons
        sel = (same[gs] if hfa == "conf" else both[gs]) & (home[gs] == 1)
        h_est = h
        for _ in range(4):
            r = solve_ridge(H[gs], A[gs], m[gs] - h_est * home[gs], n, lamv, prior)
            h_est = float((m[gs] - (r[H[gs]] - r[A[gs]]))[sel].mean())
            if not have and fcs == "individual":       # burn-in season: learn the FCS level from the data
                r0 = r - r[fbs_now].mean()
                seen = np.zeros(n, bool)
                seen[H[gs]] = seen[A[gs]] = True
                fcs_mean = float(r0[seen & ~fbs_now].mean())
                prior = make_prior(fcs_mean)
        r = r - r[fbs_now].mean()                      # FBS average = 0
        seen = np.zeros(n, bool)
        seen[H[gs]] = seen[A[gs]] = True
        for t in range(n):
            if teams[t] == FCS or fbs_now[t]:
                last[t] = (s, float(r[t]))
            elif seen[t]:
                last_fcs[t] = float(r[t])
        if fcs == "individual" and (seen & ~fbs_now).any():
            fcs_mean = float(r[seen & ~fbs_now].mean())
        hfas.append((s, h_est))
        state[int(s)] = {"hfa": h_est, "hfa_used": h, "fcs_mean": fcs_mean,
                         "r": {teams[t]: float(r[t]) for t in range(n) if seen[t]},
                         "fbs": {teams[t] for t in range(n) if fbs_now[t]},
                         "conf": {teams[t]: c for t, c in conf.items()}}
    return (pred, state) if return_state else pred


def run_offdef(g, lam=9.0, rho=0.6, half_hfa=1.25):
    """Ridge on points: pts_home = mu + o_h - d_a + half_hfa, pts_away = mu + o_a - d_h - half_hfa.
    Priors pull offence and defence parts toward the conference mean. Returns the predicted total."""
    hk, ak = keys(g, "individual")
    teams = sorted(set(hk) | set(ak))
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    H, A = hk.map(ix).to_numpy(), ak.map(ix).to_numpy()
    hs, as_ = g.hs.to_numpy(float), g.as_.to_numpy(float)
    home, season, batch, both = g.home.to_numpy(), g.season.to_numpy(), g.batch.to_numpy(), g.both.to_numpy()
    hcs, acs, hf, af = g.home_conf.to_numpy(), g.away_conf.to_numpy(), g.home_fbs.to_numpy(), g.away_fbs.to_numpy()
    pred = np.full(len(g), np.nan)

    def fit(rows, mu, prior, lamv):
        k = len(rows)
        X = np.zeros((2 * k, 2 * n))
        r = np.arange(k)
        X[r, H[rows]] = 1
        X[r, n + A[rows]] = -1
        X[k + r, A[rows]] = 1
        X[k + r, n + H[rows]] = -1
        y = np.concatenate([hs[rows] - mu - half_hfa * home[rows], as_[rows] - mu + half_hfa * home[rows]])
        return np.linalg.solve(X.T @ X + np.diag(lamv), X.T @ y + lamv * prior)

    last, prev_mu = {}, None
    fcs_o, fcs_d = -8.0, -20.0
    for s in sorted(set(season)):
        gs = np.where(season == s)[0]
        conf, fbs_now = {}, np.zeros(n, bool)
        for i in gs:
            if hf[i]:
                conf[H[i]], fbs_now[H[i]] = hcs[i], True
            if af[i]:
                conf[A[i]], fbs_now[A[i]] = acs[i], True
        cm = {}
        for t, c in conf.items():
            if t in last and c != INDEP:
                cm.setdefault(c, []).append(last[t][1:])
        cm = {c: np.mean(np.array(v), axis=0) for c, v in cm.items()}
        prior = np.zeros(2 * n)
        for t in range(n):
            if fbs_now[t]:
                tgt = cm.get(conf[t], np.zeros(2))
                if t in last:
                    k = rho ** (s - last[t][0])
                    prior[t], prior[n + t] = tgt[0] + k * (last[t][1] - tgt[0]), tgt[1] + k * (last[t][2] - tgt[1])
                else:
                    prior[t], prior[n + t] = tgt
            else:
                prior[t], prior[n + t] = fcs_o, fcs_d
        lamv = np.full(2 * n, float(lam))
        if prev_mu is not None:
            for b in sorted(np.unique(batch[gs])):
                cur, past = gs[batch[gs] == b], gs[batch[gs] < b]
                pb = past[both[past]]
                k = len(pb)
                mu_now = (hs[pb].sum() + as_[pb].sum()) / (2 * k) if k else prev_mu
                mu = (k * mu_now + 150 * prev_mu) / (k + 150)   # league scoring level: last season, updated as games arrive
                p = fit(past, mu, prior, lamv) if len(past) else prior
                pred[cur] = 2 * mu + p[H[cur]] + p[A[cur]] - p[n + H[cur]] - p[n + A[cur]]
        fb = gs[both[gs]]
        mu_s = (hs[fb].sum() + as_[fb].sum()) / (2 * len(fb))
        p = fit(gs, mu_s, prior, lamv)
        o_off, d_off = p[:n][fbs_now].mean(), p[n:][fbs_now].mean()
        seen = np.zeros(n, bool)
        seen[H[gs]] = seen[A[gs]] = True
        for t in range(n):
            if fbs_now[t]:
                last[t] = (s, float(p[t] - o_off), float(p[n + t] - d_off))
        if (seen & ~fbs_now).any():
            fcs_o = float(p[:n][seen & ~fbs_now].mean() - o_off)
            fcs_d = float(p[n:][seen & ~fbs_now].mean() - d_off)
        prev_mu = mu_s
    return pred


def run_rates(g, n0=4.0):
    """Baseline for totals with no opponent adjustment: each side's points for and against per game this
    season, with last season's averages counted as n0 games. total = mean(PF_h, PA_a) + mean(PF_a, PA_h)."""
    hk, ak = keys(g, "pooled")
    pred = np.full(len(g), np.nan)
    cur, prev, season, mu_prev = {}, {}, None, None
    acc = []
    for i, (s, h, a, hs, as_, b) in enumerate(zip(g.season, hk, ak, g.hs, g.as_, g.both)):
        if s != season:
            if season is not None:
                prev = {k: (v[0] / v[2], v[1] / v[2]) for k, v in cur.items() if v[2] > 0}
                mu_prev = float(np.mean(acc))
            cur, season, acc = {}, s, []
        if mu_prev is not None:
            def rate(k):
                pf, pa, n = cur.get(k, (0.0, 0.0, 0))
                ppf, ppa = prev.get(k, (mu_prev, mu_prev))
                return (pf + n0 * ppf) / (n + n0), (pa + n0 * ppa) / (n + n0)
            (hf_, ha_), (af_, aa_) = rate(h), rate(a)
            pred[i] = 0.5 * (hf_ + aa_) + 0.5 * (af_ + ha_)
        for k, pf, pa in ((h, hs, as_), (a, as_, hs)):
            v = cur.get(k, (0.0, 0.0, 0))
            cur[k] = (v[0] + pf, v[1] + pa, v[2] + 1)
        if b:
            acc += [hs, as_]
    return pred


def conference_gap(g, state):
    """Per game: the home side's conference prior mean minus the away side's. A conference's prior mean is the
    average, over this season's members, of each one's final rating in its latest earlier FBS season (the same
    mean the ridge prior uses); an independent stands on its own last rating. NaN in the first season and for
    games with an FCS side."""
    gap = np.full(len(g), np.nan)
    season, both = g.season.to_numpy(), g.both.to_numpy()
    last = {}
    for s in sorted(state):
        conf = state[s]["conf"]
        if last:
            cm = {}
            for t, c in conf.items():
                if t in last and c != INDEP:
                    cm.setdefault(c, []).append(last[t])
            cm = {c: float(np.mean(v)) for c, v in cm.items()}

            def level(t, c):
                return last.get(t, 0.0) if c == INDEP else cm.get(c, 0.0)
            for i in np.where((season == s) & both)[0]:
                gap[i] = level(g.home_id[i], g.home_conf[i]) - level(g.away_id[i], g.away_conf[i])
        for t in state[s]["fbs"]:
            last[t] = state[s]["r"][t]
    return gap


def early_term(g, pred, state, max_week=4, min_games=60):
    """The one measured correction to the ridge: in weeks 1 to max_week, FBS v FBS games between different
    conferences get  slope * conference gap  added to the home margin. The slope used in season s is refit on
    the walk-forward errors of every earlier season, never on s itself."""
    gap = conference_gap(g, state)
    season, both, m = g.season.to_numpy(), g.both.to_numpy(), g.m.to_numpy()
    wk, reg, same = g.week.to_numpy(), (g.stype == 2).to_numpy(), g.same_conf.to_numpy()
    dev, test = np.isin(season, DEV), np.isin(season, TEST)
    err = m - pred
    ok = both & ~same & ~np.isnan(gap) & ~np.isnan(pred)

    def slope(mask):
        x, y = gap[mask], err[mask]
        b = float((x * y).sum() / (x * x).sum())
        se = float(np.sqrt(((y - b * x) ** 2).sum() / (len(x) - 1) / (x * x).sum()))
        return {"n": int(mask.sum()), "slope": round(b, 3), "se": round(se, 3)}
    out = {"slope_of_model_error_on_conference_gap": {
        "weeks 1-2": slope(ok & reg & (wk <= 2)), "weeks 3-4": slope(ok & reg & (wk >= 3) & (wk <= 4)),
        "weeks 1-4": slope(ok & reg & (wk <= 4)), "weeks 5-8": slope(ok & reg & (wk >= 5) & (wk <= 8)),
        "weeks 9+": slope(ok & reg & (wk >= 9)), "bowls and playoff": slope(ok & ~reg)}}
    table("Model error regressed on the conference gap, games between different conferences (2020-26)",
          out["slope_of_model_error_on_conference_gap"])
    sl = ok & reg & (wk <= max_week)
    adj, used = pred.copy(), {}
    for s in sorted(set(season)):
        past = sl & (season < s)
        b = float((gap[past] * err[past]).sum() / (gap[past] ** 2).sum()) if past.sum() >= min_games else 0.0
        used[int(s)] = round(b, 3)
        cur = sl & (season == s)
        adj[cur] += b * gap[cur]
    out["slope_used_by_season"] = used
    out["slope_for_next_build_all_seasons"] = slope(sl)
    out["games_touched"] = {"dev": int((sl & dev).sum()), "test": int((sl & test).sum())}
    out["mae"] = {"all FBS v FBS": {"dev_before": mae(g, pred, dev & both), "dev_after": mae(g, adj, dev & both),
                                    "test_before": mae(g, pred, test & both), "test_after": mae(g, adj, test & both)},
                  "the games touched": {"dev_before": mae(g, pred, dev & sl), "dev_after": mae(g, adj, dev & sl),
                                        "test_before": mae(g, pred, test & sl), "test_after": mae(g, adj, test & sl)},
                  "weeks 1-4, all FBS v FBS": {"dev_before": mae(g, pred, dev & both & reg & (wk <= 4)), "dev_after": mae(g, adj, dev & both & reg & (wk <= 4)),
                                               "test_before": mae(g, pred, test & both & reg & (wk <= 4)), "test_after": mae(g, adj, test & both & reg & (wk <= 4))}}
    out["bias_on_test_games_touched"] = {"before": round(float(err[sl & test].mean()), 2), "after": round(float((m - adj)[sl & test].mean()), 2)}
    table("Early-season term: mean absolute error before and after", out["mae"])
    print("Slope used by season:", used, "| slope a build today would use:", out["slope_for_next_build_all_seasons"])
    return adj, out


def espn_benchmark(g, pred, sd):
    """ESPN's own pre-game projection (the FPI matchup predictor) beside the model and the closing line,
    on the games for which data/cfb/espn_predictor.csv has one."""
    f = DATA / "espn_predictor.csv"
    if not f.exists():
        return None
    e = pd.read_csv(f, dtype={"espn_id": str}).set_index("espn_id")
    hp = g.espn_id.map(e.home_win_pct).to_numpy(float) / 100.0
    hm = g.espn_id.map(e.home_margin).to_numpy(float)
    m, both = g.m.to_numpy(), g.both.to_numpy()
    win = (m > 0).astype(float)
    cs = -g.spread.to_numpy(float) if "spread" in g else np.full(len(g), np.nan)
    out = {}
    for lab, sel in (("all games with an ESPN projection", np.ones(len(g), bool)), ("season 2025", g.season.to_numpy() == 2025),
                     ("season 2026", g.season.to_numpy() == 2026)):
        mk = sel & both & ~np.isnan(hp) & ~np.isnan(hm) & ~np.isnan(pred) & ~np.isnan(cs)
        if mk.sum() < 50:
            continue
        pm = phi(pred[mk] / sd)
        X = np.column_stack([cs[mk], hm[mk], pred[mk]])
        bt = np.linalg.lstsq(X, m[mk], rcond=None)[0]
        out[lab] = {"n": int(mk.sum()),
                    "mae_espn": round(float(np.abs(m[mk] - hm[mk]).mean()), 3), "mae_model": round(float(np.abs(m[mk] - pred[mk]).mean()), 3),
                    "mae_close": round(float(np.abs(m[mk] - cs[mk]).mean()), 3),
                    "brier_espn": round(float(((hp[mk] - win[mk]) ** 2).mean()), 4), "brier_model": round(float(((pm - win[mk]) ** 2).mean()), 4),
                    "brier_close": round(float(((phi(cs[mk] / 15.5) - win[mk]) ** 2).mean()), 4),
                    "su_espn": round(float(((hp[mk] > 0.5) == (m[mk] > 0)).mean()), 4), "su_model": round(float(((pred[mk] > 0) == (m[mk] > 0)).mean()), 4),
                    "corr_espn_model": round(float(np.corrcoef(hm[mk], pred[mk])[0, 1]), 3),
                    "corr_espn_close": round(float(np.corrcoef(hm[mk], cs[mk])[0, 1]), 3),
                    "margin_on_close_espn_model": [round(float(x), 3) for x in bt]}
    if out:
        table("ESPN's own projection as an outside benchmark (FBS v FBS, games with a closing line)", out)
    return out


def prior_experiments(g, lam, rho):
    """What was tried on the preseason prior, with the measured effect of each."""
    out = {}
    season, both, m = g.season.to_numpy(), g.both.to_numpy(), g.m.to_numpy()
    dev, test = np.isin(season, DEV), np.isin(season, TEST)
    wk, reg = g.week.to_numpy(), (g.stype == 2).to_numpy()
    hp, ap = power_flags(g)
    buy12 = both & (g.home.to_numpy() == 1) & ~g.same_conf.to_numpy() & hp & ~ap & reg & (wk <= 2)
    early = both & reg & (wk <= 4)

    def row(p):
        e = m - p
        ok = ~np.isnan(p)
        return {"dev_mae": mae(g, p, dev & both), "test_mae": mae(g, p, test & both),
                "dev_mae_weeks_1_4": mae(g, p, dev & early), "test_mae_weeks_1_4": mae(g, p, test & early),
                "bias_power_host_v_other_weeks_1_2": round(float(e[buy12 & ok & (dev | test)].mean()), 2),
                "bias_fcs_games": round(float(e[~both & ok & (dev | test)].mean()), 2)}
    rows = {f"kappa {k}": row(run_ridge(g, lam=lam, rho=rho, kappa=k)) for k in (1.0, 1.05, 1.1, 1.15, 1.2, 1.3)}
    out["kappa"] = rows
    table("Preseason prior with conference gaps widened by kappa", rows)
    ff = DATA / "fpi_final.csv"
    if ff.exists():
        f = pd.read_csv(ff, dtype={"team_id": str})
        ext = {int(s_) + 1: dict(zip(d.team_id, d.fpi)) for s_, d in f.groupby("season")}   # season s uses the s-1 final
        rows = {"own last rating only": row(run_ridge(g, lam=lam, rho=rho))}
        for w in (0.25, 0.5, 1.0):
            rows[f"FPI final of last season, weight {w}"] = row(run_ridge(g, lam=lam, rho=rho, ext=ext, ext_w=w))
        out["fpi_prior"] = rows
        table("Preseason prior blended with ESPN's final FPI of the season before", rows)
        _, st = run_ridge(g, lam=lam, rho=rho, return_state=True)
        cc = {}
        for s_ in sorted(st):
            fs = dict(zip(f[f.season == s_].team_id, f[f.season == s_].fpi))
            ks = [t for t in st[s_]["fbs"] if t in fs]
            if len(ks) > 50 and s_ < max(st):
                cc[int(s_)] = round(float(np.corrcoef([st[s_]["r"][t] for t in ks], [fs[t] for t in ks])[0, 1]), 3)
        out["corr_final_rating_with_final_fpi"] = cc
        print("Correlation of our end-of-season rating with ESPN's final FPI:", cc)
    return out


def fpi_asof(g):
    """ESPN FPI as it stood before each game, from data/cfb/fpi_weekly.csv.

    A regular-season game of week w uses the snapshot ESPN labels week w-1 (the run made after that week's
    games); week 1 uses the preseason snapshot; bowls and playoff use the last regular-season one. A snapshot
    whose run stamp is later than the kickoff is refused (ESPN overwrote the week-1 snapshot of 2019 and 2022-25
    after the season) and the next older one is used. In 2026 the run stamp is stale, so the label alone
    decides; that mapping was checked against ESPN's own pre-game projections (see the report).
    Returns (home FPI minus away FPI, off_h + off_a - def_h - def_a, weeks the snapshot is behind, preseason dict).
    """
    f = DATA / "fpi_weekly.csv"
    if not f.exists():
        return None
    w = pd.read_csv(f, dtype={"run": str, "team_id": str})
    snaps, pre = {}, {}
    for (s, t, k), d in w.groupby(["season", "stype", "week"]):
        run = pd.Timestamp(d.run.iloc[0][:8] + " " + d.run.iloc[0][8:10] + ":" + d.run.iloc[0][10:12]).tz_localize("America/New_York").tz_convert("UTC")
        snaps[(int(s), int(t), int(k))] = (run, dict(zip(d.team_id, d.fpi)), dict(zip(d.team_id, d.off)), dict(zip(d.team_id, d["def"])))
        if int(t) == 1 and run.year == int(s):
            pre[int(s)] = dict(zip(d.team_id, d.fpi))
    gap, tot, lag = np.full(len(g), np.nan), np.full(len(g), np.nan), np.full(len(g), np.nan)
    for i, (s, st, wk, t, h, a) in enumerate(zip(g.season, g.stype, g.week, g.t, g.home_id, g.away_id)):
        s, wk = int(s), int(wk)
        if st == 2:
            want = wk - 1
            cands = [(2, k) for k in range(wk - 1, 0, -1)] + [(1, 1)]
        else:
            want = None
            cands = [(2, k) for k in range(17, 0, -1)] + [(1, 1)]
        for lab in cands:
            sn = snaps.get((s,) + lab)
            if sn is None or (s != 2026 and sn[0] >= t) or h not in sn[1] or a not in sn[1]:
                continue
            gap[i] = sn[1][h] - sn[1][a]
            if h in sn[2] and a in sn[2] and not any(pd.isna(x) for x in (sn[2][h], sn[2][a], sn[3][h], sn[3][a])):
                tot[i] = sn[2][h] + sn[2][a] - sn[3][h] - sn[3][a]
            if want is None:
                want = lab[1]
            lag[i] = want - (lab[1] if lab[0] == 2 else 0)
            break
    return gap, tot, lag, pre


def fpi_section(g, model, state, sd, tot_pred, lam, rho):
    """ESPN's Football Power Index, point in time, as (1) an outside benchmark, (2) a blend partner,
    (3) a preseason prior. Weights are fitted on the DEV seasons and judged on the TEST seasons."""
    got = fpi_asof(g)
    if got is None:
        return None
    gap, totpart, lag, pre = got
    out = {}
    season, both, m = g.season.to_numpy(), g.both.to_numpy(), g.m.to_numpy()
    dev, test = np.isin(season, DEV), np.isin(season, TEST)
    wk, reg, home = g.week.to_numpy(), (g.stype == 2).to_numpy(), g.home.to_numpy()
    h = np.array([state[int(s_)]["hfa_used"] for s_ in season])
    fpi = gap + h * home                               # FPI is already in points; home field = the model's own
    ok = both & ~np.isnan(fpi) & ~np.isnan(model)
    out["coverage_by_season"] = {int(s_): {"fbs_v_fbs": int((both & (season == s_)).sum()),
                                           "with_snapshot": int((both & (season == s_) & ~np.isnan(gap)).sum()),
                                           "snapshot_of_the_week_before": int((both & (season == s_) & (lag == 0)).sum())}
                                 for s_ in sorted(set(season)) if s_ != 2019}
    table("ESPN FPI, point in time: coverage (FBS v FBS finals)", out["coverage_by_season"])
    D, T = dev & ok, test & ok
    out["slope_actual_on_fpi_margin"] = {"dev": round(float((fpi[D] * m[D]).sum() / (fpi[D] ** 2).sum()), 3),
                                         "test": round(float((fpi[T] * m[T]).sum() / (fpi[T] ** 2).sum()), 3)}
    wts = np.linalg.lstsq(np.column_stack([model[D], fpi[D]]), m[D], rcond=None)[0]
    dl = fpi[D] - model[D]
    w1 = float((dl * (m[D] - model[D])).sum() / (dl ** 2).sum())
    w1_se = float(np.sqrt(((m[D] - model[D] - w1 * dl) ** 2).sum() / (D.sum() - 1) / (dl ** 2).sum()))
    dlt = fpi[T] - model[T]
    w1t = float((dlt * (m[T] - model[T])).sum() / (dlt ** 2).sum())
    out["blend_weights"] = {"free_fit_dev": {"model": round(float(wts[0]), 3), "fpi": round(float(wts[1]), 3)},
                            "fpi_share_if_weights_sum_to_1_dev": round(w1, 3), "se": round(w1_se, 3),
                            "fpi_share_if_weights_sum_to_1_test": round(w1t, 3),
                            "corr_model_fpi": round(float(np.corrcoef(model[ok], fpi[ok])[0, 1]), 4),
                            "mean_abs_gap_model_fpi": round(float(np.abs(model[ok] - fpi[ok]).mean()), 2)}
    print("\nBlend of the model with FPI:", out["blend_weights"])
    w_use = round(min(max(w1, 0.0), 1.0), 2)
    blend = np.where(np.isnan(fpi), model, (1 - w_use) * model + w_use * fpi)
    half = np.where(np.isnan(fpi), model, 0.5 * model + 0.5 * fpi)
    out["fpi_share_used"] = w_use
    has_line = g.spread.notna().to_numpy() if "spread" in g else np.zeros(len(g), bool)
    cs = -g.spread.to_numpy(float) if "spread" in g else np.full(len(g), np.nan)
    sds = {"model": sd, "fpi": best_sd(g, fpi, D), "blend": best_sd(g, blend, D), "half": best_sd(g, half, D)}
    out["win_prob_sd_fitted_on_dev"] = sds
    for label, mask in (("DEV 2020-22", D), ("TEST 2023-26", T)):
        mk = mask & has_line
        rows = {"model alone": score(g, model, mk, sds["model"]), "ESPN FPI alone": score(g, fpi, mk, sds["fpi"]),
                f"blend, FPI share {w_use} (fitted on DEV)": score(g, blend, mk, sds["blend"]),
                "blend, half and half": score(g, half, mk, sds["half"]),
                "closing spread": score(g, cs, mk, 15.5)}
        out[label] = rows
        table(f"Model, ESPN FPI and their blend, {label}, FBS v FBS games with a snapshot and a line", rows)
    part = {}
    for lab, sel in (("week 1 (preseason FPI)", reg & (wk == 1)), ("weeks 2-4", reg & (wk >= 2) & (wk <= 4)),
                     ("weeks 5-8", reg & (wk >= 5) & (wk <= 8)), ("weeks 9+", reg & (wk >= 9)), ("bowls and playoff", ~reg)):
        mk = ok & (dev | test) & sel & has_line
        if mk.sum() < 30:
            continue
        d_ = fpi[mk] - model[mk]
        ww = float((d_ * (m[mk] - model[mk])).sum() / (d_ ** 2).sum())
        se = float(np.sqrt(((m[mk] - model[mk] - ww * d_) ** 2).sum() / (mk.sum() - 1) / (d_ ** 2).sum()))
        part[lab] = {"n": int(mk.sum()), "mae_model": mae(g, model, mk), "mae_fpi": mae(g, fpi, mk), "mae_blend": mae(g, blend, mk),
                     "mae_close": round(float(np.abs(m[mk] - cs[mk]).mean()), 3), "best_fpi_share": round(ww, 3), "se": round(se, 3)}
    out["by_part_of_season_2020_26"] = part
    table("By part of the season (2020-26): mean absolute error and the FPI share that would have been best", part)

    # the blend beside the market
    mkt = {}
    for label, sel in (("DEV 2020-22", dev), ("TEST 2023-26", test), ("ALL 2020-26", dev | test)):
        mk = ok & sel & has_line
        d_ = blend[mk] - cs[mk]
        ww = float((d_ * (m[mk] - cs[mk])).sum() / (d_ ** 2).sum())
        se = float(np.sqrt(((m[mk] - cs[mk] - ww * d_) ** 2).sum() / (mk.sum() - 1) / (d_ ** 2).sum()))
        r = {"n": int(mk.sum()), "w_blend_beside_close": round(ww, 3), "se": round(se, 3),
             "mae_close": round(float(np.abs(m[mk] - cs[mk]).mean()), 3), "mae_blend": round(float(np.abs(m[mk] - blend[mk]).mean()), 3),
             "mean_abs_gap": round(float(np.abs(d_).mean()), 2)}
        for th in (2, 3, 5):
            b = np.abs(d_) >= th
            r_ = np.sign(m[mk][b] - cs[mk][b]) * np.sign(d_[b])
            w_, l_ = int((r_ > 0).sum()), int((r_ < 0).sum())
            r[f"ats_gap>={th}"] = f"{w_}-{l_} ({w_ / max(w_ + l_, 1):.3f})"
        mkt[label] = r
    out["blend_vs_close"] = mkt
    table("The blend beside the closing spread", mkt)
    if "open_spread" in g:
        ho = g.open_spread.notna().to_numpy() & ok & has_line
        osd = -g.open_spread.to_numpy(float)
        move, gp = cs[ho] - osd[ho], blend[ho] - osd[ho]
        rows = {}
        for th in (1, 2, 3, 5):
            b = np.abs(gp) >= th
            side = np.sign(gp[b])
            r_ = np.sign(m[ho][b] - osd[ho][b]) * side
            w_, l_ = int((r_ > 0).sum()), int((r_ < 0).sum())
            rows[f"gap >= {th}"] = {"bets": w_ + l_, "win_rate": round(w_ / max(w_ + l_, 1), 4),
                                    "mean_line_move_toward_blend_pts": round(float((side * move[b]).mean()), 3),
                                    "share_beating_close": round(float((side * move[b] > 0).mean()), 3),
                                    "share_losing_to_close": round(float((side * move[b] < 0).mean()), 3)}
        w_o = float((gp * (m[ho] - osd[ho])).sum() / (gp ** 2).sum())
        out["blend_vs_open"] = {"n": int(ho.sum()), "seasons": sorted(int(x) for x in set(season[ho])), "ats": rows,
                                "w_blend_beside_open": round(w_o, 3),
                                "se": round(float(np.sqrt(((m[ho] - osd[ho] - w_o * gp) ** 2).sum() / (ho.sum() - 1) / (gp ** 2).sum())), 3),
                                "mae_open": round(float(np.abs(m[ho] - osd[ho]).mean()), 3),
                                "mae_close": round(float(np.abs(m[ho] - cs[ho]).mean()), 3),
                                "mae_blend": round(float(np.abs(m[ho] - blend[ho]).mean()), 3)}
        print("Blend weight beside the OPENING spread:", {k: v for k, v in out["blend_vs_open"].items() if k != "ats"})
        table(f"The blend against the opening spread ({int(ho.sum())} games, seasons {out['blend_vs_open']['seasons']})", rows)

    # preseason FPI as the ridge prior
    early = both & reg & (wk <= 4)

    def row(p):
        return {"dev_mae": mae(g, p, dev & both), "test_mae": mae(g, p, test & both),
                "dev_mae_weeks_1_4": mae(g, p, dev & early), "test_mae_weeks_1_4": mae(g, p, test & early),
                "test_2023_25_mae_weeks_1_4": mae(g, p, early & np.isin(season, (2023, 2024, 2025)))}
    rows = {"own prior (last rating toward conference mean)": row(run_ridge(g, lam=lam, rho=rho))}
    for w_ in (0.25, 0.5, 0.75, 1.0):
        rows[f"preseason FPI, weight {w_}"] = row(run_ridge(g, lam=lam, rho=rho, ext=pre, ext_w=w_))
    rows["the MODEL (own prior + early-season term)"] = row(model)
    rows["the blend with weekly FPI"] = row(blend)
    out["preseason_fpi_as_prior"] = rows
    out["preseason_snapshots"] = sorted(pre)
    table(f"Preseason FPI as the ridge prior (ESPN archives a preseason snapshot for {sorted(pre)})", rows)

    # totals: FPI offence and defence parts beside the model's total
    if tot_pred is not None:
        tt = g.tot.to_numpy()
        mk0 = both & ~np.isnan(totpart) & ~np.isnan(tot_pred)
        Xd = np.column_stack([np.ones((mk0 & dev).sum()), tot_pred[mk0 & dev], totpart[mk0 & dev]])
        bt = np.linalg.lstsq(Xd, tt[mk0 & dev], rcond=None)[0]
        tb = bt[0] + bt[1] * tot_pred + bt[2] * totpart
        r = {"fit_on_dev": {"intercept": round(float(bt[0]), 2), "w_model_total": round(float(bt[1]), 3), "w_fpi_off_minus_def": round(float(bt[2]), 3)}}
        for label, sel in (("DEV", dev), ("TEST", test)):
            mk = mk0 & sel
            r[label] = {"n": int(mk.sum()), "mae_model_total": mae(g, tot_pred, mk, "tot"), "mae_with_fpi_parts": mae(g, tb, mk, "tot")}
            if "total" in g:
                lm = mk & g.total.notna().to_numpy()
                r[label]["mae_closing_total"] = round(float(np.abs(tt[lm] - g.total.to_numpy()[lm]).mean()), 3)
        out["totals_with_fpi_parts"] = r
        print("\nTotals with FPI offence and defence parts added:", json.dumps(r))
    out["_blend"] = blend
    return out


# ------------------------------------------------------------------ metrics

def score(g, pred, mask, sd):
    mask = mask & ~np.isnan(pred)
    if not mask.any():
        return {"n": 0}
    p, m = pred[mask], g.m.to_numpy()[mask]
    err = m - p
    pw = np.clip(phi(p / sd), 1e-9, 1 - 1e-9)
    win = (m > 0).astype(float)
    return {"n": int(mask.sum()),
            "su_acc": round(float(((p > 0) == (m > 0)).mean()), 4),
            "brier": round(float(((pw - win) ** 2).mean()), 4),
            "logloss": round(float(-(win * np.log(pw) + (1 - win) * np.log(1 - pw)).mean()), 4),
            "mae": round(float(np.abs(err).mean()), 3),
            "rmse": round(float(np.sqrt((err ** 2).mean())), 3),
            "bias": round(float(err.mean()), 3)}


def best_sd(g, pred, mask):
    """The standard deviation whose win probabilities fit best (minimum log loss) on the mask."""
    mask = mask & ~np.isnan(pred)
    p, win = pred[mask], (g.m.to_numpy()[mask] > 0).astype(float)
    best = None
    for sd in np.arange(11.0, 24.01, 0.25):
        pw = np.clip(phi(p / sd), 1e-9, 1 - 1e-9)
        ll = -(win * np.log(pw) + (1 - win) * np.log(1 - pw)).mean()
        if best is None or ll < best[1]:
            best = (float(sd), float(ll))
    return best[0]


def mae(g, pred, mask, col="m"):
    mask = mask & ~np.isnan(pred)
    return round(float(np.abs(g[col].to_numpy()[mask] - pred[mask]).mean()), 3)


def table(title, rows):
    print(f"\n{title}")
    cols = list(next(iter(rows.values())).keys())
    print(f"{'':44s}" + "".join(f"{c:>11s}" for c in cols))
    for k, v in rows.items():
        print(f"{str(k):44s}" + "".join(f"{str(v[c]):>11s}" for c in cols))


def tier_table(g, pred):
    """Bias of a prediction in non-conference home games, by tier of host and visitor (2020-26)."""
    season, both, m = g.season.to_numpy(), g.both.to_numpy(), g.m.to_numpy()
    wk, reg = g.week.to_numpy(), (g.stype == 2).to_numpy()
    home, same = g.home.to_numpy() == 1, g.same_conf.to_numpy()
    hp, ap = power_flags(g)
    ev = np.isin(season, DEV + TEST) & ~np.isnan(pred) & both & home & ~same
    err = m - pred

    def blk(mask):
        mask = mask & ev
        e = err[mask]
        return {"n": int(mask.sum()), "mae": round(float(np.abs(e).mean()), 2), "bias_home": round(float(e.mean()), 2),
                "se_bias": round(float(e.std() / math.sqrt(max(mask.sum(), 1))), 2)}
    return {"power host v other FBS, weeks 1-2": blk(hp & ~ap & reg & (wk <= 2)),
            "power host v other FBS, weeks 3-4": blk(hp & ~ap & reg & (wk >= 3) & (wk <= 4)),
            "power host v other FBS, weeks 5+": blk(hp & ~ap & reg & (wk >= 5)),
            "other FBS host v power, all weeks": blk(~hp & ap),
            "power v power": blk(hp & ap), "other v other": blk(~hp & ~ap)}


# ------------------------------------------------------------------ main

def main():
    g = load()
    res = {}
    season = g.season.to_numpy()
    dev, test = np.isin(season, DEV), np.isin(season, TEST)
    both = g.both.to_numpy()
    D, T = dev & both, test & both
    res["data"] = {"finals": int(len(g)), "fbs_vs_fbs": int(both.sum()), "fbs_vs_fcs": int((~both).sum()),
                   "by_season": {int(s): int(n) for s, n in g.groupby("season").size().items()},
                   "fbs_vs_fbs_by_season": {int(s): int(n) for s, n in g[g.both].groupby("season").size().items()},
                   "first_game": str(g.t.min()), "last_game": str(g.t.max()),
                   "dev_games": int(D.sum()), "test_games": int(T.sum())}
    print(json.dumps(res["data"]))

    # ---------------- Elo grid on DEV
    grid = []
    for cmn in (False, True):
        for K in (20, 25, 30, 40, 50, 60):
            for Hh in (25, 40, 55):
                for rg in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
                    d = run_elo(g, K=K, H=Hh, regress=rg, conf_mean=cmn)
                    sl = float((d[D] * g.m[D]).sum() / (d[D] ** 2).sum())
                    grid.append((float(np.abs(g.m[D] - sl * d[D]).mean()), K, Hh, rg, cmn, sl))
    grid.sort()
    res["elo_grid_top"] = [{"dev_mae": round(a, 3), "K": b, "H": c, "regress": d_, "conf_mean": e, "pts_per_elo": round(f, 4)}
                           for a, b, c, d_, e, f in grid[:5]]
    res["elo_grid_worst"] = {"dev_mae": round(grid[-1][0], 3), "K": grid[-1][1], "H": grid[-1][2], "regress": grid[-1][3], "conf_mean": grid[-1][4]}
    print("\nElo grid, best on DEV:", json.dumps(res["elo_grid_top"]), "worst:", res["elo_grid_worst"])
    _, K, Hh, rg, cmn, sl = grid[0]
    elo_pred = sl * run_elo(g, K=K, H=Hh, regress=rg, conf_mean=cmn)
    elo_pred[season == 2019] = np.nan
    res["elo_choice"] = {"K": K, "H_elo": Hh, "regress": rg, "conf_mean": cmn, "pts_per_elo": round(sl, 4), "home_pts": round(sl * Hh, 2)}
    ev_ = {}
    for name, kw in (("no margin multiplier", dict(mov=False, conf_mean=cmn)), ("regress toward FBS mean", dict(conf_mean=False))):
        best = None
        for K2 in (25, 40, 60, 80, 100):
            for rg2 in (0.1, 0.2, 0.3, 0.4):
                d2 = run_elo(g, K=K2, H=Hh, regress=rg2, **kw)
                s2 = float((d2[D] * g.m[D]).sum() / (d2[D] ** 2).sum())
                mm = float(np.abs(g.m[D] - s2 * d2[D]).mean())
                if best is None or mm < best[0]:
                    best = (mm, K2, rg2, s2 * d2)
        ev_[name] = {"K": best[1], "regress": best[2], "dev_mae": round(best[0], 3), "test_mae": mae(g, best[3], T)}
    res["elo_variants"] = ev_
    print("Elo variants:", ev_)

    # ---------------- Ridge: ablation (what each design choice is worth), then a grid for the final design
    abl = {}
    for name, kw in (
        ("A naive: prior toward 0, pooled FCS", dict(lam=3.0, rho=0.8, conf_prior=False, fcs="pooled", hfa="all")),
        ("B = A + prior toward conference mean", dict(lam=3.0, rho=0.7, conf_prior=True, fcs="pooled", hfa="all")),
        ("C = B + each FCS side its own rating", dict(lam=3.0, rho=0.7, conf_prior=True, fcs="individual", hfa="all")),
        ("D = C + home field from conference games", dict(lam=3.0, rho=0.7, conf_prior=True, fcs="individual", hfa="conf")),
        ("D with margin capped at 28", dict(lam=3.0, rho=0.7, cap=28.0)),
        ("D with margin capped at 35", dict(lam=3.0, rho=0.7, cap=35.0)),
        ("D with margin capped at 42", dict(lam=3.0, rho=0.7, cap=42.0)),
        ("D with recency weights (10 weeks)", dict(lam=3.0, rho=0.7, decay=10.0)),
        ("D with home field fixed at 2.0", dict(lam=3.0, rho=0.7, hfa=2.0)),
        ("D with home field fixed at 3.0", dict(lam=3.0, rho=0.7, hfa=3.0)),
        ("D with no prior at all (rho 0, toward 0)", dict(lam=3.0, rho=0.0, conf_prior=False)),
        ("D with prior = conference mean only", dict(lam=3.0, rho=0.0)),
        ("D with prior = last rating unshrunk", dict(lam=3.0, rho=1.0)),
    ):
        p = run_ridge(g, **kw)
        abl[name] = {"dev_mae": mae(g, p, D), "test_mae": mae(g, p, T), "fcs_games_mae": mae(g, p, (dev | test) & ~both),
                     "test_bias": round(float((g.m.to_numpy() - p)[T].mean()), 2)}
    res["ridge_ablation"] = abl
    table("Ridge ablation", abl)

    rgrid = []
    for lam in (1.5, 2.0, 3.0, 4.0, 5.0, 7.0):
        for rho in (0.5, 0.6, 0.7, 0.8, 0.9):
            p = run_ridge(g, lam=lam, rho=rho)
            rgrid.append((mae(g, p, D), lam, rho, mae(g, p, T)))
    rgrid.sort()
    res["ridge_grid"] = [{"dev_mae": a, "lam": b, "rho": c, "test_mae": d_} for a, b, c, d_ in rgrid]
    print("\nRidge grid (DEV mae, lam, rho, TEST mae), best five and worst:", rgrid[:5], rgrid[-1])
    _, lam, rho, _ = rgrid[0]
    fg = {str(lf): [mae(g, (p := run_ridge(g, lam=lam, rho=rho, lam_fcs=lf)), D), mae(g, p, (dev | test) & ~both)] for lf in (0.5, 1.0, 2.0, 3.0)}
    res["ridge_lam_fcs_dev_mae_and_fcs_mae"] = fg
    print("FCS shrinkage (lam_fcs: [DEV mae FBS v FBS, mae on FCS games 2020-26]):", fg)
    ridge_pred, state = run_ridge(g, lam=lam, rho=rho, return_state=True)
    res["ridge_choice"] = {"lam": lam, "rho": rho, "cap": None, "conf_prior": True, "fcs": "individual", "lam_fcs": 1.0, "hfa": "conf"}
    print("Ridge choice:", res["ridge_choice"])
    res["tiers_before_early_term"] = tier_table(g, ridge_pred)
    table("Ridge alone, non-conference home games by tier (bias_home > 0: the host beat the model)", res["tiers_before_early_term"])
    final_pred, res["early_term"] = early_term(g, ridge_pred, state)
    res["tiers_after_early_term"] = tier_table(g, final_pred)
    table("With the early-season term, the same table", res["tiers_after_early_term"])

    # ---------------- hybrid
    mk = D & ~np.isnan(ridge_pred) & ~np.isnan(elo_pred)
    wts = np.linalg.lstsq(np.column_stack([elo_pred[mk], ridge_pred[mk]]), g.m[mk].to_numpy(), rcond=None)[0]
    hyb_fit = wts[0] * elo_pred + wts[1] * ridge_pred
    hyb_half = 0.5 * elo_pred + 0.5 * ridge_pred
    res["hybrid_weights_dev"] = {"elo": round(float(wts[0]), 3), "ridge": round(float(wts[1]), 3)}
    print("Hybrid weights fitted on DEV:", res["hybrid_weights_dev"])

    # ---------------- headline
    models = {"elo": elo_pred, "ridge": ridge_pred, "ridge + early-season term (MODEL)": final_pred,
              "hybrid 50/50": hyb_half, "hybrid fitted on DEV": hyb_fit}
    MODEL = "ridge + early-season term (MODEL)"
    sds = {k: best_sd(g, v, D) for k, v in models.items()}
    res["win_prob_sd_fitted_on_dev"] = sds
    res["win_prob_sd_model_all_2020_26"] = best_sd(g, final_pred, (dev | test) & both)
    has_line = g.spread.notna().to_numpy() if "spread" in g else None
    for label, mask in (("DEV 2020-22, FBS v FBS", D), ("TEST 2023-26, FBS v FBS", T)):
        rows = {k: score(g, v, mask, sds[k]) for k, v in models.items()}
        rows["home side by 2.5 every game"] = score(g, np.where(g.home.to_numpy() == 1, 2.5, 0.0), mask, 21.0)
        if has_line is not None:
            lm = mask & has_line
            rows["closing spread (games with a line)"] = score(g, -g.spread.to_numpy(float), lm, 15.5)
            rows["MODEL (same games)"] = score(g, final_pred, lm, sds[MODEL])
        table(label, rows)
        res[label] = rows
    by_season = {}
    for s in sorted(set(season)):
        if s == 2019:
            continue
        mk = both & (season == s)
        by_season[int(s)] = {k: score(g, v, mk, sds[n_]) for k, v, n_ in (("elo", elo_pred, "elo"), ("ridge", ridge_pred, "ridge"), ("model", final_pred, MODEL))}
        if has_line is not None:
            by_season[int(s)]["closing spread"] = score(g, -g.spread.to_numpy(float), mk & has_line, 15.5)
    res["by_season"] = by_season
    print("\nBy season, FBS v FBS (mae, straight-up accuracy, brier, n):")
    for s, v in by_season.items():
        print("  ", s, {k: (x.get("mae"), x.get("su_acc"), x.get("brier"), x["n"]) for k, x in v.items()})

    res["sections"] = sections(g, final_pred, state, sds[MODEL])
    res["prior_experiments"] = prior_experiments(g, lam, rho)
    res["totals"] = totals(g)
    tot_pred = res["totals"].pop("_pred")
    if has_line is not None:
        res["market"] = market(g, final_pred, tot_pred, sds[MODEL])
    res["espn_benchmark"] = espn_benchmark(g, final_pred, sds[MODEL])
    res["fpi"] = fpi_section(g, final_pred, state, sds[MODEL], tot_pred, lam, rho)
    if res["fpi"]:
        res["fpi"].pop("_blend")
    t0 = time.perf_counter()
    run_ridge(g, lam=lam, rho=rho)
    t1 = time.perf_counter()
    run_offdef(g, lam=res["totals"]["choice"]["lam"], rho=res["totals"]["choice"]["rho"])
    t2 = time.perf_counter()
    res["timing_seconds"] = {"whole_walk_forward_margin_8_seasons": round(t1 - t0, 3), "whole_walk_forward_totals_8_seasons": round(t2 - t1, 3)}
    print("Timing (seconds):", res["timing_seconds"])
    OUT.write_text(json.dumps(res, indent=1, default=float))
    print(f"\nwrote {OUT}")


def sections(g, pred, state, sd):
    out = {}
    season = g.season.to_numpy()
    ev = np.isin(season, DEV + TEST) & ~np.isnan(pred)
    both, m = g.both.to_numpy(), g.m.to_numpy()
    err = m - pred
    wk, reg = g.week.to_numpy(), (g.stype == 2).to_numpy()
    home, same = g.home.to_numpy() == 1, g.same_conf.to_numpy()

    def blk(mask):
        mask = mask & ev
        e, p = err[mask], pred[mask]
        pw = phi(np.abs(p) / sd)
        return {"n": int(mask.sum()), "mae": round(float(np.abs(e).mean()), 2), "sd": round(float(e.std()), 2),
                "bias_home": round(float(e.mean()), 2), "se_bias": round(float(e.std() / math.sqrt(max(mask.sum(), 1))), 2),
                "su_acc": round(float(((p > 0) == (m[mask] > 0)).mean()), 3),
                "su_expected": round(float(pw.mean()), 3)}

    hp, ap = power_flags(g)
    out["by_type"] = {
        "FBS v FBS, all": blk(both),
        "true home site, same conference": blk(both & home & same),
        "true home site, non-conference": blk(both & home & ~same),
        "  power-conference host v other FBS": blk(both & home & ~same & hp & ~ap),
        "  other FBS host v power conference": blk(both & home & ~same & ~hp & ap),
        "neutral site, regular season": blk(both & ~home & reg),
        "bowls and playoff": blk(both & ~reg),
        "conference championship games": blk(both & reg & g.note.fillna("").str.contains("Championship").to_numpy()),
        "FBS v FCS": blk(~both),
        "weeks 1-2": blk(both & reg & (wk <= 2)),
        "weeks 3-4": blk(both & reg & (wk >= 3) & (wk <= 4)),
        "weeks 5-8": blk(both & reg & (wk >= 5) & (wk <= 8)),
        "weeks 9+": blk(both & reg & (wk >= 9)),
        "season 2020 (pandemic)": blk(both & (season == 2020)),
    }
    table("Ridge error by game type (walk-forward 2020-2026)", out["by_type"])
    cal = {}
    for lab, mk in (("weeks 1-2", reg & (wk <= 2)), ("weeks 3-4", reg & (wk >= 3) & (wk <= 4)), ("weeks 5-8", reg & (wk >= 5) & (wk <= 8)),
                    ("weeks 9+", reg & (wk >= 9)), ("bowls and playoff", ~reg)):
        mk = mk & both & ev
        bt = np.linalg.lstsq(np.column_stack([np.ones(mk.sum()), pred[mk]]), m[mk], rcond=None)[0]
        cal[lab] = {"n": int(mk.sum()), "intercept": round(float(bt[0]), 2), "slope_actual_on_predicted": round(float(bt[1]), 3)}
    out["slope_by_part_of_season"] = cal
    table("Actual margin regressed on predicted margin", cal)

    # how much the two sides have played this season before kickoff
    cnt, gp = {}, np.zeros(len(g))
    for i, (s, h, a) in enumerate(zip(g.season, g.home_id, g.away_id)):
        gp[i] = min(cnt.get((s, h), 0), cnt.get((s, a), 0))
        cnt[(s, h)] = cnt.get((s, h), 0) + 1
        cnt[(s, a)] = cnt.get((s, a), 0) + 1
    out["sd_by_games_played"] = {}
    for lo, hi, lab in ((0, 0, "0"), (1, 1, "1"), (2, 2, "2"), (3, 3, "3"), (4, 5, "4-5"), (6, 8, "6-8"), (9, 99, "9+")):
        mk = both & ev & (gp >= lo) & (gp <= hi)
        e = err[mk]
        out["sd_by_games_played"][lab] = {"n": int(mk.sum()), "sd": round(float(np.sqrt((e ** 2).mean())), 2),
                                          "mae": round(float(np.abs(e).mean()), 2),
                                          "best_winprob_sd": best_sd(g, pred, mk)}
    table("Error by games already played this season (the lesser of the two sides)", out["sd_by_games_played"])

    ap_ = np.abs(pred)
    out["by_pred_size"] = {}
    for lo, hi in ((0, 3), (3, 7), (7, 14), (14, 21), (21, 28), (28, 99)):
        mk = both & ev & (ap_ >= lo) & (ap_ < hi)
        fav = np.sign(pred[mk]) * m[mk]
        out["by_pred_size"][f"{lo}-{hi}"] = {"n": int(mk.sum()), "mean_pred": round(float(ap_[mk].mean()), 2),
                                             "mean_fav_margin": round(float(fav.mean()), 2),
                                             "sd": round(float(err[mk].std()), 2), "fav_won": round(float((fav > 0).mean()), 3)}
    table("By size of the predicted margin (FBS v FBS)", out["by_pred_size"])

    mk = both & ev & np.isin(season, TEST)
    pw = phi(pred[mk] / sd)
    win = (m[mk] > 0).astype(float)
    pf, wf = np.where(pw >= 0.5, pw, 1 - pw), np.where(pw >= 0.5, win, 1 - win)
    cal = {}
    for lo, hi in ((0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)):
        b = (pf >= lo) & (pf < hi)
        cal[f"{lo:.1f}-{min(hi, 1):.1f}"] = {"n": int(b.sum()), "predicted": round(float(pf[b].mean()), 3), "won": round(float(wf[b].mean()), 3)}
    out["calibration_favourite_test"] = cal
    table(f"Calibration of the favourite's win probability, TEST seasons (sd {sd})", cal)

    th = both & home
    out["home_field"] = {
        "raw_home_margin_true_home": round(float(m[th].mean()), 2),
        "raw_home_win_rate_true_home": round(float((m[th] > 0).mean()), 3),
        "raw_designated_home_margin_neutral": round(float(m[both & ~home].mean()), 2),
        "n_neutral_fbs": int((both & ~home).sum()),
        "fitted_conference_games_by_season": {s: round(v["hfa"], 2) for s, v in state.items()},
        "used_in_walk_forward_by_season": {s: round(v["hfa_used"], 2) for s, v in state.items()},
    }
    hv = [v["hfa"] for s, v in state.items()]
    out["home_field"]["fitted_mean_all_seasons"] = round(float(np.mean(hv)), 2)
    out["home_field"]["fitted_mean_excluding_2020"] = round(float(np.mean([v["hfa"] for s, v in state.items() if s != 2020])), 2)
    n_c = {s: int((g.same_conf & (g.home == 1) & (g.season == s)).sum()) for s in state}
    out["home_field"]["conference_home_games_by_season"] = n_c
    out["home_field"]["se_per_season_about"] = round(float(err[both & ev].std() / math.sqrt(np.mean(list(n_c.values())))), 2)
    print("\nHome field:", json.dumps(out["home_field"]))

    am = np.abs(m[both]).astype(int)
    vc = pd.Series(am).value_counts(normalize=True)
    out["margin_share_pct"] = {int(k): round(float(vc.get(k, 0)) * 100, 2) for k in range(1, 43)}
    out["margin_top_pct"] = {int(k): round(float(v) * 100, 2) for k, v in vc.sort_values(ascending=False).head(12).items()}
    out["margin_abs_cum_pct"] = {str(k): round(float((am <= k).mean()) * 100, 1) for k in (3, 7, 10, 14, 17, 21, 28, 35)}
    out["margin_raw_sd"] = round(float(m[both].std()), 2)
    out["margin_abs_median"] = float(np.median(am))
    print("Key numbers, share of FBS v FBS finals (%):", out["margin_top_pct"])
    print("Cumulative share with |margin| <= k (%):", out["margin_abs_cum_pct"], "raw sd", out["margin_raw_sd"])

    # key-number weights: observed count of each final margin against what a smooth normal expects
    ks = np.arange(-90, 91)

    def pmf(mu, w=None):
        P = phi((ks[None, :] + 0.5 - mu[:, None]) / sd) - phi((ks[None, :] - 0.5 - mu[:, None]) / sd)
        P[:, ks == 0] = 0.0                                # no ties in college football
        if w is not None:
            P = P * w[None, np.abs(ks)]
        return P / P.sum(axis=1, keepdims=True)

    def weights(mask):
        P = pmf(pred[mask])
        exp_abs = np.array([P[:, np.abs(ks) == k].sum() for k in range(0, 91)])
        obs_abs = np.bincount(np.abs(m[mask]).astype(int), minlength=91)[:91].astype(float)
        w = (obs_abs + 3.0) / (exp_abs + 3.0)             # shrunk toward 1 so a margin never seen keeps some mass
        w[0] = 0.0
        return w
    dmask = both & ev & np.isin(season, DEV)
    tmask = both & ev & np.isin(season, TEST)
    w_dev = weights(dmask)
    idx = (m[tmask].astype(int) + 90)
    ll_plain = float(-np.log(pmf(pred[tmask])[np.arange(tmask.sum()), idx]).mean())
    ll_key = float(-np.log(pmf(pred[tmask], w_dev)[np.arange(tmask.sum()), idx]).mean())
    w_all = weights(both & ev)
    Pt_plain, Pt_key = pmf(pred[tmask]), pmf(pred[tmask], w_dev)
    chk = {}
    for k in (3, 7, 10, 14):
        chk[str(k)] = {"observed_pct": round(float((np.abs(m[tmask]) == k).mean() * 100), 2),
                       "smooth_normal_pct": round(float(Pt_plain[:, np.abs(ks) == k].sum(axis=1).mean() * 100), 2),
                       "key_weighted_pct": round(float(Pt_key[:, np.abs(ks) == k].sum(axis=1).mean() * 100), 2)}
    out["key_number_model"] = {"weights_all_2020_26": {int(k): round(float(w_all[k]), 2) for k in range(1, 36)},
                               "test_logloss_exact_margin_smooth": round(ll_plain, 4),
                               "test_logloss_exact_margin_key_weighted": round(ll_key, 4),
                               "test_share_landing_on": chk}
    table("Share of TEST games landing exactly on a key number", chk)
    print("Exact-margin log loss on TEST: smooth normal", round(ll_plain, 4), "key-weighted (weights from DEV)", round(ll_key, 4))
    print("Key weights (all 2020-26):", {k: v for k, v in out["key_number_model"]["weights_all_2020_26"].items() if k <= 28})

    # season-to-season persistence of end-of-season ratings
    xs, ys, xc = [], [], []
    seasons = sorted(state)
    for a, b in zip(seasons[:-1], seasons[1:]):
        cm = {}
        for t in state[b]["fbs"]:
            c = state[b]["conf"].get(t)
            if t in state[a]["fbs"] and c != INDEP:
                cm.setdefault(c, []).append(state[a]["r"][t])
        cm = {c: float(np.mean(v)) for c, v in cm.items()}
        for t in state[b]["fbs"]:
            if t in state[a]["fbs"]:
                xs.append(state[a]["r"][t])
                ys.append(state[b]["r"][t])
                xc.append(cm.get(state[b]["conf"].get(t), 0.0))
    xs, ys, xc = np.array(xs), np.array(ys), np.array(xc)
    X = np.column_stack([xs - xc, xc])
    bt = np.linalg.lstsq(X, ys, rcond=None)[0]
    out["season_to_season"] = {"pairs": int(len(xs)), "corr": round(float(np.corrcoef(xs, ys)[0, 1]), 3),
                               "slope_on_own_deviation_from_conference": round(float(bt[0]), 3),
                               "slope_on_conference_mean": round(float(bt[1]), 3),
                               "sd_of_final_ratings": round(float(ys.std()), 2),
                               "sd_of_unexplained_change": round(float((ys - X @ bt).std()), 2)}
    print("Season to season:", out["season_to_season"])

    new = {}
    for a, b in zip(seasons[:-1], seasons[1:]):
        ever = set().union(*[state[x]["fbs"] for x in seasons if x <= a])
        for t in state[b]["fbs"] - ever:
            c = state[b]["conf"].get(t)
            peers = [state[b]["r"][x] for x in state[b]["fbs"] if state[b]["conf"].get(x) == c and x != t]
            new[f"{t}@{b}"] = {"final": round(state[b]["r"][t], 1), "conference_peers_mean": round(float(np.mean(peers)), 1)}
    out["first_year_fbs"] = new
    if new:
        out["first_year_fbs_mean_minus_conference"] = round(float(np.mean([v["final"] - v["conference_peers_mean"] for v in new.values()])), 2)
    out["fcs_mean_rating_by_season"] = {s: round(v["fcs_mean"], 2) for s, v in state.items()}
    fr = [r for s, v in state.items() for t, r in v["r"].items() if t not in v["fbs"]]
    out["fcs_rating_sd"] = round(float(np.std(fr)), 2)
    out["fbs_rating_sd_by_season"] = {s: round(float(np.std([v["r"][t] for t in v["fbs"]])), 2) for s, v in state.items()}
    hm_f, am_f = g.home_fbs.to_numpy() == 1, g.away_fbs.to_numpy() == 1
    fm = np.where(hm_f, m, -m)[~both]
    out["fcs_games"] = {"n": int((~both).sum()), "fbs_win_rate": round(float((fm > 0).mean()), 3), "mean_fbs_margin": round(float(fm.mean()), 2),
                        "fbs_hosts_share": round(float(hm_f[~both].mean()), 3)}
    print("First-year FBS teams:", new, out.get("first_year_fbs_mean_minus_conference"))
    print("FCS:", out["fcs_mean_rating_by_season"], "sd", out["fcs_rating_sd"], out["fcs_games"])

    e_abs = np.abs(err[both & ev])
    out["resid_sd_fbs"] = round(float(err[both & ev].std()), 2)
    out["abs_err_percentiles"] = {str(q): round(float(np.percentile(e_abs, q)), 1) for q in (50, 68, 80, 90, 95)}
    ee = err[both & ev] / err[both & ev].std()
    out["resid_kurtosis_excess"] = round(float((ee ** 4).mean() - 3), 3)
    out["resid_within_1sd_share"] = round(float((np.abs(ee) <= 1).mean()), 3)
    print("Residual sd:", out["resid_sd_fbs"], "abs error percentiles:", out["abs_err_percentiles"],
          "excess kurtosis", out["resid_kurtosis_excess"], "within 1 sd", out["resid_within_1sd_share"])
    return out


def totals(g):
    out = {}
    season, both = g.season.to_numpy(), g.both.to_numpy()
    dev, test = np.isin(season, DEV), np.isin(season, TEST)
    tt = g.tot.to_numpy()
    grid = []
    for lam in (4.0, 6.0, 9.0, 13.0, 18.0, 25.0):
        for rho in (0.4, 0.6, 0.8):
            p = run_offdef(g, lam=lam, rho=rho)
            grid.append((mae(g, p, dev & both, "tot"), lam, rho, mae(g, p, test & both, "tot")))
    grid.sort()
    out["grid"] = [{"dev_mae": a, "lam": b, "rho": c, "test_mae": d} for a, b, c, d in grid]
    _, lam, rho, _ = grid[0]
    p = run_offdef(g, lam=lam, rho=rho)
    out["choice"] = {"lam": lam, "rho": rho}
    rates = {n0: run_rates(g, n0) for n0 in (2.0, 4.0, 8.0)}
    n0 = min(rates, key=lambda k: mae(g, rates[k], dev & both, "tot"))
    lg = np.full(len(g), np.nan)
    means = g[g.both].groupby("season").tot.mean()
    for s in sorted(set(season)):
        if s - 1 in means.index:
            lg[season == s] = means[s - 1]
    for label, sel in (("DEV", dev), ("TEST", test)):
        mk = both & sel & ~np.isnan(p)
        e = tt[mk] - p[mk]
        out[label] = {"n": int(mk.sum()), "mae": round(float(np.abs(e).mean()), 2), "sd": round(float(e.std()), 2),
                      "bias": round(float(e.mean()), 2),
                      "mae_scoring_rates_no_opponent_adjustment": mae(g, rates[n0], mk, "tot"),
                      "mae_league_average_only": mae(g, lg, mk, "tot")}
        if "total" in g:
            lm = mk & g.total.notna().to_numpy()
            ec = tt[lm] - g.total.to_numpy()[lm]
            out[label]["closing_total"] = {"n": int(lm.sum()), "mae": round(float(np.abs(ec).mean()), 2),
                                           "sd": round(float(ec.std()), 2), "bias": round(float(ec.mean()), 2),
                                           "model_mae_same_games": mae(g, p, lm, "tot")}
    out["rates_prior_games"] = n0
    out["league_total_by_season"] = {int(s): round(float(v), 2) for s, v in means.items()}
    out["raw_total_sd"] = round(float(tt[both].std()), 2)
    out["overtime_share"] = round(float((g.ot[both] > 0).mean()), 4)
    out["overtime_mean_total_minus_others"] = round(float(tt[both & (g.ot > 0).to_numpy()].mean() - tt[both & (g.ot == 0).to_numpy()].mean()), 2)
    lv = {}
    mk = both & (dev | test) & ~np.isnan(p)
    for lo, hi in ((0, 45), (45, 52), (52, 59), (59, 99)):
        b = mk & (p >= lo) & (p < hi)
        lv[f"{lo}-{hi}"] = {"n": int(b.sum()), "sd": round(float((tt[b] - p[b]).std()), 2), "bias": round(float((tt[b] - p[b]).mean()), 2)}
    out["by_predicted_total"] = lv
    # option-offence service academies (Army 349, Navy 2426, Air Force 2005): the known blind spot of a points model
    acad = {"349", "2426", "2005"}
    ha, aa = g.home_id.isin(acad).to_numpy(), g.away_id.isin(acad).to_numpy()
    sv = {}
    for lab, sel in (("one service academy", ha ^ aa), ("two service academies", ha & aa), ("no service academy", ~(ha | aa))):
        b = mk & sel
        r = {"n": int(b.sum()), "mean_total": round(float(tt[b].mean()), 1), "model_bias": round(float((tt[b] - p[b]).mean()), 2),
             "model_mae": round(float(np.abs(tt[b] - p[b]).mean()), 2)}
        if "total" in g:
            bl = b & g.total.notna().to_numpy()
            r["closing_total_mean"] = round(float(g.total.to_numpy()[bl].mean()), 1)
            r["closing_bias"] = round(float((tt[bl] - g.total.to_numpy()[bl]).mean()), 2)
            r["closing_mae"] = round(float(np.abs(tt[bl] - g.total.to_numpy()[bl]).mean()), 2)
        sv[lab] = r
    out["service_academies"] = sv
    table("Totals in service-academy games (2020-26, FBS v FBS)", sv)
    print("\nTotals:", json.dumps(out, default=float))
    out["_pred"] = p
    return out


def market(g, pred, tot_pred, sd):
    out = {}
    season, both, m = g.season.to_numpy(), g.both.to_numpy(), g.m.to_numpy()
    has = g.spread.notna().to_numpy()
    wf = np.isin(season, DEV + TEST)
    out["coverage_by_season"] = {int(s): [int((has & both & (season == s)).sum()), int((both & (season == s)).sum())] for s in sorted(set(season))}
    out["coverage_fcs_games"] = [int((has & ~both).sum()), int((~both).sum())]
    print("\nLine coverage, FBS v FBS [with a spread, games]:", out["coverage_by_season"], "FCS games:", out["coverage_fcs_games"])
    cs = -g.spread.to_numpy(float)                    # the market's expected home margin
    wk, reg = g.week.to_numpy(), (g.stype == 2).to_numpy()
    L = has & both
    e = m[L] - cs[L]
    out["closing_spread_all_seasons"] = {
        "n": int(L.sum()), "mae": round(float(np.abs(e).mean()), 3), "sd": round(float(e.std()), 2),
        "bias_home": round(float(e.mean()), 3),
        "favourite_won": round(float((np.sign(cs[L]) == np.sign(m[L]))[cs[L] != 0].mean()), 4),
        "home_covered": round(float((e > 0).sum() / (e != 0).sum()), 4),
        "favourite_covered": round(float((np.sign(cs[L]) * e > 0).sum() / ((e != 0) & (cs[L] != 0)).sum()), 4),
        "push": round(float((e == 0).mean()), 4)}
    print("Closing spread, every FBS v FBS game with a line:", out["closing_spread_all_seasons"])
    aud = {}
    tt_, ct_ = g.tot.to_numpy(), (g.total.to_numpy(float) if "total" in g else np.full(len(g), np.nan))
    for s_ in sorted(set(season)):
        b = L & (season == s_)
        e_ = m[b] - cs[b]
        bt_ = b & ~np.isnan(ct_)
        et = tt_[bt_] - ct_[bt_]
        aud[int(s_)] = {"games": int((both & (season == s_)).sum()), "with_spread": int(b.sum()), "with_total": int(bt_.sum()),
                        "median_books": float(np.median(g.books.to_numpy()[b])) if "books" in g else None,
                        "spread_mae": round(float(np.abs(e_).mean()), 2), "home_covered": round(float((e_ > 0).sum() / (e_ != 0).sum()), 3),
                        "fav_won": round(float((np.sign(cs[b]) == np.sign(m[b]))[cs[b] != 0].mean()), 3),
                        "total_mae": round(float(np.abs(et).mean()), 2), "over": round(float((et > 0).sum() / (et != 0).sum()), 3)}
    out["line_audit_by_season"] = aud
    table("Archived closing lines, audit by season (FBS v FBS)", aud)
    kp = {}
    for k in (3, 7, 10, 14):
        b = L & (np.abs(cs) == k)
        kp[str(k)] = {"n": int(b.sum()), "push": round(float((m[b] == cs[b]).mean()), 4) if b.sum() else None}
    whole = L & (np.abs(cs) % 1 == 0)
    out["push_rate_when_closing_spread_is"] = kp
    out["whole_number_spreads"] = {"share": round(float(whole.sum() / L.sum()), 3), "push": round(float((m[whole] == cs[whole]).mean()), 4)}
    print("Push rate when the closing spread is exactly:", kp, out["whole_number_spreads"])
    sdc = {}
    for lo, hi in ((0, 3.5), (3.5, 7.5), (7.5, 14.5), (14.5, 21.5), (21.5, 99)):
        b = L & (np.abs(cs) >= lo) & (np.abs(cs) < hi)
        sdc[f"{lo}-{hi}"] = {"n": int(b.sum()), "sd": round(float((m[b] - cs[b]).std()), 2), "fav_won": round(float((np.sign(cs[b]) * m[b] > 0).mean()), 3)}
    out["closing_error_by_spread_size"] = sdc
    table("Closing-spread error by size of spread", sdc)

    wres = {}
    for label, sel in (("DEV 2020-22", np.isin(season, DEV)), ("TEST 2023-26", np.isin(season, TEST)), ("ALL 2020-26", wf)):
        mk = L & sel & ~np.isnan(pred)
        X = np.column_stack([np.ones(mk.sum()), cs[mk], pred[mk]])
        beta = np.linalg.lstsq(X, m[mk], rcond=None)[0]
        resid = m[mk] - X @ beta
        cov = np.linalg.inv(X.T @ X) * resid.var(ddof=3)
        dlt = pred[mk] - cs[mk]
        w = float((dlt * (m[mk] - cs[mk])).sum() / (dlt ** 2).sum())
        w_se = float(np.sqrt(((m[mk] - cs[mk] - w * dlt) ** 2).sum() / (mk.sum() - 1) / (dlt ** 2).sum()))
        wres[label] = {"n": int(mk.sum()), "w_close": round(float(beta[1]), 3), "w_model": round(float(beta[2]), 3),
                       "se_w_model": round(float(np.sqrt(cov[2, 2])), 3),
                       "w_model_if_weights_sum_to_1": round(w, 3), "se": round(w_se, 3),
                       "mae_close": round(float(np.abs(m[mk] - cs[mk]).mean()), 3),
                       "mae_model": round(float(np.abs(m[mk] - pred[mk]).mean()), 3),
                       "mae_blend": round(float(np.abs(m[mk] - (cs[mk] + max(w, 0) * dlt)).mean()), 3),
                       "corr_model_close": round(float(np.corrcoef(pred[mk], cs[mk])[0, 1]), 4),
                       "mean_abs_gap": round(float(np.abs(dlt).mean()), 2)}
    out["weight_beside_close"] = wres
    table("The model beside the closing spread", wres)
    # by part of the season
    wk, reg = g.week.to_numpy(), (g.stype == 2).to_numpy()
    part = {}
    for lab, sel in (("weeks 1-4", reg & (wk <= 4)), ("weeks 5-9", reg & (wk >= 5) & (wk <= 9)), ("weeks 10+", reg & (wk >= 10)), ("bowls and playoff", ~reg)):
        mk = L & wf & sel & ~np.isnan(pred)
        dlt = pred[mk] - cs[mk]
        w = float((dlt * (m[mk] - cs[mk])).sum() / (dlt ** 2).sum())
        w_se = float(np.sqrt(((m[mk] - cs[mk] - w * dlt) ** 2).sum() / (mk.sum() - 1) / (dlt ** 2).sum()))
        part[lab] = {"n": int(mk.sum()), "w_model": round(w, 3), "se": round(w_se, 3),
                     "mae_close": round(float(np.abs(m[mk] - cs[mk]).mean()), 2), "mae_model": round(float(np.abs(m[mk] - pred[mk]).mean()), 2)}
    out["weight_by_part_of_season"] = part
    table("Model weight beside the close, by part of the season (2020-26)", part)

    # where the model and the market disagree by construction: the tiers
    hp, ap = power_flags(g)
    home, same = g.home.to_numpy() == 1, g.same_conf.to_numpy()
    tier = {}
    for lab, sel in (("power host v other FBS, weeks 1-2", home & ~same & hp & ~ap & reg & (wk <= 2)),
                     ("power host v other FBS, weeks 3-4", home & ~same & hp & ~ap & reg & (wk >= 3) & (wk <= 4)),
                     ("power host v other FBS, weeks 5+", home & ~same & hp & ~ap & reg & (wk >= 5)),
                     ("other FBS host v power", home & ~same & ~hp & ap),
                     ("all non-conference, home site", home & ~same),
                     ("all conference games, home site", home & same)):
        mk = L & wf & sel & ~np.isnan(pred)
        r_ = (np.sign(m[mk] - cs[mk]) * np.sign(pred[mk] - cs[mk]))[np.abs(pred[mk] - cs[mk]) >= 2]
        w_, l_ = int((r_ > 0).sum()), int((r_ < 0).sum())
        tier[lab] = {"n": int(mk.sum()), "model_bias": round(float((m[mk] - pred[mk]).mean()), 2),
                     "close_bias": round(float((m[mk] - cs[mk]).mean()), 2),
                     "close_minus_model": round(float((cs[mk] - pred[mk]).mean()), 2),
                     "mae_model": round(float(np.abs(m[mk] - pred[mk]).mean()), 2), "mae_close": round(float(np.abs(m[mk] - cs[mk]).mean()), 2),
                     "model_side_ats_gap2": f"{w_}-{l_}", "win_rate": round(w_ / max(w_ + l_, 1), 3)}
    out["tiers_vs_close"] = tier
    table("Model and closing spread by tier (2020-26; bias > 0 means the host did better than predicted)", tier)

    ats = {}
    ats_season = {}
    for s_ in sorted(set(season[wf])):
        mk = L & (season == s_) & ~np.isnan(pred) & (np.abs(pred - cs) >= 3)
        r_ = np.sign(m[mk] - cs[mk]) * np.sign(pred[mk] - cs[mk])
        w_, l_ = int((r_ > 0).sum()), int((r_ < 0).sum())
        ats_season[int(s_)] = {"bets": w_ + l_, "won": w_, "win_rate": round(w_ / max(w_ + l_, 1), 4)}
    out["ats_vs_close_gap3_by_season"] = ats_season
    table("Against the closing spread, model's side, gap of 3 or more, by season", ats_season)
    for label, sel in (("TEST 2023-26", np.isin(season, TEST)), ("ALL 2020-26", wf)):
        rows = {}
        for th in (0.5, 1, 2, 3, 4, 5, 7, 10):
            mk = L & sel & ~np.isnan(pred) & (np.abs(pred - cs) >= th)
            r_ = np.sign(m[mk] - cs[mk]) * np.sign(pred[mk] - cs[mk])
            w_, l_, p_ = int((r_ > 0).sum()), int((r_ < 0).sum()), int((r_ == 0).sum())
            n_ = w_ + l_
            rate = w_ / n_ if n_ else float("nan")
            rows[f"gap >= {th}"] = {"bets": n_, "won": w_, "lost": l_, "push": p_, "win_rate": round(rate, 4),
                                   "ci95": f"{rate - 1.96 * math.sqrt(0.25 / n_):.3f}-{rate + 1.96 * math.sqrt(0.25 / n_):.3f}" if n_ else "",
                                   "roi_at_-110": round((w_ * (100 / 110) - l_) / n_, 4) if n_ else None}
        ats[label] = rows
        table(f"Against the closing spread, taking the model's side, {label}", rows)
    out["ats_vs_close"] = ats

    F = has & ~both & wf & ~np.isnan(pred)
    dF = pred[F] - cs[F]
    wF = float((dF * (m[F] - cs[F])).sum() / (dF ** 2).sum())
    rF = (np.sign(m[F] - cs[F]) * np.sign(dF))[np.abs(dF) >= 3]
    out["fcs_games_vs_close"] = {"n": int(F.sum()), "mae_model": round(float(np.abs(m[F] - pred[F]).mean()), 2),
                                 "mae_close": round(float(np.abs(m[F] - cs[F]).mean()), 2),
                                 "sd_close": round(float((m[F] - cs[F]).std()), 2),
                                 "w_model_beside_close": round(wF, 3),
                                 "se": round(float(np.sqrt(((m[F] - cs[F] - wF * dF) ** 2).sum() / (F.sum() - 1) / (dF ** 2).sum())), 3),
                                 "mean_abs_gap": round(float(np.abs(dF).mean()), 2),
                                 "ats_gap3": f"{int((rF > 0).sum())}-{int((rF < 0).sum())}",
                                 "mean_abs_closing_spread": round(float(np.abs(cs[F]).mean()), 1)}
    print("\nFBS v FCS games beside the closing spread (2020-26):", out["fcs_games_vs_close"])

    if "open_spread" in g:
        ho = g.open_spread.notna().to_numpy() & L & ~np.isnan(pred)
        osd = -g.open_spread.to_numpy(float)
        g_o = pred[ho] - osd[ho]
        w_o = float((g_o * (m[ho] - osd[ho])).sum() / (g_o ** 2).sum())
        out["weight_beside_open"] = {"n": int(ho.sum()), "w_model": round(w_o, 3),
                                     "se": round(float(np.sqrt(((m[ho] - osd[ho] - w_o * g_o) ** 2).sum() / (ho.sum() - 1) / (g_o ** 2).sum())), 3)}
        print("Model weight beside the OPENING spread:", out["weight_beside_open"])
        out["open_coverage_by_season"] = {int(s): int((ho & (season == s)).sum()) for s in sorted(set(season))}
        if ho.sum() > 200:
            move, gap = cs[ho] - osd[ho], pred[ho] - osd[ho]
            moved = move != 0
            rows = {}
            for th in (1, 2, 3, 5, 7):
                b = np.abs(gap) >= th
                side = np.sign(gap[b])
                r_ = np.sign(m[ho][b] - osd[ho][b]) * side
                w_, l_ = int((r_ > 0).sum()), int((r_ < 0).sum())
                rows[f"gap >= {th}"] = {"bets": w_ + l_, "win_rate": round(w_ / (w_ + l_), 4),
                                        "mean_line_move_toward_model_pts": round(float((side * move[b]).mean()), 3),
                                        "share_beating_close": round(float((side * move[b] > 0).mean()), 3),
                                        "share_losing_to_close": round(float((side * move[b] < 0).mean()), 3)}
            out["vs_open"] = {"n": int(ho.sum()), "games_where_line_moved": int(moved.sum()),
                              "share_of_moves_toward_model": round(float((np.sign(move[moved]) == np.sign(gap[moved])).mean()), 4),
                              "line_move_per_point_of_gap": round(float((gap * move).sum() / (gap ** 2).sum()), 4),
                              "mean_abs_move": round(float(np.abs(move).mean()), 2),
                              "mae_open": round(float(np.abs(m[ho] - osd[ho]).mean()), 3),
                              "mae_close_same_games": round(float(np.abs(m[ho] - cs[ho]).mean()), 3),
                              "ats_vs_open": rows}
            print("\nAgainst the opening line:", json.dumps(out["vs_open"]))

    if "total" in g:
        ht = g.total.notna().to_numpy() & both & ~np.isnan(tot_pred)
        tt, ct = g.tot.to_numpy(), g.total.to_numpy(float)
        rows = {}
        for label, sel in (("TEST 2023-26", np.isin(season, TEST)), ("ALL 2020-26", wf)):
            mk = ht & sel
            dlt = tot_pred[mk] - ct[mk]
            w = float((dlt * (tt[mk] - ct[mk])).sum() / (dlt ** 2).sum())
            w_se = float(np.sqrt(((tt[mk] - ct[mk] - w * dlt) ** 2).sum() / (mk.sum() - 1) / (dlt ** 2).sum()))
            r = {"n": int(mk.sum()), "w_model": round(w, 3), "se": round(w_se, 3),
                 "mae_close": round(float(np.abs(tt[mk] - ct[mk]).mean()), 2),
                 "mae_model": round(float(np.abs(tt[mk] - tot_pred[mk]).mean()), 2),
                 "sd_close": round(float((tt[mk] - ct[mk]).std()), 2),
                 "over_rate": round(float((tt[mk] > ct[mk]).sum() / (tt[mk] != ct[mk]).sum()), 4)}
            for th in (2, 4, 6):
                b = np.abs(dlt) >= th
                r_ = np.sign(tt[mk][b] - ct[mk][b]) * np.sign(dlt[b])
                w_, l_ = int((r_ > 0).sum()), int((r_ < 0).sum())
                r[f"model_side_gap>={th}"] = f"{w_}-{l_} ({w_ / max(w_ + l_, 1):.3f})"
            rows[label] = r
        out["totals_vs_close"] = rows
        table("Totals beside the closing total", rows)

    if "home_ml" in g:
        hm = g.home_ml.notna().to_numpy() & g.away_ml.notna().to_numpy() & L & wf & ~np.isnan(pred)

        def imp(x):
            x = np.asarray(x, float)
            return np.where(x < 0, -x / (-x + 100.0), 100.0 / (x + 100.0))
        ph, pa = imp(g.home_ml.to_numpy()[hm]), imp(g.away_ml.to_numpy()[hm])
        fair = ph / (ph + pa)
        win = (m[hm] > 0).astype(float)
        pm = phi(pred[hm] / sd)
        best = None
        for s_ in np.arange(11, 22.01, 0.25):
            v = float(((phi(cs[hm] / s_) - fair) ** 2).mean())
            if best is None or v < best[1]:
                best = (float(s_), v)
        out["moneyline_close_2020_26"] = {"n": int(hm.sum()), "brier_market_no_vig": round(float(((fair - win) ** 2).mean()), 4),
                                          "brier_model_same_games": round(float(((pm - win) ** 2).mean()), 4),
                                          "median_overround": round(float(np.median(ph + pa - 1)), 4),
                                          "sd_linking_closing_spread_to_closing_moneyline": best[0]}
        print("Closing moneyline:", out["moneyline_close_2020_26"])
    return out


if __name__ == "__main__":
    sys.exit(main())
