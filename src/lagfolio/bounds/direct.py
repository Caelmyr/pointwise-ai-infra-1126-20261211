"""The deployed comparator treats each pair of counters separately."""

from lagfolio.rules import Reject


def direct_support(run, rows):
    primary, peer = run["primary"], run["peer"]
    evidence = []
    for row in rows:
        start, end = row["from"], row["to"]
        lo, hi = row["band"]
        if (start, end) == (primary, peer):
            evidence.append((lo, hi, row["id"]))
        elif (start, end) == (peer, primary):
            evidence.append((-hi, -lo, row["id"]))
    if not evidence:
        return {"band": None, "state": "unsupported", "proof": []}
    lo = max(interval[0] for interval in evidence)
    hi = min(interval[1] for interval in evidence)
    if lo > hi:
        return {
            "band": None,
            "state": "incompatible",
            "proof": [interval[2] for interval in evidence],
        }
    return {
        "band": [lo, hi],
        "state": "bounded",
        "proof": [interval[2] for interval in evidence],
    }


def residuals(band, correction):
    return [endpoint - correction for endpoint in band]


def radius(band, correction):
    return max(abs(value) for value in residuals(band, correction))


def choose_correction(band, budget):
    correction = (band[0] + band[1]) // 2
    if radius(band, correction) > budget:
        raise Reject("publish-budget", "Witness band is wider than the run budget")
    return correction


def profile_of(rows, clocks):
    result = {clock: {"as_source": 0, "as_peer": 0} for clock in clocks}
    for row in rows:
        result[row["from"]]["as_source"] += 1
        result[row["to"]]["as_peer"] += 1
    return result
