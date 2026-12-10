"""Prototype of the production NFL model (research file, not wired into the backend).

Needs only numpy and pandas. Every number is fitted from data/nfl/games.csv at run time:
there are no stored coefficients. The candidate lists below are search ranges, not answers.

    python docs/research/nfl_prototype.py            fit on all data, print the fitted model, timings, upcoming games
    python docs/research/nfl_prototype.py --eval     also run the walk-forward evaluation (2015 onward)

Sign convention everywhere: margin = home points minus away points, and a positive spread
means the home team is favoured by that many points (same as nflverse spread_line). A
sportsbook's home handicap is the negative of that number.
"""
import math
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
GAMES = os.environ.get("NFL_GAMES", os.path.abspath(os.path.join(HERE, "..", "..", "data", "nfl", "games.csv")))
FRANCHISE = {"OAK": "LV", "SD": "LAC", "STL": "LA"}   # relocations: one rating per franchise
FIT_FROM = 2002        # seasons before this only warm the ratings up (32 teams since 2002)
WINDOW = 10            # seasons used for sigma and key-number weights (extra-point rule changed in 2015)
MAXM = 70              # margins beyond +-70 never happen
MS = np.arange(-MAXM, MAXM + 1)

# search ranges for the fit (coordinate descent, lowest squared error on past games)
RANGES = {
    "k": [0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.10],       # team rating gain per game
    "R": [0.2, 0.3, 0.4, 0.5, 0.6],                        # share of team rating lost between seasons
    "kq": [0.0, 0.01, 0.02, 0.03, 0.04, 0.06],             # quarterback rating gain per game
    "Rq": [0.0, 0.1, 0.25, 0.4],                           # share of quarterback rating lost between seasons
    "q0": [0.0, -1.0, -2.0, -3.0, -4.0],                   # rating of a quarterback with no starts yet
    "cap": [21.0, 28.0, 35.0, 99.0],                       # margin cap used in the update (blowouts)
    "kh": [0.0, 0.00025, 0.0005, 0.001, 0.002, 0.004],     # gain of the running home-field estimate (0 = never moves)
}
START = {"k": 0.06, "R": 0.4, "kq": 0.02, "Rq": 0.1, "q0": -1.0, "cap": 28.0, "kh": 0.001}
T_RANGES = {"k": [0.02, 0.03, 0.04, 0.05, 0.06], "R": [0.2, 0.3, 0.4, 0.5, 0.6], "kmu": [0.001, 0.002, 0.005, 0.01]}
T_START = {"k": 0.04, "R": 0.4, "kmu": 0.002}


# ----------------------------------------------------------------------------- data
def load_games(path=GAMES):
    use = ["game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score", "home_team",
           "home_score", "location", "espn", "away_rest", "home_rest", "away_moneyline", "home_moneyline", "spread_line",
           "total_line", "div_game", "roof", "temp", "wind", "away_qb_id", "home_qb_id", "away_qb_name", "home_qb_name"]
    d = pd.read_csv(path, usecols=use)
    d["home"] = d.home_team.replace(FRANCHISE)
    d["away"] = d.away_team.replace(FRANCHISE)
    d["neutral"] = (d.location == "Neutral").astype(int)
    d["date"] = pd.to_datetime(d.gameday)
    d["played"] = d.home_score.notna()
    d["result"] = d.home_score - d.away_score
    d["total"] = d.home_score + d.away_score
    d["rest"] = (d.home_rest - d.away_rest).clip(-7, 7).astype(float)
    d["indoor"] = d.roof.isin(["dome", "closed"]).astype(float)
    wind_known = d.wind.notna() & (d.indoor == 0)
    d["wind_known"] = wind_known
    d["windx"] = np.where(wind_known, (d.wind.fillna(0) - 10.0).clip(lower=0), 0.0)   # mph above 10, outdoor only
    return d.sort_values(["date", "gametime", "game_id"]).reset_index(drop=True)


