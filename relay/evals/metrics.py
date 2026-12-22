"""Calculate reproducible reliability estimates and nearest-rank latency percentiles."""

from collections.abc import Sequence
from fractions import Fraction
from math import ceil, comb


def pass_power(successes: int, trials: int, k: int) -> Fraction:
    """Estimate all-k success without conflating it with at-least-one pass@k."""
    if any(type(value) is not int for value in (successes, trials, k)):
        raise ValueError("Successes, trials and k must be integers")
    if not 0 <= successes <= trials or not 1 <= k <= trials:
        raise ValueError("Require 0 <= successes <= trials and 1 <= k <= trials")
    return Fraction(0) if successes < k else Fraction(comb(successes, k), comb(trials, k))


def percentile(values: Sequence[int], probability: Fraction) -> int | None:
    """Use nearest rank, returning no estimate for an empty sample."""
    if not 0 < probability <= 1 or any(type(value) is not int or value < 0 for value in values):
        raise ValueError("Invalid percentile probability or duration sample")
    return sorted(values)[ceil(probability * len(values)) - 1] if values else None
