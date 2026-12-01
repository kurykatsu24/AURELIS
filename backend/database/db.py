import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash

# Ensures the database file is created inside the backend/database folder
DB_PATH = os.path.join(os.path.dirname(__file__), 'aurelis.db')
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), 'schema.sql')

def get_db_connection():
    """Hardened connection with WAL mode to prevent database lockups."""
    conn = sqlite3.connect(DB_PATH, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn

def init_db():
    with get_db_connection() as conn:
        with open(SCHEMA_PATH, 'r') as f:
            conn.executescript(f.read())
        conn.execute("""
            CREATE TABLE IF NOT EXISTS device_registry (
                mac_address TEXT PRIMARY KEY,
                custom_name TEXT,
                device_type TEXT,
                is_trusted INTEGER DEFAULT 0,
                last_hostname TEXT,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'admin',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Safe column migration so existing aurelis.db files keep all historical rows
        ping_cols = [row[1] for row in conn.execute("PRAGMA table_info(ping_logs)").fetchall()]
        if "probe_method" not in ping_cols:
            conn.execute("ALTER TABLE ping_logs ADD COLUMN probe_method TEXT DEFAULT 'ICMP'")
        conn.commit()

def log_scan(devices):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO network_scans (discovered_count) VALUES (?)", (len(devices),))
        scan_id = cursor.lastrowid
        
        # Batch insert using executemany for atomic, minimal lock holding time
        device_rows = [
            (scan_id, dev.get('ip_address'), dev.get('mac_address'), dev.get('hostname'), dev.get('status'))
            for dev in devices
        ]
        cursor.executemany(
            "INSERT INTO device_history (scan_id, ip_address, mac_address, hostname, status) VALUES (?, ?, ?, ?, ?)",
            device_rows
        )
        conn.commit()

def log_ping(ip_address, status, loss, latency, probe_method="ICMP"):
    with get_db_connection() as conn:
        conn.execute(
            "INSERT INTO ping_logs (ip_address, status, packet_loss_percent, avg_latency_ms, probe_method) VALUES (?, ?, ?, ?, ?)",
            (ip_address, status, loss, latency, (probe_method or "ICMP").upper())
        )
        conn.commit()

def get_recent_scans(limit=15):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, timestamp, discovered_count FROM network_scans ORDER BY timestamp DESC LIMIT ?",
            (limit,)
        )
        return [dict(row) for row in cursor.fetchall()]

def get_recent_pings(limit=15):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, timestamp, ip_address, status, packet_loss_percent, avg_latency_ms,
                   COALESCE(probe_method, 'ICMP') AS probe_method
            FROM ping_logs
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (limit,)
        )
        return [dict(row) for row in cursor.fetchall()]

def clear_all_history():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM device_history")
        cursor.execute("DELETE FROM network_scans")
        cursor.execute("DELETE FROM ping_logs")
        try:
            cursor.execute("DELETE FROM sqlite_sequence WHERE name IN ('network_scans', 'ping_logs', 'device_history')")
        except sqlite3.OperationalError:
            pass
        conn.commit()

def get_all_scans_for_export():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, timestamp, discovered_count FROM network_scans ORDER BY timestamp DESC")
        return [dict(row) for row in cursor.fetchall()]

def get_all_pings_for_export():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT timestamp, ip_address, status, packet_loss_percent, avg_latency_ms,
                   COALESCE(probe_method, 'ICMP') AS probe_method
            FROM ping_logs
            ORDER BY timestamp DESC
            """
        )
        return [dict(row) for row in cursor.fetchall()]

def get_latest_scan_devices():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM network_scans ORDER BY timestamp DESC LIMIT 1")
        row = cursor.fetchone()
        if not row:
            return []
        scan_id = row['id']
        cursor.execute("SELECT ip_address, mac_address, hostname, status FROM device_history WHERE scan_id = ?", (scan_id,))
        return [dict(r) for r in cursor.fetchall()]

def get_network_statistics():
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            WITH RecentPings AS (
                SELECT ip_address, avg_latency_ms, packet_loss_percent,
                       COALESCE(probe_method, 'ICMP') AS probe_method,
                       ROW_NUMBER() OVER(PARTITION BY ip_address ORDER BY timestamp DESC, id DESC) as rn
                FROM ping_logs
            )
            SELECT ip_address,
                   COUNT(*) as total_tests,
                   ROUND(AVG(avg_latency_ms), 1) as avg_latency,
                   ROUND(MAX(avg_latency_ms), 1) as max_latency,
                   ROUND(AVG(packet_loss_percent), 1) as avg_packet_loss,
                   MAX(CASE WHEN rn = 1 THEN probe_method END) as latest_probe_method
            FROM RecentPings
            WHERE rn <= 50
            GROUP BY ip_address
            ORDER BY avg_latency DESC
        """)
        return [dict(row) for row in cursor.fetchall()]

def get_ping_trend_for_ip(ip_address, limit=25):
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT timestamp, avg_latency_ms, packet_loss_percent,
                   COALESCE(probe_method, 'ICMP') AS probe_method
            FROM ping_logs
            WHERE ip_address = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT ?
        """, (ip_address, limit))
        return [dict(row) for row in cursor.fetchall()]

