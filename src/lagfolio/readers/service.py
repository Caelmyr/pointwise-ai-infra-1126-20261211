from lagfolio.readers.profile import configuration, connected, consumer, delta
from lagfolio.rules import Reject, integer, slug


class Readers:
    def __init__(self, cabinet):
        self.cabinet = cabinet

    def connect(self, body):
        device = consumer(body)
        name = device["reader"]
        with self.cabinet.session(write=True) as shelf:
            old = shelf.find("readers", name)
            if old and old != device:
                raise Reject("reader-conflict", "Reader is assigned to another station")
            if not old:
                shelf.add("readers", (name,), device)
                shelf.record("reader-connect", name, device)
        return device

    def slide(self, body):
        if not isinstance(body, dict):
            raise Reject("shape", "Card must be an object", 400)
        name = slug(body.get("reader"), "reader")
        run_name = slug(body.get("run"), "run")
        with self.cabinet.session(write=True) as shelf:
            shelf.need("readers", name)
            run = shelf.need("runs", run_name)
            value = configuration(body, run)
            revision = value["revision"]
            old = shelf.find("profiles", name, revision)
            if old is not None:
                if old != value:
                    raise Reject(
                        "reader-revision", "Card revision has different content"
                    )
                return old
            cards = shelf.select("profiles", {"reader": name})
            last = cards[-1]["revision"] if cards else 0
            if revision != last + 1:
                raise Reject(
                    "reader-sequence",
                    "Card revisions must follow the last installed card",
                )
            shelf.add("profiles", (name, revision), value)
            shelf.record(
                "reader-card",
                name,
                {
                    "revision": revision,
                    "stamp": value["stamp"],
                    "guard": value["guard"],
                    "run": run_name,
                },
            )
            return value

    def history(self, reader, after=0):
        name = slug(reader, "reader")
        after = integer(after, "after", 0)
        with self.cabinet.session() as shelf:
            shelf.need("readers", name)
            return {
                "reader": name,
                "cards": [
                    item
                    for item in shelf.select("profiles", {"reader": name})
                    if item["revision"] > after
                ],
            }

    def show(self, reader):
        name = slug(reader, "reader")
        with self.cabinet.session() as shelf:
            device = shelf.need("readers", name)
            return {"device": device, "current": live_card(shelf, name)}

    def difference(self, reader, first, second):
        name = slug(reader, "reader")
        first = integer(first, "first", 1)
        second = integer(second, "second", 1)
        with self.cabinet.session() as shelf:
            previous = shelf.need("profiles", name, first)
            current = shelf.need("profiles", name, second)
        return {
            "reader": name,
            "first": first,
            "second": second,
            "changes": delta(previous, current),
        }

    def card(self, reader, revision):
        with self.cabinet.session() as shelf:
            return card_receipt(shelf, reader, revision)

    def changes(self, reader):
        name = slug(reader, "reader")
        with self.cabinet.session() as shelf:
            shelf.need("readers", name)
            rows = shelf.select("profiles", {"reader": name})
        return {
            "reader": name,
            "changes": [
                {
                    "from": old["revision"],
                    "to": new["revision"],
                    "changes": delta(old, new),
                }
                for old, new in zip(rows, rows[1:])
            ],
        }


def live_card(shelf, reader):
    shelf.need("readers", reader)
    cards = shelf.select("profiles", {"reader": reader})
    if not cards:
        raise Reject("reader-unconfigured", "The reader has no active card")
    return cards[-1]


def card_receipt(shelf, reader, revision):
    card = shelf.need(
        "profiles", slug(reader, "reader"), integer(revision, "revision", 1)
    )
    return dict(card, witness_ids=[row["id"] for row in card["witnesses"]])
