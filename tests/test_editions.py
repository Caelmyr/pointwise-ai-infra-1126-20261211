from lagfolio.editions.envelope import wrapped
from lagfolio.rules import Reject
from tests import Example


class TestEditions(Example):
    def test_second_mode_cannot_replace_the_first(self):
        first = self.published()
        with self.assertRaisesRegex(Reject, "already has"):
            self.call("issue", run="routine", edition="alternate", mode="local")
        self.assertEqual(self.call("edition", name="today"), first)

    def test_issue_is_idempotent(self):
        published = self.published()
        self.assertEqual(self.call("issue", run="routine", edition="today"), published)
        self.assertEqual(self.call("active", run="routine")["active"], published)

    def test_compatibility_import_rejects_forged_checksum(self):
        published = self.published()
        with self.assertRaisesRegex(Reject, "checksum"):
            self.call("attach", run="routine", ticket=dict(published, floor=3))

    def test_signed_wrong_floor_is_still_invalid(self):
        published = self.published(2)
        raw = {k: v for k, v in published.items() if k != "stamp"}
        with self.assertRaisesRegex(Reject, "exact run manifest"):
            self.call("attach", run="routine", ticket=wrapped(dict(raw, floor=0)))

    def test_primary_mode_starts_at_zero_without_peer_band(self):
        self.sealed((0, 8), overlap=2)
        self.call("issue", run="routine", edition="today", mode="local")
        self.assertEqual(self.call("footprint", name="today")["ticks"], list(range(5)))
        self.assertIsNone(self.call("edition", name="today")["correction"])

    def test_pending_footprint_changes_after_delivery(self):
        self.published(2)
        self.card()
        self.collect(2)
        self.assertEqual(self.call("footprint", name="today")["pending"], [3, 4])

    def test_frozen_coordinates_do_not_depend_on_the_card_revision(self):
        self.published(2)
        self.card()
        self.collect(2)
        before = self.call("frozen-coordinates", name="today", tick=3)
        self.card(2, guard=1)
        self.assertEqual(before, self.call("frozen-coordinates", name="today", tick=3))
        self.assertEqual(before["coordinates"], {"A": 3, "B": 3})
        self.assertFalse(
            self.call("frozen-coordinates", name="today", tick=0)["complete"]
        )

    def test_imported_fixture_works_in_isolated_cabinet(self):
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parents[1] / "fixtures"
        run = json.loads((root / "linked.json").read_text())["manifest"]
        ticket = json.loads((root / "remote-edition.json").read_text())
        self.call("open", run)
        self.assertEqual(self.call("attach", ticket), ticket["ticket"])
        self.assertEqual(self.call("attach", ticket), ticket["ticket"])
        self.assertEqual(self.call("footprint", name="remote")["pending"], [2, 3, 4])
        self.assertFalse(self.call("samples", run="linked")["observations"])

    def test_local_seal_blocks_import_from_different_witnesses(self):
        self.published()
        published = self.call("edition", name="today")
        content = {key: value for key, value in published.items() if key != "stamp"}
        with self.assertRaisesRegex(Reject, "disagrees with the local seal"):
            self.call(
                "attach",
                run="routine",
                ticket=wrapped(dict(content, evidence="0" * 64)),
            )
