from lagfolio.rules import Reject, fields, integer, slug, stamp


def order(body):
    fields(body, ("edition", "reader", "request", "tick"))
    labels = {name: slug(body[name], name) for name in ("edition", "reader", "request")}
    return dict(labels, tick=integer(body["tick"], "tick", 0))


def materialize(frame, edition, card, support=None):
    if frame["tick"] < edition["floor"]:
        raise Reject(
            "watermark", "Edition does not include the primary-only leading segment"
        )
    points = []
    for index, clock in enumerate(edition["tracks"]):
        value = frame["tracks"].get(clock)
        if value is None:
            raise Reject(
                "missing-track", "The stored frame is missing a required trace"
            )
        correction = edition["correction"] if index else 0
        points.append(
            dict(
                clock=clock,
                raw=value["counter"],
                aligned=value["counter"] - correction,
                trace=value["trace"],
            )
        )
    receipt = {
        "edition": edition["edition"],
        "edition_stamp": edition["stamp"],
        "reader": card["reader"],
        "card_revision": card["revision"],
        "card_stamp": card["stamp"],
        "guard": card["guard"],
        "tick": frame["tick"],
        "tracks": points,
        "correction": edition["correction"],
        "support": support,
    }
    return dict(receipt, payload_stamp=stamp(receipt))


def no_reader_guard(shelf, run, edition, card):
    return edition["band"]


def index(receipts):
    sections = {}
    for receipt in receipts:
        revision = receipt["card_revision"]
        by_reader = sections.setdefault(receipt["reader"], {})
        by_reader.setdefault(revision, []).append(receipt["tick"])
    return [
        {"reader": reader, "revision": revision, "ticks": sorted(ticks)}
        for reader, revisions in sorted(sections.items())
        for revision, ticks in sorted(revisions.items())
    ]
