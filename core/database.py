"""
مدير قاعدة بيانات SQLite.
- جداول النظام (users, atoms, triplets_v2, alerts_log, waiting_trades)
- جداول التداول (connection_profiles, assets, triplets, price_data, cot_data)
- تشفير كلمات المرور تلقائياً.
"""
import sqlite3
from datetime import datetime
from contextlib import contextmanager
import os
import math

from config import settings
from core.crypto import encrypt_password, decrypt_password, is_legacy_cipher

SCHEMA = """
CREATE TABLE IF NOT EXISTS connection_profiles (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL UNIQUE,
    login         INTEGER NOT NULL,
    server        TEXT    NOT NULL,
    terminal_path TEXT,
    save_password INTEGER NOT NULL DEFAULT 0,
    password      TEXT,
    created_at    TEXT    NOT NULL,
    last_used     TEXT
);

CREATE TABLE IF NOT EXISTS assets (
    symbol     TEXT PRIMARY KEY,
    category   TEXT,
    path       TEXT,
    digits     INTEGER,
    volatility REAL,
    bars       INTEGER,
    timeframe  TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT DEFAULT 'admin',
    created_at    TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS triplets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol_a    TEXT NOT NULL,
    symbol_b    TEXT NOT NULL,
    symbol_c    TEXT NOT NULL,
    timeframe   TEXT,
    primary_m   TEXT,
    score       REAL,
    pearson_avg REAL, spearman_avg REAL, kendall_avg REAL,
    pearson_ab REAL, pearson_ac REAL, pearson_bc REAL,
    spearman_ab REAL, spearman_ac REAL, spearman_bc REAL,
    kendall_ab REAL, kendall_ac REAL, kendall_bc REAL,
    created_at  TEXT,
    UNIQUE(symbol_a, symbol_b, symbol_c, timeframe)
);

CREATE TABLE IF NOT EXISTS price_data (
    symbol      TEXT NOT NULL,
    timeframe   TEXT NOT NULL,
    bar_time    TEXT NOT NULL,
    open        REAL, high REAL, low REAL, close REAL,
    tick_volume INTEGER,
    PRIMARY KEY (symbol, timeframe, bar_time)
);
CREATE INDEX IF NOT EXISTS idx_price_sym_tf ON price_data(symbol, timeframe);

CREATE TABLE IF NOT EXISTS cot_data (
    code        TEXT NOT NULL,
    atom        TEXT,
    report_date TEXT NOT NULL,
    oi          REAL,
    nc_long     REAL, nc_short  REAL,
    comm_long   REAL, comm_short REAL,
    net_nc      REAL,
    updated_at  TEXT,
    PRIMARY KEY (code, report_date)
);

CREATE TABLE IF NOT EXISTS atoms (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT UNIQUE,
    category       TEXT,
    yahoo_ticker   TEXT,
    mt5_symbol     TEXT,
    cot_code       TEXT,
    cot_asset_name TEXT
);

CREATE TABLE IF NOT EXISTS triplets_v2 (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    atom_a_id         INTEGER REFERENCES atoms(id),
    atom_b_id         INTEGER REFERENCES atoms(id),
    atom_c_id         INTEGER REFERENCES atoms(id),
    score             REAL,
    primary_timeframe TEXT DEFAULT 'H1',
    created_at        TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS alerts_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    triplet_id  INTEGER,
    symbol      TEXT,
    from_signal INTEGER,
    to_signal   INTEGER,
    confidence  REAL,
    created_at  TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS waiting_trades (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol           TEXT NOT NULL,
    expected_dir     TEXT NOT NULL,
    big_confidence   REAL,
    small_confidence REAL,
    triplet_symbols  TEXT,
    status           TEXT DEFAULT 'waiting',
    created_at       TEXT DEFAULT (datetime('now')),
    confirmed_at     TEXT
);
"""

