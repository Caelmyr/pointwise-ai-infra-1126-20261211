from lagfolio.examples import pulse
from lagfolio.rules import Reject
from tests import Example


class TestReaders(Example):
    def setUp(self):
        super().setUp()
        self.opened()

    def test_revision_cannot_skip(self):
        one = self.card()
        with self.assertRaisesRegex(Reject, "follow the last"):
            self.card(3)
        self.assertEqual(self.call("reader", reader="image")["current"], one)

    def test_old_retry_does_not_activate_old_card(self):
        self.card()
        newer = self.card(2, guard=1)
        self.card()
        self.assertEqual(self.call("reader", reader="image")["current"], newer)

    def test_duplicate_station_cannot_reassign_reader(self):
        self.card()
        with self.assertRaisesRegex(Reject, "another station"):
            self.call("connect", reader="image", station="elsewhere")

    def test_card_diff_distinguishes_guard_socket_and_witness(self):
        self.card()
        self.card(2, guard=1, socket="side", witnesses=[pulse("side", "A", "B", 4, 6)])
        diff = self.call("reader-diff", reader="image", first=1, second=2)
        self.assertEqual(
            [item["field"] for item in diff["changes"]],
            ["socket", "guard", "witnesses"],
        )
        self.assertEqual(
            self.call("reader-card", reader="image", revision=2)["witness_ids"],
            ["side"],
        )

    def test_unconfigured_reader_is_visible_as_a_business_error(self):
        self.call("connect", reader="starter", station="ops")
        with self.assertRaisesRegex(Reject, "no active card"):
            self.call("reader", reader="starter")

    def test_same_revision_changed_cannot_be_installed(self):
        self.card()
        with self.assertRaisesRegex(Reject, "different content"):
            self.card(guard=1)
        self.assertEqual(len(self.call("reader-history", reader="image")["cards"]), 1)

    def test_history_keeps_withdrawn_witnesses_under_their_own_card(self):
        self.card()
        self.card(2, guard=1, witnesses=[pulse("correct", "A", "B", 4, 6)])
        current = self.card(3, guard=1, socket="third")
        self.assertEqual(self.call("reader", reader="image")["current"], current)
        self.assertFalse(current["witnesses"])
        history = self.call("card-history", reader="image")["changes"]
        self.assertEqual([item["to"] for item in history], [2, 3])
        self.assertEqual(history[-1]["changes"][-1]["second"], [])

    def test_reader_cards_are_separate_for_each_device(self):
        self.card()
        self.call("connect", reader="second", station="trace")
        item = self.call(
            "slide", reader="second", run="routine", revision=1, guard=8, socket="cold"
        )
        self.assertEqual(self.call("reader", reader="second")["current"], item)
        self.assertEqual(self.call("reader", reader="image")["current"]["guard"], 2)

    def test_card_validation_is_atomic_on_witness_conflict(self):
        self.card()
        first = pulse("bench", "A", "B", 4, 6)
        with self.assertRaisesRegex(Reject, "conflicting readings"):
            self.card(2, witnesses=[first, dict(first, band=[-1, 1])])
        self.assertEqual(self.call("reader", reader="image")["current"]["revision"], 1)
