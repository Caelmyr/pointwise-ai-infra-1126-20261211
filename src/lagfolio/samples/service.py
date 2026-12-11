from lagfolio.rules import Reject, fields, slug, stamp
from lagfolio.samples.normalize import comparison_groups, freeze, readings


class Samples:
    def __init__(self, cabinet):
        self.cabinet = cabinet

    def upload(self, body):
        fields(body, ("run", "packet", "observations"))
        run = slug(body["run"], "run")
        name = slug(body["packet"], "packet")
        with self.cabinet.session(write=True) as shelf:
            manifest = shelf.need("runs", run)
            rows = readings(body["observations"], manifest["clocks"])
            identity = stamp(rows)
            old = shelf.find("packets", run, name)
            if old:
                if old["stamp"] != identity:
                    raise Reject(
                        "packet-conflict", "Packet name has a different witness list"
                    )
                return old
            if shelf.find("seals", run):
                raise Reject("sealed", "Run evidence has already been sealed")
            accepted = 0
            for row in rows:
                old = shelf.find("observations", run, row["id"])
                if old is not None and old != row:
                    raise Reject(
                        "observation-conflict", "Witness conflicts with a prior packet"
                    )
                if old is None:
                    shelf.add("observations", (run, row["id"]), row)
                    accepted += 1
            ticket = {
                "run": run,
                "packet": name,
                "stamp": identity,
                "submitted": len(rows),
                "added": accepted,
            }
            shelf.add("packets", (run, name), ticket)
            shelf.record("packet", run, ticket)
            return ticket

    def seal(self, body):
        fields(body, ("run",))
        run = slug(body["run"], "run")
        with self.cabinet.session(write=True) as shelf:
            shelf.need("runs", run)
            current = shelf.find("seals", run)
            if current:
                return current
            rows = shelf.select("observations", {"run": run})
            if not rows:
                raise Reject("no-evidence", "There are no observations to seal")
            ticket = freeze(run, rows)
            shelf.add("seals", (run,), ticket)
            shelf.record("sealed", run, ticket)
            return ticket

    def detail(self, run):
        with self.cabinet.session() as shelf:
            shelf.need("runs", slug(run, "run"))
            rows = shelf.select("observations", {"run": run})
            return {
                "run": run,
                "seal": shelf.find("seals", run),
                "groups": comparison_groups(rows),
                "observations": rows,
            }

    def packet(self, run, packet):
        with self.cabinet.session() as shelf:
            return shelf.need("packets", slug(run, "run"), slug(packet, "packet"))

    def ledger(self, run):
        name = slug(run, "run")
        with self.cabinet.session() as shelf:
            shelf.need("runs", name)
            items = shelf.select("packets", {"run": name})
            return {
                "run": name,
                "packets": items,
                "unique": sum(item["added"] for item in items),
                "duplicate_transmissions": sum(
                    item["submitted"] - item["added"] for item in items
                ),
                "sealed": bool(shelf.find("seals", name)),
            }

    def witness(self, run, name):
        with self.cabinet.session() as shelf:
            return shelf.need("observations", slug(run, "run"), slug(name, "witness"))

    def pair_witnesses(self, run, start, end):
        name = slug(run, "run")
        start = slug(start, "start")
        end = slug(end, "end")
        with self.cabinet.session() as shelf:
            record = shelf.need("runs", name)
            if start == end or {start, end} - set(record["clocks"]):
                raise Reject(
                    "observation-clock", "Probe two distinct registered clocks", 400
                )
            rows = shelf.select("observations", {"run": name})
            matched = []
            for row in rows:
                if {row["from"], row["to"]} == {start, end}:
                    if row["from"] != start:
                        lo, hi = row["band"]
                        row = dict(
                            row, **{"from": start, "to": end, "band": [-hi, -lo]}
                        )
                    matched.append(row)
            return {
                "run": name,
                "from": start,
                "to": end,
                "count": len(matched),
                "witnesses": matched,
            }
