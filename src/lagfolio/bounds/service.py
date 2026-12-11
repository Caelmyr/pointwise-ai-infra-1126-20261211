from lagfolio.bounds.direct import choose_correction, direct_support, profile_of, radius
from lagfolio.rules import Reject, integer, slug


class Bounds:
    def __init__(self, cabinet, estimator=direct_support):
        self.cabinet = cabinet
        self.estimator = estimator

    def current(self, shelf, run_id):
        run = shelf.need("runs", run_id)
        seal = shelf.find("seals", run_id)
        if not seal:
            raise Reject("unsealed", "Seal the comparison pulses before use")
        rows = shelf.select("observations", {"run": run_id})
        support = self.estimator(run, rows)
        return run, dict(
            support,
            run=run_id,
            evidence=seal["evidence"],
            method="counter-comparison",
            observations=len(rows),
        )

    def report(self, run):
        with self.cabinet.session() as shelf:
            _, result = self.current(shelf, slug(run, "run"))
            return result

    def compare(self, first, second):
        with self.cabinet.session() as shelf:
            left, right = [
                self.current(shelf, slug(run, "run"))[1] for run in (first, second)
            ]
            left_band, right_band = left["band"], right["band"]
            return {
                "first": left,
                "second": right,
                "same_band": left_band == right_band,
                "same_state": left["state"] == right["state"],
            }

    def support(self, run):
        with self.cabinet.session() as shelf:
            run_id = slug(run, "run")
            manifest = shelf.need("runs", run_id)
            rows = shelf.select("observations", {"run": run_id})
            derived = self.estimator(manifest, rows)
            return {
                "run": run_id,
                "clocks": profile_of(rows, manifest["clocks"]),
                "derived": derived,
                "observations": rows,
            }

    def deviation(self, run, correction):
        correction = integer(correction, "correction")
        report = self.report(run)
        band = report["band"]
        return {
            "run": run,
            "band": band,
            "correction": correction,
            "max_residual": radius(band, correction) if band is not None else None,
        }

    def review(self, run):
        with self.cabinet.session() as shelf:
            manifest, report = self.current(shelf, slug(run, "run"))
            band = report["band"]
            if band is None:
                limits = None
            else:
                limits = [band[1] - manifest["budget"], band[0] + manifest["budget"]]
                if limits[0] > limits[1]:
                    limits = None
            return {
                "run": run,
                "state": report["state"],
                "evidence": report["evidence"],
                "primary": manifest["primary"],
                "peer": manifest["peer"],
                "publish_budget": manifest["budget"],
                "usable_corrections": limits,
            }

    def sensitivity(self, run):
        """Show whether a measured witness can alter the current difference interval."""
        run_id = slug(run, "run")
        with self.cabinet.session() as shelf:
            manifest, baseline = self.current(shelf, run_id)
            rows = shelf.select("observations", {"run": run_id})
        if len(rows) > 128:
            raise Reject("review-size", "Sensitivity accepts up to 128 witnesses", 400)
        changes = []
        for row in rows:
            identifier = row["id"]
            result = self.estimator(
                manifest, [item for item in rows if item["id"] != identifier]
            )
            if (result["band"], result["state"]) != (
                baseline["band"],
                baseline["state"],
            ):
                changes.append(
                    {
                        "without": identifier,
                        "band": result["band"],
                        "state": result["state"],
                    }
                )
        return {
            "run": run_id,
            "evidence": baseline["evidence"],
            "band": baseline["band"],
            "state": baseline["state"],
            "changes": changes,
        }
