from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from lagfolio.cabinet.schema import DDL, SCHEMA_VERSION, TABLES, identifiers, selector
from lagfolio.rules import Reject, encode, integer, slug


class Cabinet:
    def __init__(self, path):
        self._memory = str(path) == ":memory:"
        self._anchor = None
        if self._memory:
            self.path = f"file:lagfolio-{uuid4().hex}?mode=memory&cache=shared"
            self._anchor = self._connect()
        else:
            self.path = Path(path)
            self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with self.connection() as db:
                self._initialize(db)
        except BaseException:
            self.close()
            raise

    def _initialize(self, db):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        if version != 0:
            raise Reject("cabinet-version", f"Unsupported cabinet schema {version}")
        if not self._memory:
            db.execute("PRAGMA journal_mode=WAL")
        # Creation and adoption of pre-versioned cabinets use the same atomic migration.
        # Every statement is idempotent if two processes discover the old version together.
        db.executescript(
            f"BEGIN IMMEDIATE;\n{DDL}\nPRAGMA user_version={SCHEMA_VERSION};\nCOMMIT;"
        )

    def _connect(self):
        db = sqlite3.connect(
            self.path, uri=self._memory, isolation_level=None, timeout=8
        )
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def close(self):
        if self._anchor is not None:
            self._anchor.close()
            self._anchor = None

    @contextmanager
    def connection(self):
        db = self._connect()
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def session(self, write=False):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield Ledger(db)
            except BaseException:
                db.rollback()
                raise
            else:
                db.commit()

    def event_page(self, after=0, limit=20, subject=None):
        after = integer(after, "after", 0)
        limit = integer(limit, "limit", 1, 100)
        if subject is not None:
            slug(subject, "subject")
        with self.session() as ledger:
            rows = ledger.events(after, limit, subject)
        return {"events": rows, "next": rows[-1]["sequence"] if rows else after}

    def inventory(self):
        with self.session() as ledger:
            counts = {name: ledger.count(name) for name in TABLES}
        return {"tables": counts}

    def read_receipt(self, request):
        with self.session() as ledger:
            return ledger.need("receipts", slug(request, "request"))["receipt"]


class Ledger:
    def __init__(self, connection):
        self.db = connection

    def find(self, table, *key):
        return self.lookup(table, identifiers(table, key))

    def lookup(self, table, criteria):
        rows = self.select(table, criteria, limit=1)
        return rows[0] if rows else None

    def need(self, table, *key):
        value = self.find(table, *key)
        if value is None:
            raise Reject(
                "unknown", f'Unknown {table} key {"/".join(map(str, key))}', 404
            )
        return value

    def select(self, table, criteria, limit=None):
        order = ",".join(TABLES[table])
        where = f" WHERE {selector(criteria)}" if criteria else ""
        query = f"SELECT value FROM {table}{where} ORDER BY {order}"
        params = list(criteria.values())
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        return [json.loads(row[0]) for row in self.db.execute(query, params)]

    def add(self, table, key, value, **extra):
        row = dict(identifiers(table, key), value=encode(value), **extra)
        columns = ",".join(row)
        placeholders = ",".join("?" for _ in row)
        self.db.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
            tuple(row.values()),
        )

    def record(self, kind, subject, detail):
        cursor = self.db.execute(
            "INSERT INTO events (kind,subject,value) VALUES (?,?,?)",
            (kind, subject, encode(detail)),
        )
        return cursor.lastrowid

    def events(self, after, limit, subject):
        if subject is None:
            where, params = "seq > ?", (after,)
        else:
            where, params = "subject = ? AND seq > ?", (subject, after)
        rows = self.db.execute(
            f"SELECT seq,kind,subject,value FROM events WHERE {where} ORDER BY seq LIMIT ?",
            (*params, limit),
        )
        return [
            {
                "sequence": seq,
                "kind": kind,
                "subject": topic,
                "detail": json.loads(value),
            }
            for seq, kind, topic, value in rows
        ]

    def count(self, table):
        if table not in TABLES:
            raise KeyError(table)
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
