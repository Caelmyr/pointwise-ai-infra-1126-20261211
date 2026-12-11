from lagfolio.desk import Desk
from lagfolio.examples import manifest, pulse
from lagfolio.rules import Reject
from tests import Example


class TestDelivery(Example):
    def test_other_run_cannot_collect(self):
        self.published()
        self.opened("external")
        self.card(run="external")
        with self.assertRaisesRegex(Reject, "another run"):
            self.collect()

    def test_missing_track_leaves_no_receipt(self):
        contents = manifest(overlap=2)
        del contents["frames"][3]["tracks"]["B"]
        self.call("open", contents)
        self.observations(pulse("w", "A", "B", 4, 6))
        self.call("seal", run="routine")
        self.call("issue", run="routine", edition="today")
        self.card()
        with self.assertRaisesRegex(Reject, "missing a required trace"):
            self.collect(3)
        self.assertEqual(self.call("collected", edition="today")["count"], 0)

    def test_after_reopen_returns_original_card(self):
        self.use_disk()
        self.published()
        self.card()
        first = self.collect()
        self.desk = Desk(self.path)
        self.card(2, socket="next")
        self.assertEqual(self.collect(), first)
        next_slice = self.collect(tick=1, request="follow")
        self.assertEqual(next_slice["card_revision"], 2)
        self.assertEqual(self.call("receipt", request="receive"), first)

    def test_tick_only_collected_once(self):
        self.published()
        self.card()
        self.collect()
        with self.assertRaisesRegex(Reject, "already delivered"):
            self.collect(request="second")

    def test_request_id_cannot_change_payload(self):
        self.published()
        self.card()
        self.collect()
        with self.assertRaisesRegex(Reject, "different request"):
            self.collect(tick=1)

    def test_preview_is_read_only(self):
        self.published()
        self.card()
        proof = self.call("preview", edition="today", reader="image", tick=0)
        self.assertEqual(proof["preview"]["tracks"][1]["aligned"], 0)
        self.assertIsNone(self.call("status", edition="today", tick=0)["receipt"])

    def test_pagination_groups_stored_tickets_by_actual_card(self):
        self.published()
        self.card()
        first = self.collect(0, request="first")
        self.card(2, socket="cold")
        second = self.collect(1, request="second")
        self.collect(2, request="third")
        page = self.call("collected", edition="today", after=0, limit=1)
        self.assertEqual(page["count"], 3)
        self.assertEqual(page["receipts"], [second])
        self.assertTrue(page["more"])
        self.assertEqual([card["ticks"] for card in page["by_card"]], [[0], [1, 2]])
        self.assertEqual(self.call("receipt", request="first"), first)

    def test_primary_edition_uses_only_primary_trace_at_overlap(self):
        self.sealed(overlap=2)
        self.call("issue", run="routine", edition="today", mode="local")
        self.card(guard=0)
        for tick in (0, 2):
            receipt = self.collect(tick, request=f"a{tick}")
            self.assertEqual([row["clock"] for row in receipt["tracks"]], ["A"])
            self.assertEqual(receipt["tracks"][0]["aligned"], tick)
            self.assertIsNone(receipt["correction"])

    def test_receipt_conflict_preserves_payload_and_inventory(self):
        self.published()
        self.card()
        original = self.collect()
        with self.assertRaises(Reject):
            self.collect(0, request="another-key")
        self.assertEqual(self.call("receipt", request="receive"), original)
        self.assertEqual(self.call("inventory")["tables"]["receipts"], 1)

    def test_competing_requests_cannot_consume_the_same_frame(self):
        self.use_disk()
        from concurrent.futures import ThreadPoolExecutor

        self.published()
        self.card()

        def attempt(name):
            try:
                return self.collect(0, request=name)
            except Reject as error:
                return {"code": error.code}

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ["alpha", "beta"]))
        rejections = [result["code"] for result in results if "code" in result]
        issued = [result for result in results if "tracks" in result]
        self.assertEqual(rejections, ["already-collected"])
        self.assertEqual(self.call("collected", edition="today")["receipts"], issued)