class Arrays:
    """Plain lists for the sequential passes (faster than pandas row access)."""

    def __init__(self, d):
        self.n = len(d)
        self.H = d.home.tolist(); self.A = d.away.tolist(); self.S = d.season.tolist()
        self.N = d.neutral.tolist(); self.P = d.played.tolist()
        self.M = d.result.fillna(0.0).tolist(); self.T = d.total.fillna(0.0).tolist()
        self.HQ = [q if isinstance(q, str) else None for q in d.home_qb_id.tolist()]
        self.AQ = [q if isinstance(q, str) else None for q in d.away_qb_id.tolist()]
        first = d[d.played & (d.neutral == 0) & (d.season <= d.season.min() + 2)]
        self.hfa0 = float(first.result.mean())           # starting home field: mean home margin of the first three seasons
        self.mu0 = float(d[d.played & (d.season <= d.season.min() + 2)].total.mean())


# ----------------------------------------------------------------------------- margin rating
def margin_pass(a, k, R, kq, Rq, q0, cap, kh, state=False):
    """Team rating + quarterback rating, both in points, plus a slowly moving home-field term.
    The value written for each game uses only games before it, so the output is walk-forward."""
    r = {}; qv = {}; hfa = a.hfa0; last = None
    out = np.zeros(a.n)
    H, A, S, N, P, M, HQ, AQ = a.H, a.A, a.S, a.N, a.P, a.M, a.HQ, a.AQ
    for i in range(a.n):
        s = S[i]
        if s != last:
            if last is not None:
                keep = 1.0 - R
                for t in r: r[t] *= keep
                if Rq:
                    keepq = 1.0 - Rq
                    for t in qv: qv[t] *= keepq
            last = s
        h = H[i]; aw = A[i]; hq = HQ[i]; aq = AQ[i]
        rh = r.get(h, 0.0); ra = r.get(aw, 0.0)
        known = hq is not None and aq is not None
        if known:
            qh = qv.get(hq, q0); qa = qv.get(aq, q0)
        else:
            qh = qa = 0.0
        pred = rh + qh - ra - qa + (0.0 if N[i] else hfa)
        out[i] = pred
        if not P[i]:
            continue
        m = M[i]
        m = cap if m > cap else (-cap if m < -cap else m)
        err = m - pred
        r[h] = rh + k * err; r[aw] = ra - k * err
        if known and kq:
            qv[hq] = qh + kq * err; qv[aq] = qa - kq * err
        if not N[i]:
            hfa += kh * err
    return (out, r, qv, hfa) if state else out


def total_pass(a, k, R, kmu, state=False):
    """Team total-points tendency: expected total = league level + home tendency + away tendency."""
    t = {}; mu = a.mu0; last = None
    out = np.zeros(a.n)
    H, A, S, P, T = a.H, a.A, a.S, a.P, a.T
    for i in range(a.n):
        s = S[i]
        if s != last:
            if last is not None:
                keep = 1.0 - R
                for x in t: t[x] *= keep
            last = s
        h = H[i]; aw = A[i]
        th = t.get(h, 0.0); ta = t.get(aw, 0.0)
        pred = mu + th + ta
        out[i] = pred
        if not P[i]:
            continue
        err = T[i] - pred
        t[h] = th + k * err; t[aw] = ta + k * err; mu += kmu * err
    return (out, t, mu) if state else out


def descend(fn, ranges, start, y, mask, cache):
    """Coordinate descent over the candidate lists; returns the best parameters and predictions."""
    def loss(p):
        key = tuple(p[n] for n in ranges)
        if key not in cache:
            cache[key] = fn(**p)
        return float(np.mean((y[mask] - cache[key][mask]) ** 2)), cache[key]

    best = dict(start); best_loss, best_pred = loss(best)
    for _ in range(6):
        improved = False
        for name, cands in ranges.items():
            for c in cands:
                if c == best[name]:
                    continue
                trial = dict(best); trial[name] = c
                l, pr = loss(trial)
                if l < best_loss - 1e-9:
                    best, best_loss, best_pred, improved = trial, l, pr, True
        if not improved:
            break
    return best, best_loss, best_pred


# ----------------------------------------------------------------------------- distributions
_ERF = np.vectorize(math.erf)


def ncdf(x):
    return 0.5 * (1.0 + _ERF(np.asarray(x, float) / math.sqrt(2.0)))


def smooth_pmf(mu, sigma):
    mu = np.atleast_1d(np.asarray(mu, float))[:, None]
    return ncdf((MS[None, :] + 0.5 - mu) / sigma) - ncdf((MS[None, :] - 0.5 - mu) / sigma)


