"""Reference-free sufficient condition for non-worsening official QUALITY.

This is an optimizer acceptance proof, not an alternative grading function.
Actual grades are still calculated by the unmodified Intel evaluator.
Both candidates must already be hard-feasible. Additional solve time is excluded
from this quality bound and remains fully counted by the official outer timer.
"""
import math

from iccad2026_evaluate import ALPHA, BETA


def uncapped_quality_ratio_bound(candidate, baseline):
    """Upper bound before the feasible cost cap, for ANY nonnegative references.

    If each physical quality metric grows by at most r>=1, its positive relative
    gap satisfies g' <= r*g + (r-1). Therefore Q' <= max(r,1+2*alpha*(r-1))*Q,
    because Q>=1. Multiplying by exp(beta*(V'-V)) gives the bound below.
    Intel uses alpha=.5, so the quality multiplier is simply r.
    """
    if len(candidate) != 3 or len(baseline) != 3:
        return math.inf
    if not all(math.isfinite(float(x)) and x >= 0 for x in (*candidate, *baseline)):
        return math.inf
    if baseline[1] <= 0 or candidate[1] <= 0:
        return math.inf
    growth = 1.
    for new, old in zip(candidate[:2], baseline[:2]):
        if old == 0:
            if new > 0:
                return math.inf
        else:
            growth = max(growth, float(new / old))
    multiplier = max(growth, 1 + 2 * ALPHA * (growth - 1))
    exponent = BETA * (candidate[2] - baseline[2])
    return math.inf if exponent > 700 else multiplier * math.exp(exponent)


def certified_quality_improvement(candidate, baseline):
    bound = uncapped_quality_ratio_bound(candidate, baseline)
    if bound < 1 - 1e-9:
        return True
    # A physical Pareto improvement may tie the clipped official relative gaps.
    return (math.isfinite(bound) and all(a <= b for a, b in zip(candidate, baseline))
            and any(a < b for a, b in zip(candidate, baseline)))
