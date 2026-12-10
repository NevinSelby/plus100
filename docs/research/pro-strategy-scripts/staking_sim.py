"""Staking arithmetic and simulation: break-even rates, value of price, sample sizes, Kelly fractions.

Everything here is arithmetic or Monte Carlo on stated assumptions; nothing is historical data.
"""
import numpy as np

rng = np.random.default_rng(20261209)


def dec(american: float) -> float:
    return 1 + (american / 100 if american > 0 else 100 / -american)


print("=== 1. BREAK-EVEN WIN RATE BY PRICE ===")
for a in (-120, -115, -110, -108, -105, -102, 100, 105, 110):
    d = dec(a)
    print(f"  {a:+5d} (decimal {d:.3f}): break-even {100/d:.2f}%   return of a 55% bettor {100*(0.55*d-1):+.2f}%   of a 53% bettor {100*(0.53*d-1):+.2f}%")

print("\n=== 2. WHAT A FEW CENTS ARE WORTH (return on turnover at a fixed win rate) ===")
for p in (0.50, 0.52, 0.53, 0.54, 0.55):
    print(f"  win rate {p*100:.0f}%: " + "  ".join(f"{a:+d}: {100*(p*dec(a)-1):+.2f}%" for a in (-110, -105, 100)))
print("  two-way hold: -110/-110 = %.2f%%, -105/-105 = %.2f%%, -108/-108 = %.2f%%, -115/-115 = %.2f%%, -120/-120 = %.2f%%" % tuple(
    100 * (1 - 1 / (2 / dec(a))) for a in (-110, -105, -108, -115, -120)))

print("\n=== 3. BETS NEEDED TO TELL SKILL FROM LUCK (two standard errors, one-sided ~97.7%) ===")
print("  from results, flat stakes at -110 (sd per bet ~0.95 units):")
for edge in (0.01, 0.02, 0.03, 0.05, 0.10):
    d = dec(-110)
    p = (1 + edge) / d
    sd = d * np.sqrt(p * (1 - p))
    print(f"    true return {edge*100:4.1f}% (win rate {p*100:.1f}%): {int(np.ceil((2*sd/edge)**2)):>7,} bets")
print("  from closing line value (sd of CLV per bet measured on soccer here: 0.075 near even money, 0.098 all prices; Buchdahl quotes ~0.1):")
for clv in (0.01, 0.02, 0.03, 0.05):
    for sd in (0.075, 0.10):
        print(f"    mean CLV {clv*100:.0f}%, sd {sd}: {int(np.ceil((2*sd/clv)**2)):>5,} bets", end="")
    print()

print("\n=== 4. KELLY FRACTIONS: growth, drawdown, ruin (Monte Carlo) ===")


def sim(p_true, p_believed, american, frac, n_bets=1000, n_paths=10000, flat=None):
    d = dec(american)
    b = d - 1
    f_full = max(0.0, (p_believed * b - (1 - p_believed)) / b)
    f = f_full * frac if flat is None else flat
    wins = rng.random((n_paths, n_bets)) < p_true
    if flat is None:
        growth = np.where(wins, 1 + f * b, 1 - f)
        bank = np.cumprod(growth, axis=1)
    else:                                   # flat stake = fixed share of the STARTING bankroll
        steps = np.where(wins, f * b, -f)
        bank = 1 + np.cumsum(steps, axis=1)
        bank = np.where(np.minimum.accumulate(bank, axis=1) <= 0, 0.0, bank)
    peak = np.maximum.accumulate(np.maximum(bank, 1e-12), axis=1)
    dd = 1 - bank / peak
    maxdd = dd.max(axis=1)
    end = bank[:, -1]
    return dict(stake=f, median=np.median(end), p10=np.quantile(end, 0.10), p_loss=(end < 1).mean(),
                p_half=(bank.min(axis=1) <= 0.5).mean(), dd_med=np.median(maxdd), dd_p90=np.quantile(maxdd, 0.9))


def table(title, p_true, p_bel, american):
    d = dec(american)
    print(f"\n  {title}: price {american:+d}, true win rate {p_true*100:.1f}% (true edge {100*(p_true*d-1):+.2f}%), "
          f"believed win rate {p_bel*100:.1f}% (believed edge {100*(p_bel*d-1):+.2f}%), 1,000 bets, 10,000 paths")
    print("    staking            stake%   median end   10th pct   P(end<start)   P(ever -50%)   median max drawdown   90th pct max drawdown")
    for lab, frac, flat in (("full Kelly", 1.0, None), ("half Kelly", 0.5, None), ("quarter Kelly", 0.25, None),
                            ("flat 1% of start", None, 0.01), ("flat 2% of start", None, 0.02)):
        r = sim(p_true, p_bel, american, frac or 0, flat=flat)
        print(f"    {lab:17s} {100*r['stake']:6.2f}   {r['median']:10.2f}x   {r['p10']:7.2f}x   {100*r['p_loss']:10.1f}%   {100*r['p_half']:10.1f}%   "
              f"{100*r['dd_med']:14.1f}%   {100*r['dd_p90']:16.1f}%")


table("A. edge known exactly", 0.55, 0.55, -110)
table("B. small real edge, known exactly", 0.535, 0.535, -110)
table("C. edge overestimated (believes 5%, truth 2%)", 0.5343, 0.55, -110)
table("D. no real edge but believes 5%", 0.5238, 0.55, -110)
table("E. plus-money bet, edge known (+150, true 42%)", 0.42, 0.42, 150)

print("\n=== 5. GROWTH RATE BY KELLY FRACTION (exact, two-outcome bet) ===")
p, d = 0.55, dec(-110)
b = d - 1
f_star = (p * b - (1 - p)) / b
g = lambda f: p * np.log(1 + f * b) + (1 - p) * np.log(1 - f)
for c in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0):
    print(f"  {c:4.2f} x Kelly: growth per bet {100*g(c*f_star):+.4f}%  = {100*g(c*f_star)/g(f_star):5.1f}% of full-Kelly growth")

print("\n=== 6. LOSING STREAKS ARE NORMAL ===")
for p in (0.55, 0.50, 0.40, 0.30):
    n = 1000
    w = rng.random((5000, n)) < p
    longest = np.zeros(5000, int)
    cur = np.zeros(5000, int)
    for j in range(n):
        cur = np.where(w[:, j], 0, cur + 1)
        longest = np.maximum(longest, cur)
    print(f"  win rate {p*100:.0f}%: median longest losing run in 1,000 bets = {int(np.median(longest))}, 90th pct = {int(np.quantile(longest, 0.9))}")

print("\n=== 7. A WINNING BETTOR'S SEASON: P(losing) for a real edge, flat stakes at -110 ===")
for edge in (0.02, 0.03, 0.05):
    d = dec(-110)
    p = (1 + edge) / d
    for n in (100, 250, 500, 1000, 2500):
        w = rng.binomial(n, p, 200000)
        prof = w * (d - 1) - (n - w)
        print(f"  true return {edge*100:.0f}%, {n:>5} bets: P(net loss) = {100*(prof<0).mean():4.1f}%", end="")
    print()