def fit_key_weights(spread, result, sigma, pool_from=22):
    """Observed / expected count of each absolute final margin, expectation taken from a rounded
    normal centred on the closing spread. Margins of 22+ share one pooled weight."""
    pm = smooth_pmf(spread, sigma); am = np.abs(result)
    w = np.ones(MAXM + 1)
    exp_ = np.array([pm[:, MS == k].sum() + (pm[:, MS == -k].sum() if k else 0.0) for k in range(MAXM + 1)])
    obs = np.array([(am == k).sum() for k in range(MAXM + 1)], float)
    w[:pool_from] = obs[:pool_from] / exp_[:pool_from]
    w[pool_from:] = obs[pool_from:].sum() / exp_[pool_from:].sum()
    return w


def margin_pmf(location, sigma, w):
    """Probability of every integer home margin from -70 to 70, one row per game."""
    pm = smooth_pmf(location, sigma) * w[np.abs(MS)][None, :]
    return pm / pm.sum(1, keepdims=True)


def split_at(pm, line):
    """P(margin > line) and P(margin == line). line is in home-margin terms (positive = home must win by more)."""
    line = np.atleast_1d(np.asarray(line, float))[:, None]
    return (pm * (MS[None, :] > line)).sum(1), (pm * (MS[None, :] == line)).sum(1)


def match_location(line, sigma, w, target=0.5, iters=28):
    """Location of the pmf such that P(home beats `line` | no push) equals `target`
    (the no-vig market probability at that line; 0.5 when only the line is known)."""
    line = np.atleast_1d(np.asarray(line, float)); target = np.broadcast_to(np.asarray(target, float), line.shape)
    lo = line - 8.0; hi = line + 8.0
    for _ in range(iters):
        mid = (lo + hi) / 2.0
        over, push = split_at(margin_pmf(mid, sigma, w), line)
        val = over / (1.0 - push)
        lo = np.where(val < target, mid, lo); hi = np.where(val >= target, mid, hi)
    return (lo + hi) / 2.0


