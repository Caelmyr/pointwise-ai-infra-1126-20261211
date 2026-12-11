from lagfolio.bounds.direct import choose_correction
from lagfolio.editions.envelope import compile_edition, verify, wrapped
from lagfolio.editions.policy import strategy_for_report
from lagfolio.rules import Reject, fields, integer, slug
from lagfolio.runbook.service import seek


class Editions:
    def __init__(self, cabinet, bounds):
        self.cabinet = cabinet
        self.bounds = bounds

    def issue(self, body):
        fields(body, ("run", "edition"), ("mode",))
        run_id = slug(body["run"], "run")
        name = slug(body["edition"], "edition")
        explicit_mode = body.get("mode")
        with self.cabinet.session(write=True) as shelf:
            run, report = self.bounds.current(shelf, run_id)
            if report["state"] == "incompatible":
                raise Reject(
                    "no-model", "Conflicting evidence cannot support a publication"
                )
            selection = None
            if explicit_mode is None:
                decision = strategy_for_report(report, run["budget"])
                if decision["mode"] is None:
                    raise Reject(
                        "no-model",
                        "Conflicting evidence cannot support a publication",
                    )
                mode = decision["mode"]
                selection = {"auto": True, **decision}
            else:
                mode = explicit_mode
                if mode not in ("pair", "local"):
                    raise Reject("edition-mode", "Mode must be pair or local", 400)
                selection = {"auto": False, "requested": mode}

            if mode == "pair":
                if report["band"] is None:
                    raise Reject("no-band", "The two clocks have no bounded difference")
                correction = choose_correction(report["band"], run["budget"])
                selection["correction"] = correction
            else:
                correction = None
            value = wrapped(compile_edition(run, report, name, mode, correction))
            return install(shelf, value, note={"strategy": selection})

    def attach(self, body):
        fields(body, ("run", "ticket"))
        with self.cabinet.session(write=True) as shelf:
            run = shelf.need("runs", slug(body["run"], "run"))
            value = verify(body["ticket"], run)
            seal = shelf.find("seals", run["run"])
            if seal and seal["evidence"] != value["evidence"]:
                raise Reject(
                    "edition-evidence",
                    "Imported evidence disagrees with the local seal",
                )
            return install(shelf, value)

    def strategy(self, run):
        run_id = slug(run, "run")
        with self.cabinet.session() as shelf:
            manifest, report = self.bounds.current(shelf, run_id)
            active = shelf.lookup("editions", {"run": run_id})
            events = shelf.events(0, 20, run_id)
        return {
            "run": run_id,
            "budget": manifest["budget"],
            "primary": manifest["primary"],
            "peer": manifest["peer"],
            "report": {
                "state": report["state"],
                "band": report["band"],
                "proof": report["proof"],
                "bounds": report.get("bounds"),
                "evidence": report["evidence"],
            },
            "recommendation": strategy_for_report(report, manifest["budget"]),
            "active": active,
            "latest_events": events[-5:],
        }

    def show(self, name):
        with self.cabinet.session() as shelf:
            return shelf.need("editions", slug(name, "edition"))

    def active(self, run):
        with self.cabinet.session() as shelf:
            shelf.need("runs", slug(run, "run"))
            return {"run": run, "active": shelf.lookup("editions", {"run": run})}

    def footprint(self, name):
        name = slug(name, "edition")
        with self.cabinet.session() as shelf:
            edition = shelf.need("editions", name)
            run = shelf.need("runs", edition["run"])
            required = set(edition["tracks"])
            visible = [
                frame["tick"]
                for frame in run["frames"]
                if frame["tick"] >= edition["floor"]
                and required <= frame["tracks"].keys()
            ]
            old = shelf.select("receipts", {"edition": name})
            issued = {row["receipt"]["tick"] for row in old}
            return {
                "edition": name,
                "mode": edition["mode"],
                "floor": edition["floor"],
                "stamp": edition["stamp"],
                "ticks": visible,
                "pending": [tick for tick in visible if tick not in issued],
            }

    def coordinates(self, name, tick):
        edition_id = slug(name, "edition")
        tick = integer(tick, "tick", 0)
        with self.cabinet.session() as shelf:
            edition = shelf.need("editions", edition_id)
            run = shelf.need("runs", edition["run"])
            frame = seek(run, tick)
        tracks = {}
        if tick >= edition["floor"]:
            for clock in edition["tracks"]:
                if clock in frame["tracks"]:
                    correction = 0 if clock == run["primary"] else edition["correction"]
                    tracks[clock] = frame["tracks"][clock]["counter"] - correction
        return {
            "edition": name,
            "tick": tick,
            "coordinates": tracks,
            "complete": len(tracks) == len(edition["tracks"]),
        }


def install(shelf, value, note=None):
    name, run = value["edition"], value["run"]
    previous = shelf.find("editions", name)
    if previous is not None:
        if previous != value:
            raise Reject(
                "edition-conflict", "Edition ID already names different coordinates"
            )
        return previous
    if shelf.lookup("editions", {"run": run}) is not None:
        raise Reject("one-edition", "This run already has a published edition")
    shelf.add("editions", (name,), value, run=run)
    detail = {"edition": name, "stamp": value["stamp"], "mode": value["mode"]}
    if note:
        detail.update(note)
    shelf.record("edition", run, detail)
    return value
