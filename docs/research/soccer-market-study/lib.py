"""Shared helpers for the soccer market study: de-vig methods, scoring rules,
bootstrap intervals and Asian handicap settlement. numpy/pandas only."""
import numpy as np
import pandas as pd

RNG = np.random.default_rng(20261209)


# football-data.co.uk (data.php): "Since 23/07/2025 Pinnacle's public API for odds
# delivery has become unreliable meaning their odds are systematically out of date
# relative to odds for other bookmakers, including both the pre-closing and closing
# odds." Every Pinnacle price from that date is therefore dropped (set to missing).
PINNACLE_VALID_BEFORE = pd.Timestamp("2025-07-23")
PINNACLE_COLS = ["ps_h", "ps_d", "ps_a", "psc_h", "psc_d", "psc_a", "ps_o", "ps_u", "psc_o", "psc_u",
                 "ps_ahh", "ps_aha", "psc_ahh", "psc_aha"]


def load(path, keep_stale_pinnacle=False):
    o = pd.read_pickle(path)
    df = o["df"]
    if not keep_stale_pinnacle:
        stale = (df.date >= PINNACLE_VALID_BEFORE).to_numpy()
        for c in PINNACLE_COLS:
            if c in df.columns:
                df.loc[stale, c] = np.nan
    gd = (df.hg - df.ag).to_numpy()
    df["y"] = np.where(gd > 0, 0, np.where(gd == 0, 1, 2))
    df["gd"] = gd
    df["over"] = ((df.hg + df.ag) > 2.5).astype(int)
    return df, o["margin"]


# ---------------- de-vig ----------------
def _q(odds):
    return 1.0 / np.asarray(odds, dtype=float)


def devig_mult(odds):
    q = _q(odds)
    return q / q.sum(1, keepdims=True)


def devig_add(odds):
    q = _q(odds)
    p = q - (q.sum(1, keepdims=True) - 1.0) / q.shape[1]
    p = np.clip(p, 1e-6, None)          # additive can go non-positive on extreme longshots
    return p / p.sum(1, keepdims=True)


def devig_power(odds, iters=60):
    """p_i = q_i ** k with k chosen per row so the probabilities sum to 1."""
    q = _q(odds)
    lo = np.full(len(q), 0.5)
    hi = np.full(len(q), 3.0)
    for _ in range(iters):
        mid = (lo + hi) / 2
        s = (q ** mid[:, None]).sum(1)
        hi = np.where(s < 1, mid, hi)
        lo = np.where(s >= 1, mid, lo)
    p = q ** ((lo + hi) / 2)[:, None]
    return p / p.sum(1, keepdims=True)


def devig_shin(odds, iters=60):
    """Shin (1992/93): p_i = (sqrt(z^2 + 4(1-z) q_i^2 / B) - z) / (2(1-z)),
    z = share of insider money, chosen per row so the p_i sum to 1."""
    q = _q(odds)
    B = q.sum(1, keepdims=True)

    def probs(z):
        z = z[:, None]
        return (np.sqrt(z * z + 4 * (1 - z) * q * q / B) - z) / (2 * (1 - z))

    lo = np.zeros(len(q))
    hi = np.full(len(q), 0.4)
    for _ in range(iters):
        mid = (lo + hi) / 2
        s = probs(mid).sum(1)
        lo = np.where(s > 1, mid, lo)
        hi = np.where(s <= 1, mid, hi)
    p = probs((lo + hi) / 2)
    under = (B[:, 0] <= 1.0)             # no margin to remove: plain normalisation
    p[under] = q[under]
    return p / p.sum(1, keepdims=True)


DEVIG = {"multiplicative": devig_mult, "additive": devig_add,
         "power": devig_power, "shin": devig_shin}


# ---------------- scoring ----------------
def logloss_vec(p, y):
    return -np.log(np.clip(p[np.arange(len(y)), y], 1e-12, 1))


def brier_vec(p, y):
    return ((p - np.eye(p.shape[1])[y]) ** 2).sum(1)


def rps_vec(p, y):
    """Ranked probability score for ordered H/D/A."""
    c = np.cumsum(p, 1)[:, :2]
    o = np.cumsum(np.eye(3)[y], 1)[:, :2]
    return ((c - o) ** 2).sum(1) / 2