# ----------------------------------------------------------------------------- the model
class NFLModel:
    def __init__(self, d, upto=None, caches=None):
        """Fit on every played game in seasons before `upto` (None = all played games)."""
        self.d = d
        self.a = Arrays(d)
        self.upto = upto
        S = d.season.values; P = d.played.values
        res = d.result.fillna(0).values; tot = d.total.fillna(0).values
        tr = P & (S >= FIT_FROM) & ((S < upto) if upto else True)
        self.train_mask = tr
        caches = caches if caches is not None else ({}, {})
        a = self.a
        # 1. margin rating
        self.mp, _, base = descend(lambda **p: margin_pass(a, **p), RANGES, START, res, tr, caches[0])
        # 2. rest advantage, least squares through the origin on the rating's errors
        rest = d.rest.values
        self.rest_coef = float(np.dot(rest[tr], (res - base)[tr]) / np.dot(rest[tr], rest[tr]))
        self.margin_pred = base + self.rest_coef * rest
        # 3. totals rating, then roof and wind on its errors (wind only where it was recorded)
        self.tp, _, tbase = descend(lambda **p: total_pass(a, **p), T_RANGES, T_START, tot, tr, caches[1])
        indoor = d.indoor.values; windx = d.windx.values
        trw = tr & (d.wind_known.values | (indoor == 1))
        X = np.column_stack([np.ones(len(d)), indoor, windx])
        self.total_coef = np.linalg.lstsq(X[trw], (tot - tbase)[trw], rcond=None)[0]
        self.total_base = tbase
        self.total_pred_nowind = tbase + self.total_coef[0] + self.total_coef[1] * indoor
        self.total_pred = self.total_pred_nowind + self.total_coef[2] * windx
        # 4. spreads of the errors over the last WINDOW seasons of the training data
        last = int(S[tr].max()); recent = tr & (S > last - WINDOW)
        sp = d.spread_line.values; tl = d.total_line.values
        self.window = (last - WINDOW + 1, last)
        self.sigma_market = float(np.sqrt(np.mean((res - sp)[recent] ** 2)))
        self.sigma_model = float(np.sqrt(np.mean((res - self.margin_pred)[recent] ** 2)))
        self.sigma_total_market = float(np.sqrt(np.mean((tot - tl)[recent] ** 2)))
        self.sigma_total_model = float(np.sqrt(np.mean((tot - self.total_pred)[recent] ** 2)))
        # 5. key-number weights from the same window
        self.w = fit_key_weights(sp[recent], res[recent], self.sigma_market)
        self.n_train = int(tr.sum()); self.n_recent = int(recent.sum())
        self.n_passes = (len(caches[0]), len(caches[1]))

    # ---- probabilities -------------------------------------------------------
    def pmf_from_market(self, spread, p_home_cover=0.5):
        """Margin distribution anchored on a market spread (home favoured = positive)."""
        return margin_pmf(match_location(spread, self.sigma_market, self.w, p_home_cover), self.sigma_market, self.w)

    def pmf_from_model(self, margin):
        return margin_pmf(margin, self.sigma_model, self.w)

    @staticmethod
    def cover(pm, spread):
        """Home side laying `spread` (negative = home getting points): win, push, lose."""
        over, push = split_at(pm, spread)
        return over, push, 1.0 - over - push

    @staticmethod
    def win(pm):
        over, tie = split_at(pm, 0.0)
        return over / (1.0 - tie)                # a tie refunds a moneyline bet

    def total_over(self, centre, line, sigma=None):
        """P(total > line) for half-point lines; whole-number lines get the rounded-normal push."""
        sigma = sigma or self.sigma_total_market
        centre = np.atleast_1d(np.asarray(centre, float)); line = np.atleast_1d(np.asarray(line, float))
        whole = (line % 1 == 0)
        over = 1.0 - ncdf((line + np.where(whole, 0.5, 0.0) - centre) / sigma)
        push = np.where(whole, ncdf((line + 0.5 - centre) / sigma) - ncdf((line - 0.5 - centre) / sigma), 0.0)
        return over, push

    def teaser_leg(self, spread, side, points=6.0, p_home_cover=0.5):
        """Win probability of one teaser leg. spread is the market line (home favoured = positive);
        side is 'home' or 'away'. Pushes are reported separately."""
        pm = self.pmf_from_market(spread, p_home_cover)
        if side == "home":
            over, push = split_at(pm, np.asarray(spread, float) - points)
            return over, push
        over, push = split_at(pm, np.asarray(spread, float) + points)
        return 1.0 - over - push, push

    def key_number_table(self, numbers=range(1, 18)):
        """For a favourite whose market line sits on each whole number: the chance of landing
        exactly on it, and what each half point either side is worth in fair American odds."""
        rows = []
        for k in numbers:
            pm = self.pmf_from_market(float(k))
            push = float(split_at(pm, float(k))[1][0])
            win_minus_half = float(split_at(pm, k - 0.5)[0][0])      # laying k-0.5
            win_plus_half = float(split_at(pm, k + 0.5)[0][0])       # laying k+0.5
            rows.append(dict(number=k, push=push, fair_lay_k_minus_half=fair_american(win_minus_half),
                             fair_lay_k_plus_half=fair_american(win_plus_half),
                             fair_take_k_plus_half=fair_american(1.0 - win_plus_half)))
        return pd.DataFrame(rows)


