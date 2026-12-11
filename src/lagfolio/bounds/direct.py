"""Clock difference bounds and fixed-integer correction selection."""

from lagfolio.bounds.graph import solve
from lagfolio.rules import Reject


def direct_support(run, rows):
    """Backwards-compatible estimator entry point.

    The name is historical: the deployed estimator now explains *all* sealed
    observations at once as a difference-constraint graph, so a comparison
    chained through auxiliary clocks tightens (or fails to tighten) the
    published pair exactly as the identities of the endpoints dictate.
    """
    return solve(run, rows)


def residuals(band, correction):
    return [endpoint - correction for endpoint in band]


def radius(band, correction):
    return max(abs(value) for value in residuals(band, correction))


def usable_corrections(band, budget):
    """All fixed integer corrections whose worst-case residual is in budget.

    For every possible true difference ``d`` in the closed proven band the
    corrected absolute residual ``|d - c|`` must be at most ``budget``.  This
    is the integer interval ``[hi - budget, lo + budget]``.
    """
    lo, hi = band
    first = hi - budget
    last = lo + budget
    if first > last:
        return None
    return list(range(first, last + 1))


def choose_correction(band, budget):
    options = usable_corrections(band, budget)
    if options is None:
        raise Reject(
            "publish-budget",
            "Witness band is wider than the run budget; no fixed correction "
            "keeps every possible difference inside the budget",
        )
    # Deterministic center choice: the floor of the integer midpoint minimizes
    # the worst-case residual and always belongs to the usable set.
    correction = (band[0] + band[1]) // 2
    if radius(band, correction) > budget:  # defensive
        raise Reject("publish-budget", "Witness band is wider than the run budget")
    return correction


def profile_of(rows, clocks):
    result = {clock: {"as_source": 0, "as_peer": 0} for clock in clocks}
    for row in rows:
        result[row["from"]]["as_source"] += 1
        result[row["to"]]["as_peer"] += 1
    return result
