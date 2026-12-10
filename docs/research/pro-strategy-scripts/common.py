"""Shared helpers for the pro-strategy research prototypes.

Needs only pandas + numpy. Reads the football-data.co.uk CSVs already in data/club.
Run from the repo root:  .venv/bin/python docs/research/pro-strategy-scripts/<script>.py
"""
from __future__ import annotations

import glob
import os
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
CLUB = ROOT / "data" / "club"

TOP = {"E0", "SP1", "I1", "D1", "F1"}                     # big five top flights
SECOND = {"E1", "D2", "I2", "SP2", "F2"}                  # their second tiers
OTHER = {"B1", "N1", "P1", "T1", "G1", "SC0"}             # smaller top flights


def tier(div: str) -> str:
    return "big5 top" if div in TOP else "second tier" if div in SECOND else "small top flight"


def load_club(first_season: int = 1213) -> pd.DataFrame:
    """All club matches from `first_season` (e.g. 1213 = 2012-13) with every odds column kept."""
    frames = []
    for f in sorted(glob.glob(str(CLUB / "*.csv"))):
        div, season = os.path.basename(f)[:-4].split("_")
        s = int(season)
        # season codes: 0001..2627 ; treat 9xxx as 1990s (none present)
        if s < first_season:
            continue
        try:
            d = pd.read_csv(f, encoding="latin-1", on_bad_lines="skip", low_memory=False)
        except Exception:
            continue
        d = d.dropna(subset=["FTR"]) if "FTR" in d.columns else d.iloc[0:0]
        d["div"] = div
        d["season"] = season
        frames.append(d)
    m = pd.concat(frames, ignore_index=True, sort=False)
    m = m[m.FTR.isin(["H", "D", "A"])].copy()
    m["res"] = m.FTR.map({"H": 0, "D": 1, "A": 2}).astype(int)
    m["tier"] = m["div"].map(tier)
    return m


def odds3(m: pd.DataFrame, prefix: str, suffix: str = "") -> np.ndarray:
    """n x 3 decimal odds array for columns like PSCH/PSCD/PSCA (prefix='PSC')."""
    cols = [f"{prefix}H{suffix}", f"{prefix}D{suffix}", f"{prefix}A{suffix}"]
    if not all(c in m.columns for c in cols):
        return np.full((len(m), 3), np.nan)
    o = m[cols].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    o[(o <= 1.0).any(axis=1) | np.isnan(o).any(axis=1)] = np.nan
    return o


# ---------------------------------------------------------------- de-vig methods
def devig_multiplicative(o: np.ndarray) -> np.ndarray:
    q = 1.0 / o
    return q / q.sum(axis=1, keepdims=True)


def devig_additive(o: np.ndarray) -> np.ndarray:
    q = 1.0 / o
    p = q - (q.sum(axis=1, keepdims=True) - 1.0) / o.shape[1]
    return p


def devig_power(o: np.ndarray, iters: int = 60) -> np.ndarray:
    """p_i = q_i ** k with k >= 1 chosen so the probabilities sum to 1 (bisection)."""
    q = 1.0 / o
    lo = np.ones(len(q))
    hi = np.full(len(q), 3.0)
    for _ in range(iters):
        mid = (lo + hi) / 2
        s = (q ** mid[:, None]).sum(axis=1)
        hi = np.where(s < 1, mid, hi)
        lo = np.where(s >= 1, mid, lo)
    return q ** ((lo + hi) / 2)[:, None]


def devig_shin(o: np.ndarray, iters: int = 60) -> np.ndarray:
    """Shin (1993): p_i = (sqrt(z^2 + 4(1-z) q_i^2 / S) - z) / (2(1-z)), z by bisection."""
    q = 1.0 / o
    S = q.sum(axis=1)
    lo = np.zeros(len(q))
    hi = np.full(len(q), 0.4)

    def probs(z):
        z = z[:, None]
        return (np.sqrt(z ** 2 + 4 * (1 - z) * q ** 2 / S[:, None]) - z) / (2 * (1 - z))

    for _ in range(iters):
        mid = (lo + hi) / 2
        s = probs(mid).sum(axis=1)
        lo = np.where(s > 1, mid, lo)
        hi = np.where(s <= 1, mid, hi)
    return probs((lo + hi) / 2)


def devig_odds_ratio(o: np.ndarray, iters: int = 60) -> np.ndarray:
    """Odds-ratio method: p_i = q_i / (c + q_i - c q_i), c >= 1 so the sum is 1."""
    q = 1.0 / o
    lo = np.ones(len(q))
    hi = np.full(len(q), 3.0)
    for _ in range(iters):
        mid = (lo + hi) / 2
        c = mid[:, None]
        s = (q / (c + q - c * q)).sum(axis=1)
        hi = np.where(s < 1, mid, hi)
        lo = np.where(s >= 1, mid, lo)
    c = ((lo + hi) / 2)[:, None]
    return q / (c + q - c * q)


def devig_mpto(o: np.ndarray) -> np.ndarray:
    """Margin proportional to odds (Buchdahl): fair = n*o / (n - M*o), M = overround - 1."""
    n = o.shape[1]
    M = (1.0 / o).sum(axis=1, keepdims=True) - 1.0
    fair = n * o / (n - M * o)
    return 1.0 / fair


DEVIG = {
    "multiplicative": devig_multiplicative,
    "additive": devig_additive,
    "power": devig_power,
    "shin": devig_shin,
    "odds_ratio": devig_odds_ratio,
    "margin_prop_to_odds": devig_mpto,
}


def logloss(p: np.ndarray, res: np.ndarray) -> float:
    return float(-np.log(np.clip(p[np.arange(len(p)), res], 1e-12, 1)).mean())


def brier(p: np.ndarray, res: np.ndarray) -> float:
    oh = np.eye(p.shape[1])[res]
    return float(((p - oh) ** 2).sum(axis=1).mean())
