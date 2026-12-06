"""Safe online SQLite backup utility for LearnMate AI 2.0."""
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def backup_database(source_path: str | None = None, backup_dir: str = "backups") -> Path:
    src = Path(source_path or os.getenv("LEARNMATE_DB_PATH", "learnmate.db")).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Database file not found: {src}")

    out_dir = Path(backup_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest = out_dir / f"learnmate_backup_{stamp}.db"

    with sqlite3.connect(src) as src_conn, sqlite3.connect(dest) as dst_conn:
        src_conn.backup(dst_conn)
    return dest


if __name__ == "__main__":
    created = backup_database()
    print(f"Backup created: {created}")
