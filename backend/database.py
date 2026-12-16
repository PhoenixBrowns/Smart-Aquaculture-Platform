import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[1] / 'data' / 'aquamonitor.db'


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def db_path():
    return Path(os.getenv('AQUA_DB_PATH', str(DEFAULT_DB)))


@contextmanager
def connect(path=None):
    """open a connection, commit or roll back, and close it"""
    p = Path(path) if path is not None else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(p, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    db.execute('PRAGMA synchronous = FULL')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def migrate(path=None):
    """apply migration 001 once, transactionally"""
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)')
        if db.execute('SELECT 1 FROM schema_migrations WHERE version=1').fetchone():
            return
        sql = (Path(__file__).parent / 'migrations' / '001_initial.sql').read_text(encoding='utf-8')
        #execute statements individually to keep the transaction open
        statement = ''
        for line in sql.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                db.execute(statement)
                statement = ''
        if statement.strip():
            raise RuntimeError('Incomplete migration statement')
        db.execute('INSERT INTO schema_migrations VALUES (1, ?)', (utc_now(),))
