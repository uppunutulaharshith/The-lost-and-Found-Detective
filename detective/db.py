"""SQLite persistence layer for TraceMind AI."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "tracemind.db")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                id TEXT PRIMARY KEY,
                report_type TEXT NOT NULL CHECK(report_type IN ('lost', 'found')),
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                image_path TEXT,
                vault_secrets TEXT DEFAULT '',
                location_name TEXT NOT NULL,
                location_detail TEXT DEFAULT '',
                lat REAL NOT NULL,
                lng REAL NOT NULL,
                event_time TEXT NOT NULL,
                reporter_name TEXT NOT NULL,
                reporter_contact TEXT NOT NULL,
                extracted_features TEXT DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'OPEN',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS matches (
                id TEXT PRIMARY KEY,
                lost_item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                found_item_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
                overall_score REAL NOT NULL,
                image_score REAL NOT NULL,
                text_score REAL NOT NULL,
                geo_score REAL NOT NULL,
                time_score REAL NOT NULL,
                score_details TEXT DEFAULT '{}',
                proof_image_path TEXT DEFAULT '',
                anomaly_flags TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'CANDIDATE',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(lost_item_id, found_item_id)
            );

            CREATE TABLE IF NOT EXISTS verifications (
                id TEXT PRIMARY KEY,
                match_id TEXT NOT NULL UNIQUE REFERENCES matches(id) ON DELETE CASCADE,
                questions TEXT NOT NULL DEFAULT '[]',
                claimant_answers TEXT NOT NULL DEFAULT '[]',
                score_breakdown TEXT NOT NULL DEFAULT '[]',
                overall_verdict TEXT NOT NULL DEFAULT 'PENDING',
                confidence REAL NOT NULL DEFAULT 0.0,
                reasoning TEXT DEFAULT '',
                recovery_code TEXT DEFAULT '',
                pickup_pin TEXT DEFAULT '',
                handoff_zone TEXT DEFAULT '',
                handoff_time TEXT DEFAULT '',
                owner_confirmed INTEGER NOT NULL DEFAULT 0,
                finder_confirmed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id TEXT PRIMARY KEY,
                recipient_name TEXT NOT NULL,
                recipient_contact TEXT NOT NULL,
                recipient_role TEXT NOT NULL,
                channel TEXT NOT NULL DEFAULT 'push',
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                match_id TEXT,
                item_id TEXT,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS agent_logs (
                id TEXT PRIMARY KEY,
                agent_name TEXT NOT NULL,
                step_label TEXT NOT NULL,
                action_summary TEXT NOT NULL,
                details TEXT DEFAULT '{}',
                match_id TEXT,
                item_id TEXT,
                severity TEXT NOT NULL DEFAULT 'info',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(verifications)")}
        if "attempts" not in cols:
            conn.execute("ALTER TABLE verifications ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")
    try:
        with get_conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
    except sqlite3.DatabaseError:
        pass


def _row_to_dict(row: sqlite3.Row, json_fields: tuple[str, ...] = ()) -> dict:
    d = dict(row)
    for field in json_fields:
        raw = d.get(field)
        if isinstance(raw, str):
            try:
                d[field] = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                pass
    return d


def get_setting(key: str, default: str = "") -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def list_items(report_type: str | None = None, include_secrets: bool = False) -> list[dict]:
    with get_conn() as conn:
        if report_type:
            rows = conn.execute(
                "SELECT * FROM items WHERE report_type = ? ORDER BY created_at DESC",
                (report_type,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM items ORDER BY created_at DESC").fetchall()

    result = []
    for r in rows:
        item = _row_to_dict(r, ("extracted_features",))
        if not include_secrets and item["report_type"] == "found":
            item["has_vault_secrets"] = bool((item.get("vault_secrets") or "").strip())
            item["vault_secrets"] = "[PROTECTED BY DETECTIVE VAULT]" if item["has_vault_secrets"] else ""
        else:
            item["has_vault_secrets"] = bool((item.get("vault_secrets") or "").strip())
        result.append(item)
    return result


def get_item(item_id: str, include_secrets: bool = False) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row:
        return None
    item = _row_to_dict(row, ("extracted_features",))
    item["has_vault_secrets"] = bool((item.get("vault_secrets") or "").strip())
    if not include_secrets and item["report_type"] == "found":
        item["vault_secrets"] = "[PROTECTED BY DETECTIVE VAULT]" if item["has_vault_secrets"] else ""
    return item


def insert_item(item: dict) -> dict:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO items (
                id, report_type, title, description, category, image_path,
                vault_secrets, location_name, location_detail, lat, lng,
                event_time, reporter_name, reporter_contact, extracted_features,
                status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item["id"],
                item["report_type"],
                item["title"],
                item["description"],
                item["category"],
                item.get("image_path", ""),
                item.get("vault_secrets", ""),
                item["location_name"],
                item.get("location_detail", ""),
                float(item["lat"]),
                float(item["lng"]),
                item["event_time"],
                item["reporter_name"],
                item["reporter_contact"],
                json.dumps(item.get("extracted_features", {})),
                item.get("status", "OPEN"),
                item.get("created_at", utc_now_iso()),
            ),
        )
    return get_item(item["id"], include_secrets=False)


def update_item_status(item_id: str, status: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE items SET status = ? WHERE id = ?", (status, item_id))


def upsert_match(match: dict) -> dict:
    now = utc_now_iso()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id, status, proof_image_path FROM matches WHERE lost_item_id = ? AND found_item_id = ?",
            (match["lost_item_id"], match["found_item_id"]),
        ).fetchone()
        if existing:
            match_id = existing["id"]
            # Preserve progressed workflow statuses if already beyond CANDIDATE
            status = existing["status"] if existing["status"] != "CANDIDATE" else match.get("status", "CANDIDATE")
            proof = match.get("proof_image_path") or existing["proof_image_path"]
            conn.execute(
                """
                UPDATE matches SET
                    overall_score = ?, image_score = ?, text_score = ?,
                    geo_score = ?, time_score = ?, score_details = ?,
                    proof_image_path = ?, anomaly_flags = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    match["overall_score"],
                    match["image_score"],
                    match["text_score"],
                    match["geo_score"],
                    match["time_score"],
                    json.dumps(match.get("score_details", {})),
                    proof,
                    json.dumps(match.get("anomaly_flags", [])),
                    status,
                    now,
                    match_id,
                ),
            )
        else:
            match_id = match["id"]
            conn.execute(
                """
                INSERT INTO matches (
                    id, lost_item_id, found_item_id, overall_score,
                    image_score, text_score, geo_score, time_score,
                    score_details, proof_image_path, anomaly_flags,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    match_id,
                    match["lost_item_id"],
                    match["found_item_id"],
                    match["overall_score"],
                    match["image_score"],
                    match["text_score"],
                    match["geo_score"],
                    match["time_score"],
                    json.dumps(match.get("score_details", {})),
                    match.get("proof_image_path", ""),
                    json.dumps(match.get("anomaly_flags", [])),
                    match.get("status", "CANDIDATE"),
                    now,
                    now,
                ),
            )
    return get_match(match_id)


def update_match_status(match_id: str, status: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE matches SET status = ?, updated_at = ? WHERE id = ?",
            (status, utc_now_iso(), match_id),
        )


def get_match(match_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    if not row:
        return None
    m = _row_to_dict(row, ("score_details", "anomaly_flags"))
    m["lost_item"] = get_item(m["lost_item_id"], include_secrets=False)
    m["found_item"] = get_item(m["found_item_id"], include_secrets=False)
    m["verification"] = get_verification_by_match(match_id)
    return m


def list_matches(min_score: float = 0.0) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM matches WHERE overall_score >= ? ORDER BY overall_score DESC, updated_at DESC",
            (min_score,),
        ).fetchall()
    results = []
    for row in rows:
        m = _row_to_dict(row, ("score_details", "anomaly_flags"))
        m["lost_item"] = get_item(m["lost_item_id"], include_secrets=False)
        m["found_item"] = get_item(m["found_item_id"], include_secrets=False)
        m["verification"] = get_verification_by_match(m["id"])
        results.append(m)
    return results


def get_verification_by_match(match_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM verifications WHERE match_id = ?", (match_id,)).fetchone()
    if not row:
        return None
    v = _row_to_dict(row, ("questions", "claimant_answers", "score_breakdown"))
    # Strip expected_clues before returning to public API
    sanitized_qs = []
    for q in v.get("questions", []):
        sanitized_qs.append(
            {
                "id": q.get("id"),
                "question": q.get("question"),
                "clue_type": q.get("clue_type", "detail"),
            }
        )
    v["questions"] = sanitized_qs
    return v


def get_verification_internal(match_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM verifications WHERE match_id = ?", (match_id,)).fetchone()
    if not row:
        return None
    return _row_to_dict(row, ("questions", "claimant_answers", "score_breakdown"))


def bump_verification_attempts(match_id: str) -> None:
    with get_conn() as conn:
        conn.execute("UPDATE verifications SET attempts = attempts + 1 WHERE match_id = ?", (match_id,))


def upsert_verification(ver: dict) -> dict:
    now = utc_now_iso()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM verifications WHERE match_id = ?", (ver["match_id"],)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE verifications SET
                    questions = ?, claimant_answers = ?, score_breakdown = ?,
                    overall_verdict = ?, confidence = ?, reasoning = ?,
                    recovery_code = ?, pickup_pin = ?, handoff_zone = ?,
                    handoff_time = ?, owner_confirmed = ?, finder_confirmed = ?,
                    updated_at = ?
                WHERE match_id = ?
                """,
                (
                    json.dumps(ver.get("questions", [])),
                    json.dumps(ver.get("claimant_answers", [])),
                    json.dumps(ver.get("score_breakdown", [])),
                    ver.get("overall_verdict", "PENDING"),
                    float(ver.get("confidence", 0.0)),
                    ver.get("reasoning", ""),
                    ver.get("recovery_code", ""),
                    ver.get("pickup_pin", ""),
                    ver.get("handoff_zone", ""),
                    ver.get("handoff_time", ""),
                    int(ver.get("owner_confirmed", 0)),
                    int(ver.get("finder_confirmed", 0)),
                    now,
                    ver["match_id"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO verifications (
                    id, match_id, questions, claimant_answers, score_breakdown,
                    overall_verdict, confidence, reasoning, recovery_code,
                    pickup_pin, handoff_zone, handoff_time, owner_confirmed,
                    finder_confirmed, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ver["id"],
                    ver["match_id"],
                    json.dumps(ver.get("questions", [])),
                    json.dumps(ver.get("claimant_answers", [])),
                    json.dumps(ver.get("score_breakdown", [])),
                    ver.get("overall_verdict", "PENDING"),
                    float(ver.get("confidence", 0.0)),
                    ver.get("reasoning", ""),
                    ver.get("recovery_code", ""),
                    ver.get("pickup_pin", ""),
                    ver.get("handoff_zone", ""),
                    ver.get("handoff_time", ""),
                    int(ver.get("owner_confirmed", 0)),
                    int(ver.get("finder_confirmed", 0)),
                    now,
                ),
            )
    return get_verification_by_match(ver["match_id"])


def insert_notification(notif: dict) -> dict:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO notifications (
                id, recipient_name, recipient_contact, recipient_role,
                channel, title, message, match_id, item_id, is_read, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                notif["id"],
                notif["recipient_name"],
                notif["recipient_contact"],
                notif["recipient_role"],
                notif.get("channel", "push"),
                notif["title"],
                notif["message"],
                notif.get("match_id"),
                notif.get("item_id"),
                int(notif.get("is_read", 0)),
                notif.get("created_at", utc_now_iso()),
            ),
        )
    return notif


def list_notifications(limit: int = 50) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def mark_notifications_read() -> None:
    with get_conn() as conn:
        conn.execute("UPDATE notifications SET is_read = 1")


def insert_agent_log(log: dict) -> dict:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO agent_logs (
                id, agent_name, step_label, action_summary,
                details, match_id, item_id, severity, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log["id"],
                log["agent_name"],
                log["step_label"],
                log["action_summary"],
                json.dumps(log.get("details", {})),
                log.get("match_id"),
                log.get("item_id"),
                log.get("severity", "info"),
                log.get("created_at", utc_now_iso()),
            ),
        )
    return log


def list_agent_logs(limit: int = 80, match_id: str | None = None, item_id: str | None = None) -> list[dict]:
    with get_conn() as conn:
        if match_id:
            rows = conn.execute(
                "SELECT * FROM agent_logs WHERE match_id = ? OR item_id IN "
                "(SELECT lost_item_id FROM matches WHERE id = ? UNION SELECT found_item_id FROM matches WHERE id = ?) "
                "ORDER BY created_at ASC LIMIT ?",
                (match_id, match_id, match_id, limit),
            ).fetchall()
        elif item_id:
            rows = conn.execute(
                "SELECT * FROM agent_logs WHERE item_id = ? ORDER BY created_at ASC LIMIT ?",
                (item_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM agent_logs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
    return [_row_to_dict(r, ("details",)) for r in rows]


def reset_all_data() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            DELETE FROM agent_logs;
            DELETE FROM notifications;
            DELETE FROM verifications;
            DELETE FROM matches;
            DELETE FROM items;
            """
        )
