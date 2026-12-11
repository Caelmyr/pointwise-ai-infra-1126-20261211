from lagfolio.rules import Reject, fields, integer, slug, stamp
from lagfolio.samples.service import readings


def consumer(body):
    fields(body, ("reader", "station"))
    return {name: slug(body[name], name) for name in ("reader", "station")}


def configuration(body, run):
    fields(body, ("reader", "revision", "run", "guard", "socket"), ("witnesses",))
    scope = {name: slug(body[name], name) for name in ("reader", "run", "socket")}
    data = dict(
        scope,
        revision=integer(body["revision"], "revision", 1),
        guard=integer(body["guard"], "guard", 0, 10000),
        witnesses=readings(body.get("witnesses", []), run["clocks"]),
    )
    return dict(data, stamp=stamp(data))


def connected(edition, live):
    if edition["run"] != live["run"]:
        raise Reject(
            "reader-run", "The current reader card is configured for another run"
        )
    return live


def delta(first, second):
    if first["reader"] != second["reader"]:
        raise Reject("reader-diff", "Cannot compare cards from different readers")
    changes = []
    for field in ("run", "socket", "guard", "witnesses"):
        if first[field] != second[field]:
            changes.append(
                {"field": field, "first": first[field], "second": second[field]}
            )
    return changes
