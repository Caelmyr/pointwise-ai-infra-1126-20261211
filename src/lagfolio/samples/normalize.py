from lagfolio.rules import Reject, fields, listing, slug, span, stamp


def readings(rows, clocks=None):
    by_identity = {}
    for row in listing(rows, "observations"):
        fields(row, ("id", "from", "to", "band"))
        identifier = slug(row["id"], "observation")
        start = slug(row["from"], "from clock")
        end = slug(row["to"], "to clock")
        band = span(row["band"], "band")
        if start == end or (clocks is not None and not {start, end} <= set(clocks)):
            raise Reject(
                "observation-clock",
                "Clock comparison must use different registered endpoints",
                400,
            )
        fact = {"id": identifier, "from": start, "to": end, "band": band}
        if identifier in by_identity and by_identity[identifier] != fact:
            raise Reject("observation-conflict", "One witness has conflicting readings")
        by_identity[identifier] = fact
    return [by_identity[key] for key in sorted(by_identity)]


def freeze(run, observations):
    return {
        "run": run,
        "count": len(observations),
        "evidence": stamp({"run": run, "observations": observations}),
    }


def comparison_groups(observations):
    groups = {}
    for row in observations:
        pair = (row["from"], row["to"])
        groups.setdefault(pair, []).append(row["id"])
    return [
        {"from": start, "to": end, "witnesses": witnesses}
        for (start, end), witnesses in sorted(groups.items())
    ]
