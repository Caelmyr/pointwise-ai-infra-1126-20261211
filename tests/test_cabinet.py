from threading import Thread
import json
import subprocess
import sys
from urllib.request import urlopen
from urllib.error import HTTPError

from lagfolio.cabinet.schema import SCHEMA_VERSION
from lagfolio.desk import Desk
from lagfolio.rules import Reject
from lagfolio.web import Server
from tests import Example


class TestCabinet(Example):
    def setUp(self):
        self.use_disk()

    def test_unit_of_work_rolls_back_all_records(self):
        with self.assertRaises(RuntimeError):
            with self.desk.cabinet.session(write=True) as shelf:
                shelf.record("temporary", "example", {"seen": 1})
                raise RuntimeError("simulated failure")
        self.assertFalse(self.call("events")["events"])

    def test_event_paging_survives_reopening(self):
        self.published()
        first = self.call("events", limit=2, subject="routine")
        self.desk = Desk(self.path)
        second = self.call("events", after=first["next"], subject="routine")
        self.assertEqual(
            [row["kind"] for row in second["events"]], ["sealed", "edition"]
        )

    def test_unknown_receipt_has_public_not_found(self):
        with self.assertRaises(Reject) as context:
            self.call("receipt", request="missing")
        self.assertEqual(context.exception.status, 404)

    def test_inventory_tracks_committed_state(self):
        self.published()
        self.card()
        self.collect()
        self.assertEqual(self.call("inventory")["tables"]["receipts"], 1)
        self.assertEqual(self.call("inventory")["tables"]["editions"], 1)

    def test_cli_reads_existing_database(self):
        self.published()
        completed = subprocess.run(
            [sys.executable, "-m", "lagfolio", "--db", str(self.path),
             "report", "routine"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.assertEqual(json.loads(completed.stdout)["band"], [4, 6])

    def test_pre_versioned_cabinet_is_adopted_without_losing_receipts(self):
        self.published()
        self.card()
        first = self.collect()
        with self.desk.cabinet.connection() as db:
            db.execute("PRAGMA user_version=0")
        reopened = Desk(self.path)
        self.desk = reopened
        self.assertEqual(self.call("receipt", request="receive"), first)
        with reopened.cabinet.connection() as db:
            self.assertEqual(
                db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION
            )
            self.assertEqual(db.execute("PRAGMA journal_mode").fetchone()[0], "wal")

    def test_opening_current_cabinet_does_not_run_schema_writes(self):
        self.published()
        with self.desk.cabinet.session(write=True):
            reopened = Desk(self.path)
            self.assertIsNotNone(reopened.call("active", {"run": "routine"})["active"])

    def test_http_identifies_duplicate_query_and_reads(self):
        self.published()
        with Server(("127.0.0.1", 0), self.desk) as server:
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            worker.start()
            url = f"http://127.0.0.1:{server.server_port}/api/report?run=routine"
            try:
                with urlopen(url, timeout=3) as reply:
                    self.assertEqual(json.load(reply)["band"], [4, 6])
                with self.assertRaises(HTTPError) as failure:
                    urlopen(url + "&run=other", timeout=3)
                self.assertEqual(failure.exception.code, 400)
                failure.exception.close()
            finally:
                server.shutdown()
                worker.join(timeout=2)

    def test_writer_rollback_does_not_rewrite_an_older_ticket(self):
        self.published()
        self.card()
        committed = self.collect()
        with self.assertRaises(ValueError):
            with self.desk.cabinet.session(write=True) as ledger:
                ledger.record("slice", "today", {"tick": 1})
                raise ValueError("abort blocked delivery")
        self.desk = Desk(self.path)
        self.assertEqual(self.call("receipt", request="receive"), committed)
        self.assertEqual(len(self.call("events", subject="today")["events"]), 1)