def boot_mean_ci(x, n_boot=2000, cluster=None, rng=RNG):
    """Mean with a 95% bootstrap interval. cluster: array of group ids to
    resample whole groups (e.g. matches or match days)."""
    x = np.asarray(x, dtype=float)
    if len(x) == 0:
        return np.nan, np.nan, np.nan
    if cluster is None:
        idx = rng.integers(0, len(x), size=(n_boot, len(x)))
        means = x[idx].mean(1)
    else:
        codes, _ = pd.factorize(cluster)
        k = codes.max() + 1
        sums = np.bincount(codes, weights=x, minlength=k)
        cnts = np.bincount(codes, minlength=k).astype(float)
        idx = rng.integers(0, k, size=(n_boot, k))
        means = sums[idx].sum(1) / cnts[idx].sum(1)
    return float(x.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


# ---------------- power-calibration parameter ----------------
def fit_gamma(p, y, lo=0.5, hi=2.0):
    """gamma maximising the likelihood of p_i^gamma / sum_j p_j^gamma.
    gamma > 1: the probabilities are under-confident (favourites win more often
    than stated: favourite-longshot bias remains). gamma = 1: calibrated."""
    lp = np.log(np.clip(p, 1e-12, 1))

    def nll(g):
        z = g * lp
        z = z - z.max(1, keepdims=True)
        return -(z[np.arange(len(y)), y] - np.log(np.exp(z).sum(1))).mean()

    for _ in range(50):                      # golden-section style ternary search
        m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        if nll(m1) < nll(m2):
            hi = m2
        else:
            lo = m1
    return (lo + hi) / 2


# ---------------- Asian handicap ----------------
def ah_units(gd_home, line):
    """Settlement of a 1-unit bet on the HOME side at home handicap `line`
    (quarter lines are split in two half bets). Returns the outcome in 'win
    units': +1 full win, +0.5 half win, 0 push, -0.5 half loss, -1 loss."""
    gd_home = np.asarray(gd_home, dtype=float)
    line = np.asarray(line, dtype=float)
    q = np.round(line * 4).astype(int)
    is_quarter = (q % 2 != 0)
    l1 = np.where(is_quarter, line - 0.25, line)
    l2 = np.where(is_quarter, line + 0.25, line)
    r1 = np.sign(gd_home + l1)
    r2 = np.sign(gd_home + l2)
    return (r1 + r2) / 2


def ah_profit(units, odds):
    """Profit per unit staked given settlement units and decimal odds."""
    return np.where(units > 0, units * (odds - 1), units)


def fmt_ci(m, lo, hi, pct=True, d=2):
    s = 100 if pct else 1
    return f"{m*s:+.{d}f} [{lo*s:+.{d}f}, {hi*s:+.{d}f}]"


# ======================================================================
# Fast helpers added for sections 1 to 5 (analytic intervals, Newton fits)
# ======================================================================
RECENT_FROM = 2022          # "recent" window: seasons starting 2022 or later
TIERS = ("top5", "second", "rest_eu", "extra")
TIER_LABEL = {"top5": "Top five", "second": "Second tiers", "rest_eu": "Other European firsts",
              "extra": "Worldwide extras", "main": "Main 16 leagues", "all": "All"}


def mean_ci(x, cluster=None):
    """Mean with a 95% interval from the normal approximation. With `cluster`
    the standard error is cluster-robust (bets on the same match are not
    independent). Returns (mean, lo, hi, n)."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n == 0:
        return np.nan, np.nan, np.nan, 0
    m = x.mean()
    if n == 1:
        return float(m), np.nan, np.nan, 1
    if cluster is None:
        se = x.std(ddof=1) / np.sqrt(n)
    else:
        codes, _ = pd.factorize(np.asarray(cluster))
        g = codes.max() + 1
        s = np.bincount(codes, weights=x - m, minlength=g)
        se = np.sqrt((s ** 2).sum() * g / max(g - 1, 1)) / n
    return float(m), float(m - 1.96 * se), float(m + 1.96 * se), n


def ci_str(x, cluster=None, scale=100.0, d=2):
    m, lo, hi, n = mean_ci(x, cluster)
    if n == 0:
        return "n/a"
    return f"{m*scale:+.{d}f} [{lo*scale:+.{d}f}, {hi*scale:+.{d}f}]"


def gamma_fit(p, y, iters=25):
    """Newton fit of the calibration exponent gamma in p_i^gamma / sum_j p_j^gamma.
    Returns (gamma, standard error). gamma > 1: favourites win more often than the
    probabilities say (favourite-longshot bias left in); gamma = 1: calibrated."""
    lp = np.log(np.clip(p, 1e-12, 1))
    n = len(y)
    g = 1.0
    for _ in range(iters):
        z = g * lp
        z = z - z.max(1, keepdims=True)
        q = np.exp(z)
        q /= q.sum(1, keepdims=True)
        mu = (q * lp).sum(1)
        grad = (lp[np.arange(n), y] - mu).sum()
        hess = ((q * lp * lp).sum(1) - mu ** 2).sum()
        step = grad / hess
        g += step
        if abs(step) < 1e-9:
            break
    return float(g), float(1.0 / np.sqrt(hess))


def logpool_fit(feats, y, iters=40):
    """Multinomial logit with K features and no free intercepts:
    p_i proportional to exp(sum_k theta_k * F_k[:, i]).
    feats: list of (n, C) arrays (e.g. log market probabilities, log model
    probabilities, or an indicator column for the draw). Returns theta, cov."""
    F = np.stack(feats, axis=2)                 # n, C, K
    n, C, K = F.shape
    th = np.zeros(K)
    th[0] = 1.0
    for _ in range(iters):
        z = F @ th
        z = z - z.max(1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(1, keepdims=True)
        mu = (p[:, :, None] * F).sum(1)          # n, K
        grad = (F[np.arange(n), y] - mu).sum(0)
        H = np.einsum("nc,nck,ncl->kl", p, F, F) - mu.T @ mu
        step = np.linalg.solve(H, grad)
        th = th + step
        if np.abs(step).max() < 1e-10:
            break
    return th, np.linalg.inv(H)


def logpool_predict(feats, th):
    F = np.stack(feats, axis=2)
    z = F @ th
    z = z - z.max(1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(1, keepdims=True)


def valid_odds(df, cols, lo=1.0, hi=1.15):
    """Rows where every price exists, exceeds 1 and the book sum is plausible."""
    O = df[list(cols)].to_numpy(dtype=float)
    ok = np.isfinite(O).all(1) & (O > 1.0).all(1)
    s = np.where(ok, (1.0 / np.where(ok[:, None], O, 2.0)).sum(1), np.nan)
    return ok & (s > lo) & (s < hi)


def ah_ev_from_margin(margin_row_probs, line, odds_home, odds_away):
    """Model expected profit per unit on each side of an Asian handicap, from
    the model's goal-difference distribution (columns = goal diff -10..+10)."""
    k = np.arange(-(margin_row_probs.shape[1] // 2), margin_row_probs.shape[1] // 2 + 1)
    n = len(line)
    ev_h = np.zeros(n)
    ev_a = np.zeros(n)
    for j, gd in enumerate(k):
        u = ah_units(np.full(n, gd), line)
        w = margin_row_probs[:, j]
        ev_h += w * ah_profit(u, odds_home)
        ev_a += w * ah_profit(-u, odds_away)
    return ev_h, ev_a


# ======================================================================
# Helpers for the realistic top-down test, CLV and the model betting test
# ======================================================================
KEY = ["league", "date", "home", "away"]


def attach_soft(df, path):
    """Merge the best-named-sportsbook 1X2 prices (build_softbest.py) on the match key."""
    soft = pd.read_pickle(path)
    out = df.merge(soft, on=KEY, how="left", validate="1:1")
    assert len(out) == len(df)
    return out


def suspect_3way(best, avg):
    """A 'best price' that is probably a data error or a palpable mistake, not a
    price anyone could take: more than 25% above the market average while also
    more than two points of implied probability away from it, or more than
    double the average. Applied per price (same shape as the inputs)."""
    best = np.asarray(best, dtype=float)
    avg = np.asarray(avg, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = best / avg
        dp = 1.0 / avg - 1.0 / best
    return ((r > 1.25) & (dp > 0.02)) | (r > 2.0)


def suspect_2way(best, avg):
    """Two-way markets near even money: a best price more than 15% above the
    average is treated as an error (the 99.9th percentile of Max/Avg in the clean
    seasons is 1.10 to 1.15)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return (np.asarray(best, dtype=float) / np.asarray(avg, dtype=float)) > 1.15


def wls_slope(x, yv, cluster):
    """OLS slope and intercept of yv on x with a cluster-robust standard error for the slope."""
    x = np.asarray(x, dtype=float)
    yv = np.asarray(yv, dtype=float)
    xm = x - x.mean()
    b = (xm * yv).sum() / (xm * xm).sum()
    a = yv.mean() - b * x.mean()
    e = (yv - a - b * x) * xm
    codes, _ = pd.factorize(np.asarray(cluster))
    se = np.sqrt((np.bincount(codes, weights=e) ** 2).sum()) / (xm * xm).sum()
    return float(b), float(se), float(a)


def bet_row(label, sel, profit, won, odds, cluster, extra=None):
    """One results row for the bets selected by `sel`: count, win rate, average
    odds, ROI with a cluster-robust 95% interval and z."""
    n = int(np.sum(sel))
    r = {"rule": label, "bets": n}
    if n == 0:
        return r
    m, lo, hi, _ = mean_ci(profit[sel], cluster[sel])
    se = (hi - lo) / 3.92 if n > 1 else np.nan
    r.update({"win_rate": float(np.mean(won[sel])), "avg_odds": float(np.mean(odds[sel])),
              "ROI_%": m * 100, "lo": lo * 100, "hi": hi * 100,
              "z": m / se if se and se > 0 else np.nan})
    if extra:
        for k, v in extra.items():
            vv = v[sel]
            r[k] = float(np.nanmean(vv)) if np.isfinite(vv).any() else np.nan
    return r
