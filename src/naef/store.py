"""SQLite store (thread-safe via a lock; WAL for concurrent readers)."""
import json, os, re, sqlite3, threading
SCHEMA = os.path.join(os.path.dirname(__file__), "schema_sqlite.sql")

class DB:
    def __new__(cls, path):
        # DATABASE_URL set (e.g. Neon): data is kept in PostgreSQL and survives restarts
        return object.__new__(PG if os.environ.get("DATABASE_URL") else cls)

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

PKS = {"users": "user_id", "experiments": "experiment_id", "field_sessions": "id"}
NOW = "to_char(now() at time zone 'utc','YYYY-MM-DD HH24:MI:SS')"

def pg_schema():
    s = re.sub(r"--[^\n]*|PRAGMA[^\n]*", "", open(SCHEMA).read())
    s = s.replace("INTEGER PRIMARY KEY", "BIGSERIAL PRIMARY KEY").replace("REAL", "DOUBLE PRECISION").replace("INTEGER", "BIGINT").replace("CURRENT_TIMESTAMP", "(" + NOW + ")")
    return s + ";CREATE OR REPLACE FUNCTION round(double precision, int) RETURNS double precision LANGUAGE sql IMMUTABLE AS 'SELECT round($1::numeric,$2)::double precision'"

def pg_sql(sql):
    sql = re.sub(r"julianday\((\w+)\)", r"(extract(epoch from \1::timestamptz)/86400.0)", sql)
    sql = sql.replace("%", "%%").replace("?", "%s")
    if sql.startswith("INSERT OR REPLACE INTO results("):
        cols = sql[sql.index("(") + 1:sql.index(")")].split(",")
        sql = sql.replace("OR REPLACE ", "") + " ON CONFLICT(run_id) DO UPDATE SET " + ",".join(f"{c}=excluded.{c}" for c in cols[1:])
    return sql

class PG(DB):
    def __init__(self, path):
        self.path, self.lock, self.c = path, threading.RLock(), None
        self._run(lambda c: c.execute(pg_schema()))

    def _run(self, fn):
        import psycopg
        from psycopg.rows import dict_row
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.c is None or self.c.closed:
                        self.c = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row, prepare_threshold=None)
                        from psycopg.types.numeric import FloatLoader
                        self.c.adapters.register_loader("numeric", FloatLoader)  # SUM/AVG as plain numbers
                    return fn(self.c)
                except psycopg.OperationalError:  # Neon closes idle connections: reconnect once
                    self.c = None
                    if attempt == 2: raise

    def q(self, sql, a=()):
        return self._run(lambda c: [dict(r) for r in c.execute(pg_sql(sql), tuple(a)).fetchall()])

    def x(self, sql, a=()):
        m = re.match(r"INSERT INTO (\w+)", sql); pk = m and PKS.get(m.group(1))
        def go(c):
            cur = c.execute(pg_sql(sql) + (f" RETURNING {pk}" if pk else ""), tuple(a))
            return cur.fetchone()[pk] if pk else None
        return self._run(go)

    def many(self, sql, rows):
        rows = [tuple(r) for r in rows]
        def go(c):
            with c.transaction(), c.cursor() as cur: cur.executemany(pg_sql(sql), rows)
        self._run(go)

    def backup(self, dest):
        raise RuntimeError("Using PostgreSQL: use your database provider's backup or the CSV export")
