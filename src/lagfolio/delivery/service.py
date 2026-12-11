from lagfolio.delivery.frame import index, materialize, order
from lagfolio.readers.guard import evaluate_card
from lagfolio.readers.service import connected, live_card
from lagfolio.rules import Reject, integer, slug
from lagfolio.runbook.service import seek


def card_guard_accept(shelf, run, edition, card):
    """Default acceptance checkpoint: the live card must support the edition."""
    return evaluate_card(run, edition, card)


class Delivery:
    def __init__(self, cabinet, accept=card_guard_accept):
        self.cabinet = cabinet
        self.accept = accept

    def collect(self, body):
        request = order(body)
        try:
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
                        "card_revision": card["revision"],
                        "guard": card["guard"],
                        "mode": edition["mode"],
                    },
                )
                return receipt
        except Reject as error:
            # The business transaction rolled back, so no receipt exists.
            # Keep a durable, queryable rejection reason without creating any
            # collection record for the refused/missing/untreated slice.
            self._record_rejection(request, error)
            raise

    def _record_rejection(self, request, error):
        try:
            with self.cabinet.session(write=True) as shelf:
                detail = {
                    "request": request["request"],
                    "reader": request["reader"],
                    "tick": request["tick"],
                    "code": error.code,
                    "message": str(error),
                }
                if error.detail is not None:
                    detail["detail"] = error.detail
                shelf.record("slice-reject", request["edition"], detail)
        except Exception:
            # Logging must never replace the authoritative rejection.
            pass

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
            rejections = shelf.events(0, 100, name)
        rejects = [
            event["detail"]
            for event in rejections
            if event["kind"] == "slice-reject" and event["detail"].get("tick") == tick
        ]
        return {
            "edition": name,
            "tick": tick,
            "receipt": row["receipt"] if row else None,
            "rejections": rejects,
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
