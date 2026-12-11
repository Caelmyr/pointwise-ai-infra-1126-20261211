from lagfolio.bounds.service import Bounds
from lagfolio.cabinet.storage import Cabinet
from lagfolio.delivery.service import Delivery
from lagfolio.editions.service import Editions
from lagfolio.readers.service import Readers
from lagfolio.rules import Reject, fields
from lagfolio.runbook.service import Runbook
from lagfolio.samples.service import Samples

POST = {
    "open": ("runbook", "open"),
    "upload": ("samples", "upload"),
    "seal": ("samples", "seal"),
    "issue": ("editions", "issue"),
    "attach": ("editions", "attach"),
    "connect": ("readers", "connect"),
    "slide": ("readers", "slide"),
    "collect": ("delivery", "collect"),
}
GET = {
    "run": ("runbook", "describe", ("run",), ()),
    "timeline": ("runbook", "timeline", ("run",), ("after", "limit")),
    "upload-ledger": ("samples", "ledger", ("run",), ()),
    "witness": ("samples", "witness", ("run", "name"), ()),
    "review": ("bounds", "review", ("run",), ()),
    "footprint": ("editions", "footprint", ("name",), ()),
    "reader-card": ("readers", "card", ("reader", "revision"), ()),
    "preview": ("delivery", "preview", ("edition", "reader", "tick"), ()),
    "frame": ("runbook", "frame", ("run", "tick"), ()),
    "coverage": ("runbook", "coverage", ("run",), ()),
    "samples": ("samples", "detail", ("run",), ()),
    "packet": ("samples", "packet", ("run", "packet"), ()),
    "report": ("bounds", "report", ("run",), ()),
    "compare": ("bounds", "compare", ("first", "second"), ()),
    "support": ("bounds", "support", ("run",), ()),
    "deviation": ("bounds", "deviation", ("run", "correction"), ()),
    "edition": ("editions", "show", ("name",), ()),
    "strategy": ("editions", "strategy", ("run",), ()),
    "active": ("editions", "active", ("run",), ()),
    "reader": ("readers", "show", ("reader",), ()),
    "reader-history": ("readers", "history", ("reader",), ("after",)),
    "reader-diff": ("readers", "difference", ("reader", "first", "second"), ()),
    "collected": ("delivery", "collected", ("edition",), ("after", "limit")),
    "status": ("delivery", "status", ("edition", "tick"), ()),
    "receipt": ("cabinet", "read_receipt", ("request",), ()),
    "events": ("cabinet", "event_page", (), ("after", "limit", "subject")),
    "pair-witnesses": ("samples", "pair_witnesses", ("run", "start", "end"), ()),
    "sensitivity": ("bounds", "sensitivity", ("run",), ()),
    "frozen-coordinates": ("editions", "coordinates", ("name", "tick"), ()),
    "card-history": ("readers", "changes", ("reader",), ()),
    "inventory": ("cabinet", "inventory", (), ()),
}


def numeric(action, key):
    return (
        key in ("tick", "correction", "after", "limit", "revision")
        or action == "reader-diff"
        and key in ("first", "second")
    )


def query(action, values):
    checked = dict(values)
    for key, value in checked.items():
        if numeric(action, key):
            if len(value) > 12:
                raise Reject("query", f"Invalid {key}", 400)
            try:
                checked[key] = int(value)
            except ValueError:
                raise Reject("query", f"Invalid {key}", 400) from None
    return checked


class Desk:
    def __init__(self, path, bounds_options=None, delivery_options=None):
        self.cabinet = Cabinet(path)
        self.runbook = Runbook(self.cabinet)
        self.samples = Samples(self.cabinet)
        self.bounds = Bounds(self.cabinet, **(bounds_options or {}))
        self.editions = Editions(self.cabinet, self.bounds)
        self.readers = Readers(self.cabinet)
        self.delivery = Delivery(self.cabinet, **(delivery_options or {}))

    def call(self, action, args):
        if action in POST:
            module, method = POST[action]
            return getattr(getattr(self, module), method)(args)
        if action in GET:
            module, method, required, optional = GET[action]
            fields(args, required, optional)
            return getattr(getattr(self, module), method)(**args)
        raise Reject("operation", "Unknown workstation operation", 404)
