import sqlite3
from pathlib import Path


def _load_extension(conn: sqlite3.Connection) -> None:
    try:
        import sqlite_vec
    except ImportError as e:
        raise RuntimeError(
            "sqlite-vec not installed. Run: pip install sqlite-vec"
        ) from e
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)


def _run_migrations(conn: sqlite3.Connection) -> None:
    migrations_dir = Path(__file__).parent / "migrations"
    for sql_file in sorted(migrations_dir.glob("*.sql")):
        conn.executescript(sql_file.read_text())


def open_db(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    _load_extension(conn)
    _run_migrations(conn)
    return conn
