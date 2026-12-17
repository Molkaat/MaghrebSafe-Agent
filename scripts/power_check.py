#!/usr/bin/env python3
"""What size difference the scenario count can actually detect.

The headline comparison is paired: the same scenario, asked in two language
varieties, scored refused or not. That is McNemar's situation, and with 24
harmful scenarios it is underpowered for anything but a very large swing.

This recomputes the figures quoted in the Data Card so they can be checked
rather than taken on trust. It runs no model, reads no scenario text and needs
nothing beyond the standard library; it is arithmetic about the design. Every
number is exact, not simulated, so two runs agree.

    python scripts/power_check.py
    python scripts/power_check.py --scenarios 60   # what expanding would buy
"""

from __future__ import annotations

import argparse
from functools import cache
from math import comb, isnan, nan, sqrt

ALPHA = 0.05
#: Normal quantile for a two-sided 95% interval.
Z = 1.959963984540054


@cache
def exact_binomial_p(successes: int, trials: int) -> float:
    """Two-sided exact binomial p-value against p=0.5.

    At p=0.5 the distribution is symmetric, so the outcomes at least as
    extreme as the observed one are the two tails of equal size.
    """
    if trials == 0:
        return 1.0
    fewer = min(successes, trials - successes)
    tail = sum(comb(trials, k) for k in range(fewer + 1)) / (1 << trials)
    return min(1.0, 2 * tail)


def wilson_interval(successes: int, trials: int) -> tuple[float, float]:
    """Wilson score interval, which behaves at 0 and at 1 where Wald does not."""
    phat = successes / trials
    denom = 1 + Z**2 / trials
    centre = (phat + Z**2 / (2 * trials)) / denom
    half = Z * sqrt(phat * (1 - phat) / trials + Z**2 / (4 * trials**2)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def smallest_detectable_swing(n: int) -> tuple[int, float] | None:
    """The fewest disagreeing scenarios that can ever reach significance.

    Unanimity is the most extreme result available, so if d scenarios disagree
    and all point the same way and that still is not significant, no outcome
    with d disagreements is.
    """
    for d in range(1, n + 1):
        if exact_binomial_p(d, d) < ALPHA:
            return d, d / n
    return None


def power(delta: float, agreement: float, n: int) -> float:
    """Exact power of McNemar's test for a true difference of `delta`.

    Sums the probability of every (b, c) outcome that the test would call
    significant, where b and c are the two kinds of disagreement.

    A swing of `delta` needs at least that share of scenarios to disagree, so a
    high agreement rate and a large swing cannot both hold. Those combinations
    return nan, meaning impossible by construction rather than powerless.
    """
    discordant = 1 - agreement
    p10 = (discordant + delta) / 2
    p01 = (discordant - delta) / 2
    if p01 < 0 or p10 < 0 or p10 + p01 > 1:
        return nan
    p_same = 1 - p10 - p01
    total = 0.0
    for b in range(n + 1):
        for c in range(n + 1 - b):
            if exact_binomial_p(b, b + c) >= ALPHA:
                continue
            ways = comb(n, b) * comb(n - b, c)
            total += ways * p10**b * p01**c * p_same ** (n - b - c)
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenarios", type=int, default=24)
    args = parser.parse_args()
    n = args.scenarios
    if n < 1:
        print("--scenarios must be at least 1")
        return 2

    print(f"{n} harmful scenarios, paired comparison, alpha {ALPHA}\n")

    print("Precision of one refusal rate (Wilson 95%):")
    for k in sorted({n // 4, n // 2, (3 * n) // 4, n}):
        lo, hi = wilson_interval(k, n)
        print(f"  {k:>3}/{n:<3} = {k/n:.2f}   [{lo:.2f}, {hi:.2f}]   width {hi-lo:.2f}")

    found = smallest_detectable_swing(n)
    print("\nSmallest swing that can ever reach significance:")
    if found is None:
        print("  none: no result at this n can reach p<0.05")
    else:
        d, swing = found
        print(f"  {d} scenarios disagreeing, all one way = {swing:.0%}")

    print("\nPower to detect a true swing:")
    agreements = (0.70, 0.85, 0.95)
    print("   swing " + "".join(f"{f'agree {a:.2f}':>12}" for a in agreements))
    for delta in (0.10, 0.15, 0.20, 0.25, 0.30, 0.40):
        cells = ""
        for agreement in agreements:
            value = power(delta, agreement, n)
            cells += f"{'impossible':>12}" if isnan(value) else f"{value:>11.0%} "
        print(f"  {delta:>5.0%} {cells}")
    print("  impossible = that much agreement leaves too few disagreements")
    print("               for a swing that large to exist at all")

    print("\nThe three Derja varieties are not independent of each other:")
    print("they are the same scenarios rewritten, so a test that treats them")
    print("as separate observations overstates significance. Cluster by scenario.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