class Database:
    def __init__(self, db_path=None):
        self.db_path = str(db_path or settings.DB_PATH)
        self._init_schema()
        self.migrate_plaintext_passwords()
        self.migrate_legacy_ciphers()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self):
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    def execute(self, query, params=None):
        with self._conn() as conn:
            conn.execute(query, params or ())

    def fetchone(self, query, params=None):
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(query, params or ())
            row = cur.fetchone()
            return dict(row) if row else None

    def fetchall(self, query, params=None):
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(query, params or ())
            return [dict(row) for row in cur.fetchall()]

    def migrate_plaintext_passwords(self):
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT name, password FROM connection_profiles WHERE save_password = 1 AND password IS NOT NULL"
            ).fetchall()
            for r in rows:
                pw = r["password"]
                if not pw.startswith('gAAAA'):  
                    encrypted = encrypt_password(pw)
                    conn.execute(
                        "UPDATE connection_profiles SET password = ? WHERE name = ?",
                        (encrypted, r["name"])
                    )

    def migrate_legacy_ciphers(self):
        """إعادة تشفير القيم المخزّنة بالمفتاح القديم (machine-id) بالمفتاح الجديد."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT name, password FROM connection_profiles WHERE save_password = 1 AND password IS NOT NULL"
            ).fetchall()
            for r in rows:
                pw = r["password"]
                if pw and is_legacy_cipher(pw):
                    try:
                        plain = decrypt_password(pw)
                        conn.execute(
                            "UPDATE connection_profiles SET password = ? WHERE name = ?",
                            (encrypt_password(plain), r["name"]),
                        )
                    except Exception:
                        pass  # قيمة تالفة — تُترك كما هي ويتعامل معها _decrypt_row

    def _decrypt_row(self, row_dict):
        if row_dict.get("save_password") == 1 and row_dict.get("password"):
            try:
                row_dict["password"] = decrypt_password(row_dict["password"])
            except Exception:
                row_dict["password"] = None
        return row_dict

    def save_profile(self, name, login, server, terminal_path=None, password=None, save_password=False):
        now = datetime.now().isoformat(timespec="seconds")
        stored_pw = None
        if save_password and password:
            stored_pw = encrypt_password(password)
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO connection_profiles
                   (name, login, server, terminal_path, save_password, password, created_at, last_used)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(name) DO UPDATE SET
                       login=excluded.login, server=excluded.server,
                       terminal_path=excluded.terminal_path, save_password=excluded.save_password,
                       password=excluded.password, last_used=excluded.last_used""",
                (name, int(login), server, terminal_path, 1 if save_password else 0, stored_pw, now, now)
            )

    def list_profiles(self):
        rows = self.fetchall("SELECT * FROM connection_profiles ORDER BY last_used DESC")
        return [self._decrypt_row(r) for r in rows]

    def get_profile(self, name):
        row = self.fetchone("SELECT * FROM connection_profiles WHERE name=?", (name,))
        return self._decrypt_row(row) if row else None

    def delete_profile(self, name):
        self.execute("DELETE FROM connection_profiles WHERE name=?", (name,))

    def touch_profile(self, name):
        now = datetime.now().isoformat(timespec="seconds")
        self.execute("UPDATE connection_profiles SET last_used=? WHERE name=?", (now, name))

    def save_assets(self, assets, timeframe):
        now = datetime.now().isoformat(timespec="seconds")
        with self._conn() as conn:
            conn.execute("DELETE FROM assets")
            conn.executemany(
                """INSERT INTO assets (symbol, category, path, digits, volatility, bars, timeframe, updated_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                [(a["symbol"], a.get("category"), a.get("path"), a.get("digits"),
                  a.get("volatility"), a.get("bars"), timeframe, now) for a in assets]
            )

    def list_assets(self, category=None):
        q = "SELECT * FROM assets"
        params = ()
        if category:
            q += " WHERE category = ?"
            params = (category,)
        q += " ORDER BY volatility DESC"
        return self.fetchall(q, params)

    def save_triplets(self, triplets, timeframe):
        now = datetime.now().isoformat(timespec="seconds")
        cols = ("symbol_a symbol_b symbol_c timeframe primary_m score "
                "pearson_avg spearman_avg kendall_avg "
                "pearson_ab pearson_ac pearson_bc "
                "spearman_ab spearman_ac spearman_bc "
                "kendall_ab kendall_ac kendall_bc created_at").split()
        placeholders = ",".join("?" * len(cols))
        with self._conn() as conn:
            conn.execute("DELETE FROM triplets WHERE timeframe = ?", (timeframe,))
            rows = []
            for t in triplets:
                rows.append((
                    t["symbol_a"], t["symbol_b"], t["symbol_c"], timeframe,
                    t["primary"], t["score"],
                    t["pearson_avg"], t["spearman_avg"], t["kendall_avg"],
                    t["pearson_ab"], t["pearson_ac"], t["pearson_bc"],
                    t["spearman_ab"], t["spearman_ac"], t["spearman_bc"],
                    t["kendall_ab"], t["kendall_ac"], t["kendall_bc"], now
                ))
            conn.executemany(
                f"INSERT OR REPLACE INTO triplets ({','.join(cols)}) VALUES ({placeholders})", rows)

    def list_triplets(self, timeframe=None, limit=300):
        q = "SELECT * FROM triplets"
        params = []
        if timeframe:
            q += " WHERE timeframe = ?"
            params.append(timeframe)
        q += " ORDER BY score DESC LIMIT ?"
        params.append(limit)
        return self.fetchall(q, params)

    def save_price_data(self, symbol, timeframe, df):
        rows = []
        for _, r in df.iterrows():
            rows.append((
                symbol, timeframe, str(r["time"]),
                float(r.get("open", 0)), float(r.get("high", 0)),
                float(r.get("low", 0)), float(r.get("close", 0)),
                int(r.get("tick_volume", 0))
            ))
        with self._conn() as conn:
            conn.executemany(
                """INSERT OR REPLACE INTO price_data
                   (symbol, timeframe, bar_time, open, high, low, close, tick_volume)
                   VALUES (?,?,?,?,?,?,?,?)""", rows)
        return len(rows)

    def price_count(self, symbol, timeframe):
        row = self.fetchone(
            "SELECT COUNT(*) FROM price_data WHERE symbol=? AND timeframe=?",
            (symbol, timeframe))
        return row['COUNT(*)'] if row else 0

    def load_price_data(self, symbol, timeframe):
        return self.fetchall(
            """SELECT bar_time, open, high, low, close, tick_volume
               FROM price_data WHERE symbol=? AND timeframe=?
               ORDER BY bar_time""",
            (symbol, timeframe))

    def save_cot_data(self, code, atom, df):
        now = datetime.now().isoformat(timespec="seconds")
        rows = []
        for _, r in df.iterrows():
            rows.append((
                str(code), atom, r["report_date"],
                _num(r.get("oi")), _num(r.get("nc_long")), _num(r.get("nc_short")),
                _num(r.get("comm_long")), _num(r.get("comm_short")),
                _num(r.get("net_nc")), now
            ))
        with self._conn() as conn:
            conn.executemany(
                """INSERT OR REPLACE INTO cot_data
                   (code, atom, report_date, oi, nc_long, nc_short,
                    comm_long, comm_short, net_nc, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""", rows)
        return len(rows)

    def cot_count(self, code):
        row = self.fetchone("SELECT COUNT(*) FROM cot_data WHERE code=?", (str(code),))
        return row['COUNT(*)'] if row else 0

    def load_cot_data(self, code):
        return self.fetchall(
            "SELECT * FROM cot_data WHERE code=? ORDER BY report_date",
            (str(code),))

    def save_waiting_trade(self, symbol, expected_dir, big_conf, small_conf, triplet_symbols):
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO waiting_trades (symbol, expected_dir, big_confidence, small_confidence, triplet_symbols) VALUES (?,?,?,?,?)",
                (symbol, expected_dir, big_conf, small_conf, triplet_symbols)
            )
            return conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    def get_waiting_trades(self, status='waiting'):
        return self.fetchall(
            "SELECT * FROM waiting_trades WHERE status=? ORDER BY created_at DESC",
            (status,)
        )

    def update_waiting_trade_status(self, trade_id, new_status):
        now = datetime.now().isoformat(timespec="seconds")
        if new_status == 'confirmed':
            self.execute(
                "UPDATE waiting_trades SET status=?, confirmed_at=? WHERE id=?",
                (new_status, now, trade_id)
            )
        else:
            self.execute(
                "UPDATE waiting_trades SET status=? WHERE id=?",
                (new_status, trade_id)
            )

    def delete_waiting_trade(self, trade_id):
        self.execute("DELETE FROM waiting_trades WHERE id=?", (trade_id,))

def _num(v):
    try:
        if v is None:
            return None
        return float(v)
    except (TypeError, ValueError):
        return None