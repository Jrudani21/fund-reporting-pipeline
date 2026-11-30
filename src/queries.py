"""Query loading and execution helpers."""

import re
import sqlite3
from pathlib import Path

import pandas as pd


REPO = Path(__file__).resolve().parents[1]


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Return a read-only connection to the SQLite database.

    Raises sqlite3.OperationalError if the file does not exist.
    Never creates the file.
    """
    resolved = Path(db_path).resolve()
    uri = resolved.as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def load_queries(path: Path = REPO / "database" / "reporting_queries.sql") -> dict[str, str]:
    """Load named queries from a SQL file.

    The file is split on lines matching `-- name: <key>`.
    Text before the first marker is ignored.
    Each query's SQL is the text up to the next marker, stripped,
    with a trailing ';' removed.
    """
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(r"^--[ \t]*name:[ \t]*(.*)$", re.MULTILINE)
    matches = list(pattern.finditer(text))

    if not matches:
        return {}

    queries: dict[str, str] = {}
    for i, match in enumerate(matches):
        key = match.group(1).strip()
        if not key:
            raise ValueError("Empty query name")
        if key in queries:
            raise ValueError(f"Duplicate query name: {key}")

        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        sql = text[start:end].strip()
        if sql.endswith(";"):
            sql = sql[:-1].strip()
        if not sql:
            raise ValueError(f"Empty SQL body for query: {key}")

        queries[key] = sql

    return queries


def run_query(conn: sqlite3.Connection, name: str, params: dict) -> pd.DataFrame:
    """Execute a named query with the given parameters."""
    queries = load_queries()
    return pd.read_sql_query(queries[name], conn, params=params)
