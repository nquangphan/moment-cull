import contextlib
import sqlite3
from pathlib import Path
from threading import RLock


class Database:
    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self.db = sqlite3.connect(directory / "catalog.sqlite3", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("foldcase",1,lambda value: value.casefold() if value else "",deterministic=True)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=5000")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        migrations = ["001_initial.sql", "002_file_and_context.sql", "003_similarity.sql", "004_smart_culling.sql"]
        if version > len(migrations):
            raise RuntimeError(f"Unsupported catalog version {version}")
        if 0 < version < 4:
            backup_path = directory / f"catalog-before-v4-v{version}.sqlite3"
            if not backup_path.exists():
                temporary = backup_path.with_suffix(".tmp")
                backup = sqlite3.connect(temporary)
                try:
                    self.db.backup(backup)
                finally:
                    backup.close()
                temporary.replace(backup_path)
        for name in migrations[version:]:
            migration = Path(__file__).with_name(name).read_text()
            try:
                self.db.executescript(f"BEGIN IMMEDIATE;\n{migration}\nCOMMIT;")
            except sqlite3.Error as exc:
                self.db.rollback()
                self.db.close()
                raise RuntimeError(f"Catalog migration {name} failed: {exc}") from exc

    @contextlib.contextmanager
    def write(self):
        with self.lock, self.db:
            yield self.db

    def rows(self, sql, args=()):
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, args)]

    def one(self, sql, args=()):
        return next(iter(self.rows(sql, args)), None)
