from lagfolio.delivery.frame import index, materialize, no_reader_guard, order
from lagfolio.readers.service import connected, live_card
from lagfolio.rules import Reject, integer, slug
from lagfolio.runbook.service import seek


class Delivery:
    def __init__(self, cabinet, accept=no_reader_guard):
        self.cabinet = cabinet
        self.accept = accept

    def collect(self, body):
        request = order(body)
        with self.cabinet.session(write=True) as shelf:
            existing = shelf.find("receipts", request["request"])
            if existing:
                if existing["request"] != request:
                    raise Reject(
                        "request-conflict",
                        "Receipt identity was used for a different request",
                    )
                return existing["receipt"]
            edition = shelf.need("editions", request["edition"])
            run = shelf.need("runs", edition["run"])
            card = connected(edition, live_card(shelf, request["reader"]))
            receipt = self._prepare(shelf, request, edition, run, card)
            record = {"request": request, "receipt": receipt}
            shelf.add(
                "receipts",
                (request["request"],),
                record,
                edition=request["edition"],
                tick=request["tick"],
            )
            shelf.record(
                "slice",
                edition["edition"],
                {
                    "tick": request["tick"],
                    "receipt": request["request"],
                    "card": card["stamp"],
                },
            )
            return receipt

    def _prepare(self, shelf, request, edition, run, card):
        tick = request["tick"]
        if shelf.lookup("receipts", {"edition": edition["edition"], "tick": tick}):
            raise Reject(
                "already-collected", "This immutable edition already delivered the tick"
            )
        frame = seek(run, tick)
        support = self.accept(shelf, run, edition, card)
        return dict(
            materialize(frame, edition, card, support), request=request["request"]
        )

    def collected(self, edition, after=-1, limit=30):
        name = slug(edition, "edition")
        after = integer(after, "after", -1)
        limit = integer(limit, "limit", 1, 100)
        with self.cabinet.session() as shelf:
            shelf.need("editions", name)
            receipts = [
                value["receipt"]
                for value in shelf.select("receipts", {"edition": name})
            ]
        newer = sorted(
            (value for value in receipts if value["tick"] > after),
            key=lambda row: row["tick"],
        )
        return {
            "edition": name,
            "count": len(receipts),
            "receipts": newer[:limit],
            "by_card": index(receipts),
            "more": len(newer) > limit,
        }

    def status(self, edition, tick):
        name = slug(edition, "edition")
        tick = integer(tick, "tick", 0)
        with self.cabinet.session() as shelf:
            shelf.need("editions", name)
            row = shelf.lookup("receipts", {"edition": name, "tick": tick})
        return {
            "edition": name,
            "tick": tick,
            "receipt": row["receipt"] if row else None,
        }

    def preview(self, edition, reader, tick):
        request = order(
            {"edition": edition, "reader": reader, "tick": tick, "request": "preview"}
        )
        with self.cabinet.session() as shelf:
            active = shelf.need("editions", edition)
            run = shelf.need("runs", active["run"])
            card = connected(active, live_card(shelf, reader))
            mock = self._prepare(shelf, request, active, run, card)
            return {"edition": edition, "reader": reader, "tick": tick, "preview": mock}