def fair_american(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -100.0 * p / (1.0 - p) if p >= 0.5 else 100.0 * (1.0 - p) / p


def devig(ml_a, ml_b):
    """Proportional no-vig probability of side a from two American prices."""
    def imp(ml):
        return -ml / (-ml + 100.0) if ml < 0 else 100.0 / (ml + 100.0)
    a, b = imp(ml_a), imp(ml_b)
    return a / (a + b)


# ----------------------------------------------------------------------------- evaluation
def evaluate(d, first=2015):
    """Walk-forward: for each season, everything (ratings, parameters, rest, roof, wind, sigma,
    key weights) comes from earlier seasons only."""
    caches = ({}, {})
    rows = []
    S = d.season.values; P = d.played.values
    for season in range(first, int(d[d.played].season.max()) + 1):
        m = NFLModel(d, upto=season, caches=caches)
        te = P & (S == season)
        q = d[te]
        res = q.result.values; tot = q.total.values
        mm = m.margin_pred[te]; sp = q.spread_line.values
        pm_model = m.pmf_from_model(mm); pm_mkt = m.pmf_from_market(sp)
        rows.append(pd.DataFrame({
            "season": season, "result": res, "total": tot, "spread": sp, "total_line": q.total_line.values,
            "model": mm, "model_total": m.total_pred[te], "model_total_nowind": m.total_pred_nowind[te],
            "p_model": NFLModel.win(pm_model), "p_market": NFLModel.win(pm_mkt),
            "p_model_normal": ncdf(mm / m.sigma_model), "p_market_normal": ncdf(sp / m.sigma_market),
            "sigma_model": m.sigma_model, "sigma_market": m.sigma_market,
            "k": m.mp["k"], "R": m.mp["R"], "kq": m.mp["kq"], "Rq": m.mp["Rq"], "q0": m.mp["q0"], "cap": m.mp["cap"], "kh": m.mp["kh"],
            "rest_coef": m.rest_coef, "indoor": m.total_coef[1], "wind": m.total_coef[2],
        }))
    E = pd.concat(rows, ignore_index=True)
    nt = E.result != 0
    win = (E.result[nt] > 0).astype(float)

    def line(name, pred, p):
        pick = np.where(pred[nt] > 0, 1.0, np.where(pred[nt] == 0, 0.5, 0.0))
        acc = np.mean(np.where(pick == 0.5, 0.5, (pick == win).astype(float)))
        pp = np.clip(p[nt], 1e-9, 1 - 1e-9)
        return dict(model=name, n=len(E), accuracy=acc, brier=np.mean((pp - win) ** 2),
                    logloss=-np.mean(win * np.log(pp) + (1 - win) * np.log(1 - pp)),
                    mae=np.mean(np.abs(E.result - pred)), rmse=math.sqrt(np.mean((E.result - pred) ** 2)), bias=np.mean(E.result - pred))

    out = pd.DataFrame([line("model (ratings + quarterback + rest)", E.model, E.p_model),
                        line("closing spread", E.spread, E.p_market)])
    print("\n== walk-forward evaluation, seasons %d-%d ==" % (first, E.season.max()))
    print(out.round(4).to_string(index=False))
    print("win probability from a plain normal instead of the key-number pmf: Brier model %.4f, closing %.4f" % (
        np.mean((E.p_model_normal[nt] - win) ** 2), np.mean((E.p_market_normal[nt] - win) ** 2)))
    X = np.column_stack([E.model, E.spread]); b = np.linalg.lstsq(X, E.result, rcond=None)[0]; r_ = E.result - X @ b
    XtXi = np.linalg.inv(X.T @ X); meat = (X * r_.values[:, None]).T @ (X * r_.values[:, None]); se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
    print("margin = a*model + b*closing spread: a = %.3f +-%.3f, b = %.3f +-%.3f" % (b[0], se[0], b[1], se[1]))
    diff = E.model - E.spread
    for lo, hi in ((1, 2), (2, 3), (3, 99), (0, 99)):
        k = (diff.abs() >= lo) & (diff.abs() < hi)
        e = (E.result - E.spread)[k]; side = np.sign(diff[k])
        w = int(((e * side) > 0).sum()); l = int(((e * side) < 0).sum()); pu = int((e == 0).sum())
        print("  model vs closing spread, |difference| in [%d,%d): %d-%d-%d  %.1f%% +-%.1f  return at -110 %+.1f%%" % (
            lo, hi, w, l, pu, 100 * w / (w + l), 100 * math.sqrt(0.25 / (w + l)), 100 * (w * 100 / 110 - l) / (w + l + pu)))
    for name, col in (("totals rating + roof + wind", "model_total"), ("totals rating + roof", "model_total_nowind"), ("closing total", "total_line")):
        e = E.total - E[col]
        print("  %-28s total MAE %.3f RMSE %.3f bias %+.3f" % (name, e.abs().mean(), math.sqrt((e ** 2).mean()), e.mean()))
    print("parameters chosen by season:")
    print(E.groupby("season")[["k", "R", "kq", "Rq", "q0", "cap", "kh", "rest_coef", "indoor", "wind", "sigma_model", "sigma_market"]].first().round(5).to_string())
    return E


# ----------------------------------------------------------------------------- main
def main():
    import tracemalloc
    t0 = time.time()
    d = load_games()
    t_load = time.time() - t0
    tracemalloc.start()
    t0 = time.time()
    m = NFLModel(d)
    t_fit = time.time() - t0
    peak = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    t0 = time.time(); margin_pass(m.a, **m.mp); t_pass = time.time() - t0
    played = d[d.played]
    print("file:", GAMES)
    print("games %d, played %d (%s to %s)" % (len(d), len(played), played.gameday.min(), played.gameday.max()))
    print("load %.2fs, full fit %.2fs (peak traced memory %.1f MB), one rating pass %.0f ms" % (t_load, t_fit, peak, 1000 * t_pass))
    print("fitted on %d games (seasons %d on); sigma and key weights on %d games (seasons %d-%d)" % (m.n_train, FIT_FROM, m.n_recent, *m.window))
    print("rating passes run by the search: margin %d, totals %d" % m.n_passes)
    print("margin rating parameters:", m.mp, "| rest per day %.3f" % m.rest_coef)
    print("totals rating parameters:", m.tp, "| const %+.2f indoor %+.2f per mph over 10 %+.3f" % tuple(m.total_coef))
    print("sigma: margin around closing spread %.2f, around model %.2f; total around closing total %.2f, around model %.2f" % (
        m.sigma_market, m.sigma_model, m.sigma_total_market, m.sigma_total_model))
    _, r, qv, hfa = margin_pass(m.a, state=True, **m.mp)
    print("home field now %.2f points" % hfa)
    print("key-number weights (margin: weight):", {k: round(float(m.w[k]), 2) for k in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 17)})
    print("\nkey-number table (favourite's market line sits on the number):")
    print(m.key_number_table().round(3).to_string(index=False))
    print("\nteaser legs, 6 points, from the fitted distribution (line at a fair 50/50):")
    for lab, spread, side in (("favourite -8.5 to -2.5", 8.5, "home"), ("favourite -8 to -2", 8.0, "home"), ("favourite -7.5 to -1.5", 7.5, "home"),
                              ("underdog +1.5 to +7.5", 1.5, "away"), ("underdog +2 to +8", 2.0, "away"), ("underdog +2.5 to +8.5", 2.5, "away"),
                              ("favourite -3 to +3", 3.0, "home"), ("underdog +3 to +9", 3.0, "away"), ("favourite -5.5 to +0.5", 5.5, "home"),
                              ("underdog +5.5 to +11.5", 5.5, "away"), ("favourite -10 to -4", 10.0, "home")):
        pw, pp = m.teaser_leg(spread, side)
        print("  %-26s win %.3f push %.3f -> win excluding pushes %.3f" % (lab, pw[0], pp[0], pw[0] / (1 - pp[0])))
    print("  break-even per leg, two legs: -110 %.4f, -120 %.4f, -130 %.4f" % (math.sqrt(110 / 210), math.sqrt(120 / 220), math.sqrt(130 / 230)))
    up = d[~d.played & d.spread_line.notna()].head(16)
    if len(up):
        idx = up.index.values
        pm_model = m.pmf_from_model(m.margin_pred[idx])
        pc = [devig(h, a_) if h == h and a_ == a_ else float("nan") for h, a_ in zip(up.home_moneyline, up.away_moneyline)]
        pm_mkt = m.pmf_from_market(up.spread_line.values)
        show = pd.DataFrame({"game": up.game_id.values, "home_qb": up.home_qb_name.values, "away_qb": up.away_qb_name.values,
                             "model_margin": m.margin_pred[idx].round(1), "market_spread": up.spread_line.values,
                             "p_home_model": NFLModel.win(pm_model).round(3), "p_home_from_spread": NFLModel.win(pm_mkt).round(3), "p_home_moneyline": np.round(pc, 3),
                             "model_total": m.total_pred_nowind[idx].round(1), "market_total": up.total_line.values})
        print("\nnext games (model beside the current market number in the file):")
        print(show.to_string(index=False))
    if "--eval" in sys.argv:
        t0 = time.time(); evaluate(d); print("evaluation took %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
