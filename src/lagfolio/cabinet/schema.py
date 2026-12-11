SCHEMA_VERSION = 1

DDL = """
CREATE TABLE IF NOT EXISTS runs (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS packets (run TEXT NOT NULL REFERENCES runs(name), id TEXT NOT NULL,
    value TEXT NOT NULL, PRIMARY KEY(run,id));
CREATE TABLE IF NOT EXISTS observations (run TEXT NOT NULL REFERENCES runs(name), id TEXT NOT NULL,
    value TEXT NOT NULL, PRIMARY KEY(run,id));
CREATE TABLE IF NOT EXISTS seals (run TEXT PRIMARY KEY REFERENCES runs(name), value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS editions (id TEXT PRIMARY KEY, run TEXT NOT NULL UNIQUE, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS readers (id TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profiles (reader TEXT NOT NULL REFERENCES readers(id), revision INTEGER NOT NULL,
    value TEXT NOT NULL, PRIMARY KEY(reader,revision));
CREATE TABLE IF NOT EXISTS receipts (request TEXT PRIMARY KEY, edition TEXT NOT NULL REFERENCES editions(id),
    tick INTEGER NOT NULL, value TEXT NOT NULL, UNIQUE(edition,tick));
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
    subject TEXT NOT NULL, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_subject ON events(subject,seq);
"""

TABLES = {
    "runs": ("name",),
    "packets": ("run", "id"),
    "observations": ("run", "id"),
    "seals": ("run",),
    "editions": ("id",),
    "readers": ("id",),
    "profiles": ("reader", "revision"),
    "receipts": ("request",),
}


def identifiers(table, key):
    columns = TABLES[table]
    if len(key) != len(columns):
        raise TypeError(f"{table} requires {len(columns)} key fields")
    return {column: item for column, item in zip(columns, key)}


def selector(columns):
    return " AND ".join(f"{name} = ?" for name in columns)
