"""Read-only database connection helper."""

import sqlite3
from pathlib import Path


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Return a read-only connection to the SQLite database.

    Raises sqlite3.OperationalError if the file does not exist.
    Never creates the file.
    """
    resolved = Path(db_path).resolve()
    uri = resolved.as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)
