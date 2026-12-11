from pathlib import Path

from lagfolio.examples import manifest, pulse
from lagfolio.rules import Reject
from tests import Example


class TestSamples(Example):
    def setUp(self):
        super().setUp()
        self.opened()
        self.first = pulse("w1", "A", "B", 3, 7)
        self.second = pulse("w2", "A", "R", 0, 0)

    def test_collision_rolls_back_siblings(self):
        self.observations(self.first)
        with self.assertRaisesRegex(Reject, "prior packet"):
            self.observations(
                self.second, dict(self.first, band=[1, 1]), packet="other"
            )
        detail = self.call("samples", run="routine")
        self.assertEqual(detail["observations"], [self.first])

    def test_seal_survives_repacking(self):
        self.observations(self.first, self.second)
        expected = self.call("seal", run="routine")
        self.desk = self.memory_desk()
        self.call("open", manifest())
        self.observations(self.second, packet="split-a")
        self.observations(self.first, self.first, packet="split-b")
        self.assertEqual(self.call("seal", run="routine"), expected)

    def test_exact_packet_retry_after_seal(self):
        expected = self.observations(self.first, self.second)
        self.call("seal", run="routine")
        self.assertEqual(self.observations(self.second, self.first), expected)
        with self.assertRaisesRegex(Reject, "already been sealed"):
            self.observations(self.first, packet="new")

    def test_missing_witnesses_cannot_seal(self):
        with self.assertRaisesRegex(Reject, "no observations"):
            self.call("seal", run="routine")

    def test_foreign_clock_cannot_enter_run(self):
        with self.assertRaisesRegex(Reject, "registered endpoints"):
            self.observations(dict(self.first, to="other"))
        self.assertEqual(self.call("samples", run="routine")["observations"], [])

    def test_ledger_tracks_transport_replay(self):
        self.observations(self.first)
        self.observations(self.first, self.second, packet="again")
        ledger = self.call("upload-ledger", run="routine")
        self.assertEqual(ledger["duplicate_transmissions"], 1)
        self.assertEqual(ledger["unique"], 2)
        self.assertEqual(self.call("witness", run="routine", name="w2"), self.second)

    def test_reverse_lookup_preserves_original_witness_identity(self):
        self.observations(self.first, self.second)
        report = self.call("pair-witnesses", run="routine", start="B", end="A")
        self.assertEqual(report["count"], 1)
        self.assertEqual(
            report["witnesses"],
            [dict(self.first, **{"from": "B", "to": "A", "band": [-7, -3]})],
        )
        self.assertEqual(self.call("witness", run="routine", name="w1"), self.first)

    def test_unknown_pair_returns_validation_failure(self):
        self.observations(self.first)
        with self.assertRaisesRegex(Reject, "registered clocks"):
            self.call("pair-witnesses", run="routine", start="A", end="free")

    def test_sibling_failure_does_not_leave_transport_ticket(self):
        self.observations(self.first)
        with self.assertRaises(Reject):
            self.observations(
                self.second, dict(self.first, band=[1, 1]), packet="blocked"
            )
        self.assertEqual(
            [
                row["packet"]
                for row in self.call("upload-ledger", run="routine")["packets"]
            ],
            ["pulse"],
        )
        self.assertEqual(self.observations(self.second, packet="blocked")["added"], 1)

    def test_invalid_closed_interval_does_not_seal_a_partial_packet(self):
        valid = self.first
        reversed_band = dict(self.second, band=[4, 2])
        with self.assertRaisesRegex(Reject, "reversed endpoints"):
            self.observations(valid, reversed_band)
        self.assertFalse(self.call("samples", run="routine")["observations"])
        with self.assertRaisesRegex(Reject, "no observations"):
            self.call("seal", run="routine")
