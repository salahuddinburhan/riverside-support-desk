import os
import threading
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.types.json import Jsonb

load_dotenv(Path(__file__).parent.parent / ".env")

SCHEMA = os.environ.get("DATABASE_SCHEMA", "riverside")
TABLES = {
    "customers": {
        "email": "text primary key",
        "name": "text not null",
        "password_hash": "text not null",
        "created_at": "bigint",
        "last_reset_request": "double precision",
        "reset": "jsonb",
        "browsers": "jsonb",
        "ai_consent": "jsonb",
        "seed": "boolean",
    },
    "staff": {
        "staff_id": "text primary key",
        "name": "text not null",
        "password_hash": "text not null",
        "active": "boolean",
    },
    "orders": {
        "order_id": "text primary key",
        "customer_name": "text not null",
        "customer_email": "text not null",
        "item": "text not null",
        "amount_rm": "double precision not null",
        "status": "text not null",
        "ordered_days_ago": "integer",
        "delivered_days_ago": "integer",
        "tracking": "text",
        "owner_deleted": "boolean",
        "anonymous": "boolean",
    },
    "tickets": {
        "ticket_id": "text primary key",
        "title": "text",
        "email": "text",
        "text": "text",
        "category": "text",
        "status": "text",
        "ai_consent": "boolean",
        "notice_version": "text",
        "handled_by": "text",
        "created_at": "text",
        "updated_at": "text",
        "completed_at": "text",
        "draft": "text",
        "review_reasons": "jsonb",
        "thread_id": "text",
        "result": "text",
        "reply": "text",
        "note": "text",
        "sending": "boolean",
        "server": "jsonb",
        "check_before_resending": "boolean",
        "account_deleted": "boolean",
    },
    "app_state": {"name": "text primary key", "content": "text not null"},
}
DEFAULTS = {
    "customers": {"browsers": []},
    "staff": {"active": False},
    "orders": {"owner_deleted": False, "anonymous": False},
    "tickets": {"status": "new", "category": "uncategorised", "draft": "", "review_reasons": [], "ai_consent": False},
}
_ready, _lock = set(), threading.Lock()


class DatabaseError(Exception):
    pass


def url() -> str:
    value = os.environ.get("DATABASE_URL", "").strip()
    if not value:
        raise DatabaseError("Set DATABASE_URL in .env.")
    return value


def connect():
    connection = psycopg.connect(url(), options=f"-c search_path={SCHEMA}", connect_timeout=10)
    key = (url(), SCHEMA)
    if key not in _ready:
        with _lock:
            if key not in _ready:
                create_tables(connection)
                _ready.add(key)
    return connection


def create_tables(connection) -> None:
    with connection.transaction():
        connection.execute(f'create schema if not exists "{SCHEMA}"')
        for table, columns in TABLES.items():
            spec = ", ".join(f"{name} {kind}" for name, kind in columns.items())
            connection.execute(f"create table if not exists {table} (position bigserial, {spec})")


def _plain(table, row) -> dict:
    defaults = DEFAULTS.get(table, {})
    return {k: defaults.get(k) if v is None else v for k, v in row.items() if k != "position"}


def _rows(connection, table) -> list[dict]:
    cursor = connection.cursor(row_factory=psycopg.rows.dict_row)
    return [_plain(table, row) for row in cursor.execute(f"select * from {table} order by position")]


def load(table: str) -> list[dict]:
    with connect() as connection:
        return _rows(connection, table)


def _insert(connection, table, rows) -> None:
    columns = TABLES[table]
    for row in rows:
        unknown = set(row) - set(columns)
        if unknown:
            raise DatabaseError(f"{table} has no column {', '.join(sorted(unknown))}")
        names = [name for name in columns if name in row]
        values = [Jsonb(row[n]) if "jsonb" in columns[n] and row[n] is not None else row[n] for n in names]
        holes = ", ".join(["%s"] * len(names))
        connection.execute(f"insert into {table} ({', '.join(names)}) values ({holes})", values)


def change(table: str, edit):
    with connect() as connection, connection.transaction():
        connection.execute(f"lock table {table} in exclusive mode")
        data = _rows(connection, table)
        result = edit(data)
        connection.execute(f"delete from {table}")
        _insert(connection, table, data)
        return result


def replace(table: str, rows: list[dict]) -> None:
    def edit(data):
        data[:] = rows

    change(table, edit)


def add_missing(table: str, rows: list[dict]) -> int:
    key = next(name for name, kind in TABLES[table].items() if "primary key" in kind)

    def edit(data):
        have = {row[key] for row in data}
        new = [row for row in rows if row[key] not in have]
        data.extend(new)
        return len(new)

    return change(table, edit)


def get_text(name: str) -> str | None:
    row = next((r for r in load("app_state") if r["name"] == name), None)
    return row["content"] if row else None


def set_text(name: str, content: str) -> None:
    def edit(data):
        data[:] = [r for r in data if r["name"] != name] + [{"name": name, "content": content}]

    change("app_state", edit)


def clear_all() -> None:
    with connect() as connection, connection.transaction():
        connection.execute(f"truncate {', '.join(TABLES)} restart identity")
