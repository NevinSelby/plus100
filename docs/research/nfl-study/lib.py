"""Shared helpers for the NFL research scripts (walk-forward only).

Input: data/nfl/games.csv (trimmed nflverse games file; override with NFL_GAMES).
Intermediate per-game prediction files go to NFL_WORK (default: a temp folder).
Run the scripts in order: s1, s2, s3, s4, s5, s6, s7, s8, s9, s10.
"""
import math
import os
import tempfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.environ.get("NFL_GAMES", os.path.join(ROOT, "data", "nfl", "games.csv"))
WORK = os.environ.get("NFL_WORK", os.path.join(tempfile.gettempdir(), "nfl_study"))
os.makedirs(WORK, exist_ok=True)
FRANCHISE = {"OAK": "LV", "SD": "LAC", "STL": "LA"}


def load(path=SRC):
    d = pd.read_csv(path)
    d["home"] = d.home_team.replace(FRANCHISE)
    d["away"] = d.away_team.replace(FRANCHISE)
    d["neutral"] = (d.location == "Neutral").astype(int)
    d["date"] = pd.to_datetime(d.gameday)
    d["played"] = d.home_score.notna()
    d = d.sort_values(["date", "gametime", "game_id"]).reset_index(drop=True)
    return d


def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


ncdf_v = np.vectorize(ncdf)


def elo_pass(d, K, R, HFA, mov=True):
    """538-style Elo with margin-of-victory multiplier. Returns the pre-game
    Elo difference (home minus away, HFA included unless neutral)."""
    r = {}
    out = np.zeros(len(d))
    last = None
    H = d.home.values; A = d.away.values; S = d.season.values
    N = d.neutral.values; M = d.result.values; P = d.played.values
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in r:
                    r[t] = 1500.0 + (1.0 - R) * (r[t] - 1500.0)
            last = S[i]
        h, a = H[i], A[i]
        rh = r.get(h, 1500.0); ra = r.get(a, 1500.0)
        dr = rh - ra + (0.0 if N[i] else HFA)
        out[i] = dr
        if not P[i]:
            continue
        m = M[i]
        e = 1.0 / (1.0 + 10.0 ** (-dr / 400.0))
        s = 1.0 if m > 0 else (0.5 if m == 0 else 0.0)
        if mov:
            wd = dr if m > 0 else -dr
            mult = math.log(abs(m) + 1.0) * 2.2 / (wd * 0.001 + 2.2)
        else:
            mult = 1.0
        delta = K * mult * (s - e)
        r[h] = rh + delta; r[a] = ra - delta
    return out, r


def pts_pass(d, k, R, hfa, cap):
    """Points-scale rating ("margin Elo"): rating difference is the predicted
    margin. Update is k * (capped margin - prediction)."""
    r = {}
    out = np.zeros(len(d))
    last = None
    H = d.home.values; A = d.away.values; S = d.season.values
    N = d.neutral.values; M = d.result.values; P = d.played.values
    for i in range(len(d)):
        if S[i] != last:
            if last is not None:
                for t in r:
                    r[t] = (1.0 - R) * r[t]
            last = S[i]
        h, a = H[i], A[i]
        rh = r.get(h, 0.0); ra = r.get(a, 0.0)
        pred = rh - ra + (0.0 if N[i] else hfa)
        out[i] = pred
        if not P[i]:
            continue
        m = max(-cap, min(cap, M[i]))
        delta = k * (m - pred)
        r[h] = rh + delta; r[a] = ra - delta
    return out, r


def metrics(pred, result, sigma, label=""):
    """Straight-up accuracy (ties in result dropped, pred==0 counts half),
    Brier of P(home win)=Phi(pred/sigma) on non-tied games, margin MAE/RMSE."""
    pred = np.asarray(pred, float); result = np.asarray(result, float)
    nt = result != 0
    win = (result[nt] > 0).astype(float)
    pick = np.where(pred[nt] > 0, 1.0, np.where(pred[nt] == 0, 0.5, 0.0))
    acc = np.mean(np.where(pick == 0.5, 0.5, (pick == win).astype(float)))
    sg = np.asarray(sigma, float)
    p = ncdf_v(pred[nt] / (sg[nt] if sg.ndim else sg))
    brier = np.mean((p - win) ** 2)
    ll = -np.mean(win * np.log(np.clip(p, 1e-9, 1)) + (1 - win) * np.log(np.clip(1 - p, 1e-9, 1)))
    err = result - pred
    return dict(label=label, n=len(pred), acc=acc, brier=brier, logloss=ll,
                mae=np.mean(np.abs(err)), rmse=math.sqrt(np.mean(err ** 2)), bias=np.mean(err))


def ats(pick_home, result, line, price=-110):
    """ATS record for bets on the home side (pick_home True) or away side at
    the given closing line. Returns wins, losses, pushes, ROI per unit staked."""
    pick_home = np.asarray(pick_home, bool); result = np.asarray(result, float); line = np.asarray(line, float)
    diff = result - line
    w = np.sum((pick_home & (diff > 0)) | (~pick_home & (diff < 0)))
    l = np.sum((pick_home & (diff < 0)) | (~pick_home & (diff > 0)))
    p = np.sum(diff == 0)
    pay = 100.0 / abs(price) if price < 0 else price / 100.0
    n = w + l + p
    roi = (w * pay - l) / n if n else float("nan")
    return int(w), int(l), int(p), roi


def fmt_ats(w, l, p, roi):
    n = w + l
    pct = w / n if n else float("nan")
    se = math.sqrt(0.25 / n) if n else float("nan")
    z = (pct - 0.5) / se if n else float("nan")
    return f"{w}-{l}-{p}  win% {pct:.3f} (n={n}, z vs 50% {z:+.2f})  ROI@-110 {roi:+.3%}"
