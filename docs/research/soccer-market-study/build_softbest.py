"""Side table for the soccer market study: the best 1X2 price among the NAMED
sportsbooks in each football-data.co.uk file (pre-match and closing), so the
top-down strategy can be tested on prices that a known, mainstream book
actually quoted, instead of the anonymous market maximum (Max), which from
2024/25 is usually a Betfair Exchange price before commission.

Pinnacle (PS) and the Betfair Exchange (BFE) are never part of "soft best":
Pinnacle is the reference and the exchange charges commission.

Usage: .venv/bin/python docs/research/soccer-market-study/build_softbest.py OUT.pkl
"""
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
EXCLUDE = {"PS", "P", "BFE", "Max", "Avg", "BbMx", "BbAv", "FT", "HT"}
GREY = {"1XB"}            # quoted in the files but not a licensed UK/US book


def _read(path):
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(path, encoding=enc, on_bad_lines="skip", engine="python")
        except UnicodeDecodeError:
            continue
    raise RuntimeError(path)


def books_in(cols, closing):
    """Bookmaker prefixes that quote all three 1X2 prices in this file."""
    out = []
    suf = "C" if closing else ""
    for c in cols:
        m = re.fullmatch(r"([A-Z0-9]+?)" + suf + "H", c)
        if not m:
            continue
        b = m.group(1)
        if b in EXCLUDE:
            continue
        # "B365CH" read as a pre-match column would give the fake book "B365C": a
        # pre-match prefix ending in C is real only if the shorter prefix is not a book
        # (VC is a book; B365C is not). A closing book must also exist pre-match
        # ("VCH" is VC's pre-match price, not a closing price of a book called V).
        if not closing and b.endswith("C") and f"{b[:-1]}H" in cols:
            continue
        if closing and f"{b}H" not in cols:
            continue
        if all(f"{b}{suf}{o}" in cols for o in "HDA"):
            out.append(b)
    return sorted(set(out))


def main(out):
    frames, seen = [], {}
    for f in sorted((DATA / "club").glob("*.csv")):
        lg, season = f.stem.split("_")
        if int(season[:2]) > 50 or int(season[:2]) < 12:
            continue
        df = _read(f)
        df.columns = [c.strip() for c in df.columns]
        cols = set(df.columns)
        sub = pd.DataFrame({
            "league": lg,
            "date": pd.to_datetime(df["Date"], format="mixed", dayfirst=True, errors="coerce"),
            "home": df["HomeTeam"].astype(str).str.strip(),
            "away": df["AwayTeam"].astype(str).str.strip(),
        })
        for closing, tag in ((False, "soft"), (True, "softc")):
            bks = [b for b in books_in(cols, closing) if b not in GREY]
            # closing prefixes: a pre-match scan can pick up e.g. "B365C" as a book; drop those
            if not closing:
                bks = [b for b in bks if not (b.endswith("C") and b[:-1] in bks)]
            seen.setdefault((season, tag), set()).update(bks)
            suf = "C" if closing else ""
            for o in "HDA":
                if bks:
                    M = np.column_stack([pd.to_numeric(df[f"{b}{suf}{o}"], errors="coerce").to_numpy(dtype=float)
                                         for b in bks])
                    M = np.where(M > 1.0, M, np.nan)
                    allnan = np.isnan(M).all(1)
                    best = np.where(allnan, np.nan, np.nanmax(np.where(np.isnan(M), -1, M), 1))
                    arg = np.where(allnan, -1, np.nanargmax(np.where(np.isnan(M), -1, M), 1))
                    sub[f"{tag}_{o.lower()}"] = best
                    sub[f"{tag}_{o.lower()}_book"] = np.where(arg >= 0, np.array(bks + [""])[arg], "")
                    if o == "H":
                        sub[f"{tag}_n"] = (~np.isnan(M)).sum(1)
                else:
                    sub[f"{tag}_{o.lower()}"] = np.nan
                    sub[f"{tag}_{o.lower()}_book"] = ""
                    if o == "H":
                        sub[f"{tag}_n"] = 0
        # the grey-market book separately, for the "who quotes the best price" question
        for o in "HDA":
            sub[f"x1_{o.lower()}"] = pd.to_numeric(df[f"1XB{o}"], errors="coerce") if f"1XB{o}" in cols else np.nan
        frames.append(sub)
    s = pd.concat(frames, ignore_index=True).dropna(subset=["date"])
    s = s.drop_duplicates(["league", "date", "home", "away"])
    for (season, tag), b in sorted(seen.items()):
        if tag == "soft":
            print(season, "pre-match named books:", sorted(b), "| closing:", sorted(seen.get((season, "softc"), [])))
    s.to_pickle(out)
    print(f"saved {len(s):,} rows to {out}")


if __name__ == "__main__":
    main(sys.argv[1])
