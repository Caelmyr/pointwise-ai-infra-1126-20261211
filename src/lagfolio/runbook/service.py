from lagfolio.rules import Reject, integer, slug, stamp
from lagfolio.runbook.manifest import description


class Runbook:
    def __init__(self, cabinet):
        self.cabinet = cabinet

    def open(self, body):
        run = description(body)
        identifier = run["run"]
        with self.cabinet.session(write=True) as shelf:
            old = shelf.find("runs", identifier)
            if old is not None:
                if old != run:
                    raise Reject(
                        "run-conflict", "Manifest already has a different meaning"
                    )
                return summary(old)
            shelf.add("runs", (identifier,), run)
            shelf.record(
                "run-open",
                identifier,
                {"manifest": stamp(run), "frames": len(run["frames"])},
            )
        return summary(run)

    def describe(self, run):
        with self.cabinet.session() as shelf:
            return summary(shelf.need("runs", slug(run, "run")))

    def frame(self, run, tick):
        tick = integer(tick, "tick", 0)
        with self.cabinet.session() as shelf:
            return seek(shelf.need("runs", slug(run, "run")), tick)

    def coverage(self, run):
        with self.cabinet.session() as shelf:
            stored = shelf.need("runs", slug(run, "run"))
            ticks = [row["tick"] for row in stored["frames"]]
            paired = [
                row["tick"]
                for row in stored["frames"]
                if stored["peer"] in row["tracks"]
            ]
            return {
                "run": run,
                "primary": compact(ticks),
                "paired": compact(paired),
                "manifest": stamp(stored),
            }

    def timeline(self, run, after=-1, limit=25):
        run_id = slug(run, "run")
        after = integer(after, "after", -1)
        limit = integer(limit, "limit", 1, 100)
        with self.cabinet.session() as shelf:
            manifest = shelf.need("runs", run_id)
            candidates = [
                frame for frame in manifest["frames"] if frame["tick"] > after
            ]
            visible = [
                {
                    "tick": frame["tick"],
                    "clocks": sorted(frame["tracks"]),
                    "lengths": {
                        clock: len(track["trace"])
                        for clock, track in frame["tracks"].items()
                    },
                }
                for frame in candidates[:limit]
            ]
            return {
                "run": run_id,
                "frames": visible,
                "more": len(candidates) > limit,
                "next": visible[-1]["tick"] if visible else after,
            }


def seek(run, tick):
    for frame in run["frames"]:
        if frame["tick"] == tick:
            return frame
    raise Reject("unavailable-frame", "The requested tick has no stored frame", 404)


def summary(run):
    return dict(
        run=run["run"],
        primary=run["primary"],
        peer=run["peer"],
        clocks=run["clocks"],
        window=run["window"],
        overlap=run["overlap"],
        budget=run["budget"],
        frame_count=len(run["frames"]),
        manifest=stamp(run),
    )


def compact(ticks):
    ranges = []
    for tick in ticks:
        if ranges and ranges[-1][-1] + 1 == tick:
            ranges[-1][-1] = tick
        else:
            ranges.append([tick, tick])
    return ranges
