"""SQLite store (thread-safe via a lock; WAL for concurrent readers)."""
import json, os, sqlite3, threading
SCHEMA = os.path.join(os.path.dirname(__file__), "schema_sqlite.sql")

class DB:
    def __init__(self, path):
        d = os.path.dirname(path)
        if d: os.makedirs(d, exist_ok=True)
        self.path, self.lock = path, threading.RLock()
        self.c = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL"); self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(open(SCHEMA).read())

    def q(self, sql, a=()):
        with self.lock:
            return [dict(r) for r in self.c.execute(sql, a).fetchall()]

    def one(self, sql, a=()):
        r = self.q(sql, a); return r[0] if r else None

    def x(self, sql, a=()):
        with self.lock:
            return self.c.execute(sql, a).lastrowid

    def many(self, sql, rows):
        with self.lock:
            self.c.execute("BEGIN")
            try:
                self.c.executemany(sql, rows); self.c.execute("COMMIT")
            except Exception:
                self.c.execute("ROLLBACK"); raise

    def log(self, level, component, message):
        self.x("INSERT INTO system_logs(level,component,message) VALUES(?,?,?)", (level, component, message))

    def audit(self, user, action, obj=None, detail=None):
        self.x("INSERT INTO audit_log(username,action,object,detail) VALUES(?,?,?,?)", (user, action, obj, json.dumps(detail) if detail is not None else None))

    def setting(self, key, default=None):
        r = self.one("SELECT value FROM settings WHERE key=?", (key,)); return json.loads(r["value"]) if r else default

    def set_setting(self, key, value):
        self.x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    def backup(self, dest):
        with self.lock:
            b = sqlite3.connect(dest); self.c.backup(b); b.close()