def get_device_registry_map():
    """Returns dict keyed by lowercase MAC address plus trusted hostname lookup."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT mac_address, custom_name, device_type, is_trusted, last_hostname FROM device_registry")
        by_mac = {}
        by_hostname = {}
        for row in cursor.fetchall():
            item = dict(row)
            by_mac[item["mac_address"].lower()] = item
            if item["is_trusted"] and item["last_hostname"] and item["last_hostname"] != "Unknown":
                by_hostname[item["last_hostname"].lower()] = item
        return by_mac, by_hostname


def upsert_device_registry(mac_address, custom_name=None, device_type=None, is_trusted=False, last_hostname=None):
    mac_clean = mac_address.strip().lower()
    clean_alias = custom_name.strip() if custom_name and custom_name.strip() else None
    clean_type = device_type if device_type and device_type != "auto" else None
    with get_db_connection() as conn:
        conn.execute("""
            INSERT INTO device_registry (mac_address, custom_name, device_type, is_trusted, last_hostname, updated_at)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(mac_address) DO UPDATE SET
                custom_name = excluded.custom_name,
                device_type = excluded.device_type,
                is_trusted = excluded.is_trusted,
                last_hostname = COALESCE(excluded.last_hostname, device_registry.last_hostname),
                updated_at = CURRENT_TIMESTAMP
        """, (mac_clean, clean_alias, clean_type, 1 if is_trusted else 0, last_hostname))
        conn.commit()

def get_persistent_inventory():
    """Returns the latest known state of every unique MAC address discovered across scans."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            WITH RankedDevices AS (
                SELECT
                    dh.ip_address,
                    dh.mac_address,
                    dh.hostname,
                    dh.status,
                    ns.timestamp AS last_seen,
                    ROW_NUMBER() OVER (
                        PARTITION BY LOWER(dh.mac_address)
                        ORDER BY dh.id DESC
                    ) AS rn
                FROM device_history dh
                LEFT JOIN network_scans ns ON dh.scan_id = ns.id
                WHERE dh.mac_address IS NOT NULL
                  AND dh.mac_address != ''
                  AND dh.mac_address != 'N/A'
            )
            SELECT
                rd.ip_address,
                rd.mac_address,
                COALESCE(dr.custom_name, rd.hostname, dr.last_hostname, 'Unknown') AS hostname,
                rd.hostname AS raw_hostname,
                dr.custom_name,
                dr.device_type,
                COALESCE(dr.is_trusted, 0) AS is_trusted,
                rd.status,
                rd.last_seen
            FROM RankedDevices rd
            LEFT JOIN device_registry dr ON LOWER(rd.mac_address) = LOWER(dr.mac_address)
            WHERE rd.rn = 1
            ORDER BY rd.last_seen DESC
        """)
        return [dict(row) for row in cursor.fetchall()]


def delete_inventory_device(mac_address):
    """Removes a stale/offline device from persistent inventory history and registry."""
    mac_clean = mac_address.strip().lower()
    with get_db_connection() as conn:
        conn.execute("DELETE FROM device_history WHERE LOWER(mac_address) = ?", (mac_clean,))
        conn.execute("DELETE FROM device_registry WHERE LOWER(mac_address) = ?", (mac_clean,))
        conn.commit()


def delete_ping_logs_for_ip(ip_address):
    """Deletes all ping diagnostic logs for a target IP (syncs Host Stats & Recent Pings)."""
    ip_clean = ip_address.strip()
    with get_db_connection() as conn:
        cursor = conn.execute("DELETE FROM ping_logs WHERE ip_address = ?", (ip_clean,))
        deleted_count = cursor.rowcount
        conn.commit()
        return deleted_count


def has_admin_user() -> bool:
    """Returns True once the initial root admin account has been claimed."""
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"
        ).fetchone()
        return row is not None


def create_admin_user(username: str, password: str) -> dict:
    """One-time first-boot root admin creation."""
    clean_user = (username or "").strip()
    if len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    if has_admin_user():
        raise ValueError("Root administrator has already been initialized.")

    pw_hash = generate_password_hash(password)
    with get_db_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'admin')",
            (clean_user, pw_hash)
        )
        conn.commit()
        return {"id": cursor.lastrowid, "username": clean_user, "role": "admin"}


def verify_admin_credentials(username: str, password: str) -> dict | None:
    """Validates admin credentials against SQLite and returns user metadata."""
    clean_user = (username or "").strip()
    if not clean_user or not password:
        return None
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, role FROM users WHERE LOWER(username) = LOWER(?) AND role = 'admin'",
            (clean_user,)
        ).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            return {"id": row["id"], "username": row["username"], "role": row["role"]}
    return None


def update_admin_password(username: str, current_password: str, new_password: str) -> bool:
    """Rotates the administrator password after verifying the existing password."""
    if not new_password or len(new_password) < 6:
        raise ValueError("New password must be at least 6 characters.")
    user = verify_admin_credentials(username, current_password)
    if not user:
        return False
    new_hash = generate_password_hash(new_password)
    with get_db_connection() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (new_hash, user["id"])
        )
        conn.commit()
    return True