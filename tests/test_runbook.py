from lagfolio.examples import manifest
from lagfolio.rules import Reject
from tests import Example


class TestRunbook(Example):
    def test_order_is_not_manifest_identity(self):
        description = manifest(overlap=2)
        value = self.call("open", description)
        description["clocks"].reverse()
        description["frames"].reverse()
        self.assertEqual(self.call("open", description), value)

    def test_reinstall_different_window_is_rejected(self):
        self.opened()
        with self.assertRaisesRegex(Reject, "different meaning"):
            self.call("open", manifest(overlap=2))

    def test_reject_primary_counter_mismatch(self):
        content = manifest()
        content["frames"][0]["tracks"]["A"]["counter"] = 1
        with self.assertRaisesRegex(Reject, "counter differs"):
            self.call("open", content)
        self.assertEqual(self.call("inventory")["tables"]["runs"], 0)

    def test_sparse_coverage_and_readback(self):
        content = manifest(overlap=2)
        del content["frames"][3]
        self.call("open", content)
        coverage = self.call("coverage", run="routine")
        self.assertEqual(coverage["paired"], [[2, 2], [4, 4]])
        self.assertEqual(coverage["primary"], [[0, 2], [4, 4]])
        self.assertEqual(
            self.call("frame", run="routine", tick=4)["tracks"]["B"]["counter"], 9
        )

    def test_timeline_paging_uses_physical_address(self):
        self.opened(overlap=2)
        first = self.call("timeline", run="routine", limit=2)
        second = self.call("timeline", run="routine", after=first["next"], limit=4)
        self.assertTrue(first["more"])
        self.assertFalse(second["more"])
        self.assertEqual([frame["tick"] for frame in second["frames"]], [2, 3, 4])

    def test_no_peer_before_watermark(self):
        content = manifest()
        with self.assertRaisesRegex(Reject, "before the overlap"):
            self.call("open", dict(content, overlap=1))

    def test_window_right_endpoint_is_real_and_outside_is_rejected(self):
        self.opened()
        last = self.call("frame", run="routine", tick=4)
        self.assertEqual(last["tracks"]["B"]["counter"], 9)
        with self.assertRaisesRegex(Reject, "no stored frame"):
            self.call("frame", run="routine", tick=5)

    def test_timeline_reaches_end_with_stable_cursor(self):
        self.opened()
        page = self.call("timeline", run="routine", after=4)
        self.assertFalse(page["more"])
        self.assertEqual(page["frames"], [])
        self.assertEqual(page["next"], 4)
