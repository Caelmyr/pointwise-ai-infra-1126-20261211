from lagfolio.examples import pulse
from lagfolio.rules import Reject
from tests import Example


class TestBounds(Example):
    def test_reverse_pulse_flips_both_endpoints(self):
        self.opened()
        self.observations(pulse("reverse", "B", "A", -6, -4))
        self.call("seal", run="routine")
        self.assertEqual(self.call("report", run="routine")["band"], [4, 6])

    def test_not_sealed_cannot_supply_report(self):
        self.opened()
        with self.assertRaisesRegex(Reject, "Seal"):
            self.call("report", run="routine")

    def test_empty_intersection_on_direct_pair(self):
        self.opened()
        self.observations(pulse("one", "A", "B", 0, 2), pulse("two", "B", "A", -9, -3))
        self.call("seal", run="routine")
        report = self.call("report", run="routine")
        self.assertIsNone(report["band"])
        self.assertEqual(report["state"], "incompatible")
        self.assertEqual(report["proof"], ["one", "two"])

    def test_disconnected_peer_has_no_support(self):
        self.opened()
        self.observations(pulse("one", "A", "R", 0, 0))
        self.call("seal", run="routine")
        self.assertEqual(self.call("report", run="routine")["state"], "unsupported")

    def test_review_exposes_all_usable_integer_settings(self):
        self.sealed((4, 7))
        self.assertEqual(
            self.call("review", run="routine")["usable_corrections"], [5, 6]
        )
        self.assertEqual(
            self.call("deviation", run="routine", correction=6)["max_residual"], 2
        )

    def test_no_budget_setting_for_wide_band(self):
        self.sealed((1, 8))
        self.assertIsNone(self.call("review", run="routine")["usable_corrections"])
        self.assertEqual(
            self.call("support", run="routine")["clocks"]["B"]["as_peer"], 1
        )

    def test_sensitivity_names_constraining_witnesses(self):
        self.opened()
        self.observations(
            pulse("wide", "A", "B", 0, 8),
            pulse("inner", "B", "A", -7, -3),
            pulse("spare", "A", "X", 9, 9),
        )
        sealed = self.call("seal", run="routine")
        record = self.call("sensitivity", run="routine")
        self.assertEqual(record["evidence"], sealed["evidence"])
        self.assertEqual(record["band"], [3, 7])
        self.assertEqual(
            record["changes"], [dict(without="inner", band=[0, 8], state="bounded")]
        )

    def test_sensitivity_keeps_unbounded_state_distinct(self):
        self.sealed()
        change = self.call("sensitivity", run="routine")["changes"][0]
        self.assertIsNone(change["band"])
        self.assertEqual(change["state"], "unsupported")

    def test_signed_negative_correction_in_budget(self):
        self.sealed((-7, -4))
        result = self.call("issue", run="routine", edition="negative")
        self.assertEqual(
            self.call("review", run="routine")["usable_corrections"], [-6, -5]
        )
        self.assertIn(result["correction"], [-6, -5])

    def test_pair_report_treats_an_exact_integer_endpoint_as_supported(self):
        self.sealed((5, 5))
        item = self.call("deviation", run="routine", correction=5)
        self.assertEqual(item["max_residual"], 0)
        self.assertEqual(
            self.call("review", run="routine")["usable_corrections"], [3, 7]
        )
        self.assertEqual(
            self.call("issue", run="routine", edition="exact")["correction"], 5
        )
