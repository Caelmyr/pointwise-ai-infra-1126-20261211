import json
from pathlib import Path

from lagfolio.desk import Desk
from lagfolio.rules import Reject
from tests import Example

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def aligned_pairs(receipt):
    return [[point["clock"], point["aligned"]] for point in receipt["tracks"]]


def linked_archive(edition_name="linked-pair"):
    """Fresh in-memory archive with the canonical linked seal and auto pair."""
    linked = fixture("linked.json")
    desk = Desk(":memory:")
    desk.call("open", linked["manifest"])
    for packet in linked["packets"]:
        desk.call("upload", packet)
    desk.call("seal", {"run": "linked"})
    edition = desk.call("issue", {"run": "linked", "edition": edition_name})
    return desk, edition


def install_card(desk, name):
    return desk.call("slide", fixture(name))


class TestCardGuard(Example):
    def test_imported_compatible_edition_requires_card_guard(self):
        remote = fixture("remote-edition.json")
        linked = fixture("linked.json")
        self.call("open", linked["manifest"])  # manifest only: no seal
        ticket = self.call("attach", remote)
        self.assertEqual(ticket, remote["ticket"])
        self.call("connect", {"reader": "viewer", "station": "desk"})
        install_card(self.desk, "opening-reader.json")
        receipt = self.call("collect", {
            "edition": "remote", "reader": "viewer",
            "request": "remote-first", "tick": 2,
        })
        self.assertEqual(aligned_pairs(receipt), [["A", 2], ["B", 2]])
        self.assertTrue(receipt["support"]["accepted"])
        self.assertEqual(receipt["support"]["worst_residual"], 2)
        self.assertEqual(receipt["support"]["card_guard"], 2)

    def test_remote_edition_middle_card_continues_after_opening(self):
        remote = fixture("remote-edition.json")
        linked = fixture("linked.json")
        self.call("open", linked["manifest"])  # manifest only
        self.call("attach", remote)
        self.call("connect", {"reader": "viewer", "station": "desk"})
        install_card(self.desk, "opening-reader.json")
        first = self.call("collect", {
            "edition": "remote", "reader": "viewer",
            "request": "remote-opening-1", "tick": 2,
        })
        self.assertEqual(aligned_pairs(first), [["A", 2], ["B", 2]])
        install_card(self.desk, "middle-reader.json")
        nxt = self.call("collect", {
            "edition": "remote", "reader": "viewer",
            "request": "remote-middle-2", "tick": 3,
        })
        self.assertEqual(nxt["card_revision"], 2)
        self.assertEqual(nxt["correction"], 5)
        self.assertEqual(aligned_pairs(nxt), [["A", 3], ["B", 3]])
        self.assertEqual(nxt["support"]["effective_band"], [4, 6])
        self.assertLessEqual(nxt["support"]["worst_residual"], nxt["support"]["card_guard"])

    def test_weak_guard_leaves_no_receipt(self):
        remote = fixture("remote-edition.json")
        linked = fixture("linked.json")
        self.call("open", linked["manifest"])
        self.call("attach", remote)
        self.call("connect", {"reader": "viewer", "station": "desk"})
        self.call("slide", {
            "reader": "viewer", "run": "linked", "revision": 1,
            "guard": 1, "socket": "weak", "witnesses": [],
        })
        with self.assertRaisesRegex(Reject, "cannot support correction 5"):
            self.call("collect", {
                "edition": "remote", "reader": "viewer",
                "request": "weak-first", "tick": 2,
            })
        self.assertEqual(self.call("collected", edition="remote")["count"], 0)
        status = self.call("status", edition="remote", tick=2)
        self.assertIsNone(status["receipt"])
        self.assertEqual(status["rejections"][0]["code"], "reader-guard")
        self.assertEqual(self.call("inventory")["tables"]["receipts"], 0)

    def test_middle_card_narrows_band_and_continues_edition(self):
        desk, _ = linked_archive()
        self.addCleanup(desk.cabinet.close)
        desk.call("connect", {"reader": "viewer", "station": "site"})
        install_card(desk, "opening-reader.json")
        first = desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        install_card(desk, "middle-reader.json")
        nxt = desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "middle-2", "tick": 3,
        })
        self.assertEqual(nxt["card_revision"], 2)
        self.assertEqual(nxt["correction"], 5)
        self.assertEqual(aligned_pairs(nxt), [["A", 3], ["B", 3]])
        self.assertEqual(nxt["support"]["effective_band"], [4, 6])
        self.assertEqual(nxt["support"]["worst_residual"], 1)
        self.assertEqual(nxt["support"]["card_guard"], 1)
        replay = desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        self.assertEqual(replay["payload_stamp"], first["payload_stamp"])
        ticket = desk.call("receipt", {"request": "opening-1"})
        self.assertEqual(ticket["payload_stamp"], first["payload_stamp"])

    def test_right_card_fails_guard_and_writes_no_next_receipt(self):
        desk, _ = linked_archive()
        self.addCleanup(desk.cabinet.close)
        desk.call("connect", {"reader": "viewer", "station": "site"})
        install_card(desk, "opening-reader.json")
        first = desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        install_card(desk, "right-reader.json")
        with self.assertRaises(Reject) as context:
            desk.call("collect", {
                "edition": "linked-pair", "reader": "viewer",
                "request": "right-2", "tick": 3,
            })
        self.assertEqual(context.exception.code, "reader-guard")
        self.assertEqual(context.exception.detail["effective_band"], [6, 7])
        self.assertEqual(context.exception.detail["worst_residual"], 2)
        collected = desk.call("collected", {"edition": "linked-pair"})
        self.assertEqual([row["tick"] for row in collected["receipts"]], [2])
        status = desk.call("status", {"edition": "linked-pair", "tick": 3})
        self.assertIsNone(status["receipt"])
        self.assertEqual(status["rejections"][0]["code"], "reader-guard")
        replay = desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        self.assertEqual(replay["payload_stamp"], first["payload_stamp"])
        ticket = desk.call("receipt", {"request": "opening-1"})
        self.assertEqual(ticket["payload_stamp"], first["payload_stamp"])

    def test_card_witness_conflicting_with_edition_is_rejected(self):
        desk, _ = linked_archive()
        self.addCleanup(desk.cabinet.close)
        desk.call("connect", {"reader": "viewer", "station": "site"})
        install_card(desk, "opening-reader.json")
        desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        desk.call("slide", {
            "reader": "viewer", "run": "linked", "revision": 2,
            "guard": 10, "socket": "contradictory",
            "witnesses": [
                {"id": "cold-clash", "from": "A", "to": "B", "band": [10, 12]}
            ],
        })
        with self.assertRaisesRegex(Reject, "contradicts the edition"):
            desk.call("collect", {
                "edition": "linked-pair", "reader": "viewer",
                "request": "clash-next", "tick": 3,
            })
        collected = desk.call("collected", {"edition": "linked-pair"})
        self.assertEqual(collected["count"], 1)

    def test_witness_does_not_transfer_to_next_card(self):
        desk, _ = linked_archive()
        self.addCleanup(desk.cabinet.close)
        desk.call("connect", {"reader": "viewer", "station": "site"})
        install_card(desk, "opening-reader.json")
        desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        install_card(desk, "middle-reader.json")
        desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "middle-2", "tick": 3,
        })
        desk.call("slide", {
            "reader": "viewer", "run": "linked", "revision": 3,
            "guard": 2, "socket": "plain-next", "witnesses": [],
        })
        receipt = desk.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "plain-3", "tick": 4,
        })
        self.assertEqual(receipt["card_revision"], 3)
        self.assertEqual(receipt["support"]["effective_band"], [3, 7])
        self.assertEqual(receipt["support"]["witness_ids"], [])
        card = desk.call("reader-card", {"reader": "viewer", "revision": 2})
        self.assertEqual(card["witness_ids"], ["cold-middle-reader"])

    def test_disk_archive_survives_restart_with_same_ticket(self):
        self.use_disk()
        linked = fixture("linked.json")
        self.call("open", linked["manifest"])
        for packet in linked["packets"]:
            self.call("upload", packet)
        self.call("seal", {"run": "linked"})
        self.call("issue", {"run": "linked", "edition": "linked-pair"})
        self.call("connect", {"reader": "viewer", "station": "site"})
        install_card(self.desk, "opening-reader.json")
        first = self.call("collect", {
            "edition": "linked-pair", "reader": "viewer",
            "request": "opening-1", "tick": 2,
        })
        reopened = Desk(self.path)
        try:
            again = reopened.call("collect", {
                "edition": "linked-pair", "reader": "viewer",
                "request": "opening-1", "tick": 2,
            })
            self.assertEqual(again["payload_stamp"], first["payload_stamp"])
            ticket = reopened.call("receipt", {"request": "opening-1"})
            self.assertEqual(ticket["payload_stamp"], first["payload_stamp"])
        finally:
            reopened.cabinet.close()
