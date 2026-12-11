import json
from pathlib import Path

from lagfolio.desk import Desk
from lagfolio.rules import Reject
from tests import Example

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_linked_like(desk, document, run=None):
    manifest = document["manifest"]
    if run is not None:
        manifest = dict(manifest, run=run)
    desk.call("open", manifest)
    for packet in document["packets"]:
        body = dict(packet)
        if run is not None:
            body["run"] = run
        desk.call("upload", body)
    return desk.call("seal", {"run": manifest["run"]})


class TestGraphCalibration(Example):
    def test_linked_chain_tightens_the_same_direct_band(self):
        linked = fixture("linked.json")
        load_linked_like(self.desk, linked)
        report = self.call("report", run="linked")
        self.assertEqual(report["state"], "bounded")
        self.assertEqual(report["band"], [3, 7])
        self.assertEqual(report["proof"], ["bridge", "zero"])
        upper = report["bounds"]["upper"]
        lower = report["bounds"]["lower"]
        self.assertEqual([item["id"] for item in upper["evidence"]], ["zero", "bridge"])
        self.assertEqual(upper["difference"], 7)
        self.assertEqual([item["id"] for item in lower["evidence"]], ["bridge", "zero"])
        self.assertEqual(lower["difference"], 3)
        self.assertEqual(
            self.call("support", run="linked")["derived"]["band"], [3, 7]
        )

    def test_diverted_bridge_to_other_clock_does_not_tighten_b(self):
        diverted = fixture("diverted.json")
        load_linked_like(self.desk, diverted)
        report = self.call("report", run="diverted")
        self.assertEqual(report["band"], [0, 8])
        self.assertEqual(report["state"], "bounded")
        self.assertEqual(report["proof"], ["wide"])

    def test_linked_and_diverted_have_same_direct_band_values(self):
        linked = fixture("linked.json")
        diverted = fixture("diverted.json")
        direct_l = [
            p["observations"][0]
            for p in linked["packets"]
            if p["observations"][0]["id"] == "wide"
        ][0]
        direct_d = [
            p["observations"][0]
            for p in diverted["packets"]
            if p["observations"][0]["id"] == "wide"
        ][0]
        self.assertEqual(direct_l["band"], [0, 8])
        self.assertEqual(direct_d["band"], [0, 8])
        self.assertEqual(direct_l, direct_d)
        bridge_l = next(
            o for p in linked["packets"] for o in p["observations"] if o["id"] == "bridge"
        )
        bridge_d = next(
            o for p in diverted["packets"] for o in p["observations"] if o["id"] == "bridge"
        )
        self.assertEqual(bridge_l["band"], bridge_d["band"])
        self.assertNotEqual(bridge_l["to"], bridge_d["to"])
        self.assertEqual(bridge_l["to"], "B")
        self.assertEqual(bridge_d["to"], "X")

    def test_contradiction_in_any_clock_component_blocks_publication(self):
        linked = fixture("linked.json")
        clash_manifest = dict(linked["manifest"], run="clash")
        self.call("open", clash_manifest)
        for packet in linked["packets"]:
            self.call("upload", dict(packet, run="clash"))
        self.call("upload", {
            "run": "clash",
            "packet": "p-clash",
            "observations": [
                {"id": "clash-direct", "from": "A", "to": "B", "band": [10, 12]}
            ],
        })
        self.call("seal", {"run": "clash"})
        report = self.call("report", run="clash")
        self.assertEqual(report["state"], "incompatible")
        self.assertIsNone(report["band"])
        self.assertIn("clash-direct", report["proof"])
        with self.assertRaisesRegex(Reject, "Conflicting evidence"):
            self.call("issue", run="clash", edition="auto")
        with self.assertRaisesRegex(Reject, "Conflicting evidence"):
            self.call("issue", run="clash", edition="local", mode="local")

    def test_repack_shuffle_and_duplicate_keep_evidence_identity(self):
        linked = fixture("linked.json")
        load_linked_like(self.desk, linked)
        canonical = self.call("report", run="linked")

        other = Desk(":memory:")
        self.addCleanup(other.cabinet.close)
        rows = [obs for packet in linked["packets"] for obs in packet["observations"]]
        other.call("open", linked["manifest"])
        other.call("upload", {
            "run": "linked",
            "packet": "reshaped",
            "observations": list(reversed(rows)) + [dict(rows[0]), dict(rows[1])],
        })
        seal = other.call("seal", {"run": "linked"})
        repacked = other.call("report", {"run": "linked"})
        self.assertEqual(seal["evidence"], canonical["evidence"])
        self.assertEqual(repacked["band"], canonical["band"])
        self.assertEqual(repacked["state"], canonical["state"])
        self.assertEqual(repacked["proof"], canonical["proof"])

    def test_auto_strategy_picks_pair_for_linked_and_local_for_diverted(self):
        linked = fixture("linked.json")
        load_linked_like(self.desk, linked)
        edition = self.call("issue", run="linked", edition="linked-auto")
        self.assertEqual(edition["mode"], "pair")
        self.assertEqual(edition["correction"], 5)
        self.assertEqual(edition["floor"], 2)

        diverted = fixture("diverted.json")
        other = Desk(":memory:")
        self.addCleanup(other.cabinet.close)
        load_linked_like(other, diverted)
        edition = other.call("issue", {"run": "diverted", "edition": "diverted-auto"})
        self.assertEqual(edition["mode"], "local")
        self.assertIsNone(edition["correction"])
        self.assertEqual(edition["floor"], 0)
        with self.assertRaisesRegex(Reject, "wider than the run budget"):
            other.call("issue", {
                "run": "diverted", "edition": "diverted-pair", "mode": "pair"})

    def test_usable_corrections_for_linked_band(self):
        linked = fixture("linked.json")
        load_linked_like(self.desk, linked)
        review = self.call("review", run="linked")
        # review exposes the inclusive [lowest, highest] correction boundaries.
        self.assertEqual(review["usable_corrections"], [5, 5])
        strategy = self.call("strategy", run="linked")
        self.assertEqual(strategy["recommendation"]["corrections"], [5])
        deviation = self.call("deviation", run="linked", correction=5)
        self.assertEqual(deviation["max_residual"], 2)
