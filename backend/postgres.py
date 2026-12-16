"""PostgreSQL implementation of the database operations used by Eduvia."""
from contextlib import contextmanager
import re
import sqlite3
from threading import Lock

import psycopg
from psycopg_pool import ConnectionPool


def rows(cursor):
    if not cursor.description:
        return tuple
    names = tuple(field.name for field in cursor.description)

    class Row(tuple):
        def keys(self):
            return names

        def __getitem__(self, key):
            return super().__getitem__(names.index(key) if isinstance(key, str) else key)

    return Row


_pool = None
_lock = Lock()


def pool(url):
    global _pool
    with _lock:
        if _pool is None:
            options = dict(sslmode="require", connect_timeout=10, row_factory=rows)
            with psycopg.connect(url, **options) as conn:
                conn.execute("CREATE SCHEMA IF NOT EXISTS eduvia")
                conn.execute("REVOKE ALL ON SCHEMA eduvia FROM PUBLIC, anon, authenticated")
            _pool = ConnectionPool(url, kwargs=options, min_size=1, max_size=6,
                                   timeout=15, check=ConnectionPool.check_connection)
        return _pool


@contextmanager
def connection(url):
    with pool(url).connection() as raw:
        raw.execute("SET search_path TO eduvia")
        yield Database(raw)


# Only these statements use SQLite's replacement semantics.
UPSERTS = {
    "classroom": ("id", "data"),
    "branding": ("id", "data"),
    "groups_by_teacher": ("teacher", "names version"),
    "pin_failures": ("username", "failures expires"),
    "password_resets": ("username", "salt digest issued attempts"),
    "adaptation_parts": ("course_id,language,age_range,part", "lesson"),
    "adaptations": ("course_id,language,age_range", "lesson created_at"),
}


def translate(sql):
    sql = sql.strip()
    if sql == "BEGIN IMMEDIATE":
        # Serialize read-modify-write operations across all server instances.
        return "SELECT pg_advisory_xact_lock(194527311)"
    pragma = re.fullmatch(r"PRAGMA table_info\((accounts|sessions)\)", sql)
    if pragma:
        return ("SELECT ordinal_position,column_name FROM information_schema.columns "
                "WHERE table_schema=current_schema() AND table_name='" + pragma[1] + "'")
    if sql == "SELECT 1 FROM sqlite_master WHERE name='courses'":
        return "SELECT 1 WHERE to_regclass('courses') IS NOT NULL"
    if sql.startswith("CREATE TABLE"):
        sql = sql.replace(" BLOB", " BYTEA").replace(" REAL", " DOUBLE PRECISION")
        sql = sql.replace("lesson INTEGER", "lesson BIGINT").replace("counter INTEGER", "counter BIGINT")
        sql = sql.replace("letters(id INTEGER PRIMARY KEY", "letters(id BIGSERIAL PRIMARY KEY")
    if sql.startswith("INSERT OR IGNORE INTO"):
        sql = sql.replace("INSERT OR IGNORE", "INSERT", 1) + " ON CONFLICT DO NOTHING"
    if sql.startswith("INSERT OR REPLACE INTO"):
        key, fields = UPSERTS[sql.split()[4]]
        updates = ",".join(f"{field}=excluded.{field}" for field in fields.split())
        sql = sql.replace("INSERT OR REPLACE", "INSERT", 1)
        sql += f" ON CONFLICT ({key}) DO UPDATE SET {updates}"
    sql = sql.replace("teacher IS ?", "teacher IS NOT DISTINCT FROM ?")
    sql = sql.replace("? IS NULL", "CAST(? AS TEXT) IS NULL")
    sql = sql.replace("CAST(stamp/86400 AS INTEGER)", "floor(stamp/86400)::integer")
    return sql.replace("%", "%%").replace("?", "%s")


class Database:
    def __init__(self, raw):
        self.raw = raw

    def commit(self):
        self.raw.commit()

    def execute(self, sql, args=()):
        values = tuple(int(v) if isinstance(v, bool) else v for v in args)
        try:
            return self.raw.execute(translate(sql), values)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError("Constraint violation") from exc

    def executemany(self, sql, args):
        with self.raw.cursor() as cursor:
            cursor.executemany(translate(sql), args)

    def executescript(self, script):
        for sql in script.split(";"):
            if sql.strip():
                self.execute(sql)
