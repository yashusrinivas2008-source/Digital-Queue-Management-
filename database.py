"""
SQLite database layer for the Digital Queue Management System for Health Camps.
Uses parameterized queries and atomic transactions to prevent duplicate tokens.
"""

from datetime import datetime
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from werkzeug.security import generate_password_hash

from config import Config


VALID_STATUSES = ("Waiting", "Serving", "Completed", "Skipped")
VALID_AVAILABILITY = ("Available", "On Break", "Unavailable")


def get_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and Row factory enabled."""
    path = db_path or Config.DATABASE_PATH
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    """Create database tables, constraints, indexes, and initial seed records."""
    conn = get_db(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS departments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                code TEXT NOT NULL UNIQUE,
                slug TEXT NOT NULL UNIQUE,
                room_number TEXT NOT NULL,
                doctor_name TEXT NOT NULL,
                doctor_availability TEXT NOT NULL DEFAULT 'Available'
                    CHECK (doctor_availability IN ('Available', 'On Break', 'Unavailable')),
                avg_consult_minutes INTEGER NOT NULL DEFAULT 10
                    CHECK (avg_consult_minutes > 0),
                description TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS patients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_name TEXT NOT NULL,
                age INTEGER NOT NULL CHECK (age >= 0 AND age <= 120),
                gender TEXT NOT NULL CHECK (gender IN ('Male', 'Female', 'Other')),
                phone TEXT NOT NULL,
                village_or_address TEXT NOT NULL DEFAULT '',
                symptoms TEXT NOT NULL DEFAULT '',
                department_id INTEGER NOT NULL,
                token_seq INTEGER NOT NULL CHECK (token_seq > 0),
                token_number TEXT NOT NULL,
                registration_date TEXT NOT NULL,
                registration_time TEXT NOT NULL,
                queue_status TEXT NOT NULL DEFAULT 'Waiting'
                    CHECK (queue_status IN ('Waiting', 'Serving', 'Completed', 'Skipped')),
                called_at TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT,
                UNIQUE (department_id, registration_date, token_seq),
                UNIQUE (token_number, registration_date)
            );

            CREATE INDEX IF NOT EXISTS idx_patients_queue
                ON patients (registration_date, department_id, queue_status, token_seq);

            CREATE INDEX IF NOT EXISTS idx_patients_token
                ON patients (token_number, registration_date);

            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                last_login TEXT
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_number TEXT NOT NULL,
                department_id INTEGER NOT NULL,
                rating INTEGER NOT NULL CHECK (rating >= 1 AND rating <= 5),
                comments TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sms_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                patient_id INTEGER NOT NULL,
                phone TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Queued (Simulated)',
                sent_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE
            );
            """
        )

        # Seed the 5 core departments if missing
        for dept in Config.DEPARTMENTS:
            conn.execute(
                """
                INSERT OR IGNORE INTO departments
                    (name, code, slug, room_number, doctor_name, avg_consult_minutes, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dept["name"],
                    dept["code"],
                    dept["slug"],
                    dept["room_number"],
                    dept["doctor_name"],
                    dept["avg_consult_minutes"],
                    dept["description"],
                ),
            )

        # Seed default administrator if no admin exists yet
        admin_count = conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0]
        if admin_count == 0:
            pw_hash = generate_password_hash(Config.DEFAULT_ADMIN_PASSWORD)
            conn.execute(
                """
                INSERT INTO admins (username, full_name, password_hash)
                VALUES (?, ?, ?)
                """,
                (Config.DEFAULT_ADMIN_USERNAME, Config.DEFAULT_ADMIN_FULLNAME, pw_hash),
            )

        conn.commit()
    finally:
        conn.close()


def today_str() -> str:
    """Return today's local date in YYYY-MM-DD format."""
    return datetime.now().strftime("%Y-%m-%d")


def now_time_str() -> str:
    """Return current local time in HH:MM:SS format."""
    return datetime.now().strftime("%H:%M:%S")


def mask_name(name: str) -> str:
    """Mask a patient's name for public displays to protect privacy."""
    parts = [p for p in name.strip().split() if p]
    if not parts:
        return "Patient"
    masked_parts = []
    for part in parts:
        if len(part) <= 1:
            masked_parts.append(part)
        elif len(part) == 2:
            masked_parts.append(part[0] + "*")
        else:
            masked_parts.append(part[0] + "*" * min(len(part) - 2, 4) + part[-1])
    return " ".join(masked_parts)


def get_all_departments(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return all departments ordered by ID."""
    conn = get_db(db_path)
    try:
        rows = conn.execute("SELECT * FROM departments ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_department_by_id(dept_id: int, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch a single department by ID."""
    conn = get_db(db_path)
    try:
        row = conn.execute("SELECT * FROM departments WHERE id = ?", (dept_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_department_by_slug(slug: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Fetch a single department by URL slug."""
    conn = get_db(db_path)
    try:
        row = conn.execute("SELECT * FROM departments WHERE slug = ?", (slug,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def register_patient_with_token(
    patient_name: str,
    age: int,
    gender: str,
    phone: str,
    village_or_address: str,
    symptoms: str,
    department_id: int,
    reg_date: Optional[str] = None,
    reg_time: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Atomically register a patient and generate the next department-wise token.
    Uses BEGIN IMMEDIATE to serialize concurrent token generation and prevent duplicates.
    """
    target_date = reg_date or today_str()
    target_time = reg_time or now_time_str()

    conn = get_db(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        dept = conn.execute(
            "SELECT * FROM departments WHERE id = ?", (department_id,)
        ).fetchone()
        if not dept:
            raise ValueError("Selected medical department does not exist.")

        max_seq_row = conn.execute(
            """
            SELECT COALESCE(MAX(token_seq), 0) AS max_seq
            FROM patients
            WHERE department_id = ? AND registration_date = ?
            """,
            (department_id, target_date),
        ).fetchone()

        next_seq = int(max_seq_row["max_seq"]) + 1
        token_number = f"{dept['code']}-{next_seq:03d}"

        cursor = conn.execute(
            """
            INSERT INTO patients (
                patient_name, age, gender, phone, village_or_address, symptoms,
                department_id, token_seq, token_number,
                registration_date, registration_time, queue_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Waiting')
            """,
            (
                patient_name,
                age,
                gender,
                phone,
                village_or_address,
                symptoms,
                department_id,
                next_seq,
                token_number,
                target_date,
                target_time,
            ),
        )
        patient_id = cursor.lastrowid

        sms_msg = (
            f"Health Camp Alert: Your token {token_number} for {dept['name']} "
            f"({dept['room_number']}) is confirmed. Please monitor the live queue board."
        )
        conn.execute(
            """
            INSERT INTO sms_logs (patient_id, phone, message, status)
            VALUES (?, ?, ?, 'Sent (Simulated)')
            """,
            (patient_id, phone, sms_msg),
        )

        conn.commit()

        row = conn.execute(
            """
            SELECT p.*, d.name AS department_name, d.code AS department_code,
                   d.slug AS department_slug, d.room_number, d.doctor_name,
                   d.doctor_availability, d.avg_consult_minutes
            FROM patients p
            JOIN departments d ON p.department_id = d.id
            WHERE p.id = ?
            """,
            (patient_id,),
        ).fetchone()
        return dict(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_token_status(
    token_number: str,
    target_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Look up a token's queue status and estimated wait time for a given date.
    Returns privacy-safe fields alongside full details (caller controls what to expose).
    """
    date_val = target_date or today_str()
    clean_token = token_number.strip().upper()

    conn = get_db(db_path)
    try:
        row = conn.execute(
            """
            SELECT p.*, d.name AS department_name, d.code AS department_code,
                   d.slug AS department_slug, d.room_number, d.doctor_name,
                   d.doctor_availability, d.avg_consult_minutes
            FROM patients p
            JOIN departments d ON p.department_id = d.id
            WHERE p.token_number = ? AND p.registration_date = ?
            """,
            (clean_token, date_val),
        ).fetchone()

        if not row:
            return None

        data = dict(row)
        data["masked_name"] = mask_name(data["patient_name"])

        ahead_row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM patients
            WHERE department_id = ?
              AND registration_date = ?
              AND queue_status = 'Waiting'
              AND token_seq < ?
            """,
            (data["department_id"], date_val, data["token_seq"]),
        ).fetchone()

        serving_row = conn.execute(
            """
            SELECT token_number
            FROM patients
            WHERE department_id = ?
              AND registration_date = ?
              AND queue_status = 'Serving'
            ORDER BY token_seq ASC
            LIMIT 1
            """,
            (data["department_id"], date_val),
        ).fetchone()

        patients_ahead = int(ahead_row["cnt"])
        if data["queue_status"] != "Waiting":
            patients_ahead = 0

        data["patients_ahead"] = patients_ahead
        data["estimated_wait_minutes"] = (
            patients_ahead * int(data["avg_consult_minutes"])
            if data["queue_status"] == "Waiting"
            else 0
        )
        data["currently_serving_token"] = (
            serving_row["token_number"] if serving_row else None
        )
        return data
    finally:
        conn.close()


def get_live_queue_summary(
    target_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Return department-wise live queue board data with NO confidential PII.
    """
    date_val = target_date or today_str()
    conn = get_db(db_path)
    try:
        depts = conn.execute("SELECT * FROM departments ORDER BY id ASC").fetchall()
        summary = []

        for dept in depts:
            dept_dict = dict(dept)

            serving = conn.execute(
                """
                SELECT token_number, called_at
                FROM patients
                WHERE department_id = ? AND registration_date = ? AND queue_status = 'Serving'
                ORDER BY token_seq ASC
                LIMIT 1
                """,
                (dept["id"], date_val),
            ).fetchone()

            waiting_rows = conn.execute(
                """
                SELECT token_number, registration_time
                FROM patients
                WHERE department_id = ? AND registration_date = ? AND queue_status = 'Waiting'
                ORDER BY token_seq ASC
                """,
                (dept["id"], date_val),
            ).fetchall()

            counts = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_count,
                    SUM(CASE WHEN queue_status = 'Waiting' THEN 1 ELSE 0 END) AS waiting_count,
                    SUM(CASE WHEN queue_status = 'Serving' THEN 1 ELSE 0 END) AS serving_count,
                    SUM(CASE WHEN queue_status = 'Completed' THEN 1 ELSE 0 END) AS completed_count,
                    SUM(CASE WHEN queue_status = 'Skipped' THEN 1 ELSE 0 END) AS skipped_count
                FROM patients
                WHERE department_id = ? AND registration_date = ?
                """,
                (dept["id"], date_val),
            ).fetchone()

            waiting_count = int(counts["waiting_count"] or 0)
            est_wait = waiting_count * int(dept["avg_consult_minutes"])

            summary.append(
                {
                    "id": dept_dict["id"],
                    "name": dept_dict["name"],
                    "code": dept_dict["code"],
                    "slug": dept_dict["slug"],
                    "room_number": dept_dict["room_number"],
                    "doctor_name": dept_dict["doctor_name"],
                    "doctor_availability": dept_dict["doctor_availability"],
                    "avg_consult_minutes": dept_dict["avg_consult_minutes"],
                    "description": dept_dict["description"],
                    "currently_serving": serving["token_number"] if serving else None,
                    "called_at": serving["called_at"] if serving else None,
                    "next_waiting": [r["token_number"] for r in waiting_rows[:5]],
                    "waiting_count": waiting_count,
                    "serving_count": int(counts["serving_count"] or 0),
                    "completed_count": int(counts["completed_count"] or 0),
                    "skipped_count": int(counts["skipped_count"] or 0),
                    "total_count": int(counts["total_count"] or 0),
                    "estimated_wait_minutes": est_wait,
                }
            )
        return summary
    finally:
        conn.close()


def call_next_patient_in_department(
    department_id: int,
    target_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Tuple[int, Optional[Dict[str, Any]]]:
    """
    Atomically complete any currently Serving patient in the department and
    promote the earliest Waiting patient to Serving.
    Returns (completed_previous_count, newly_called_patient_or_None).
    """
    date_val = target_date or today_str()
    time_val = now_time_str()
    conn = get_db(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")

        dept = conn.execute(
            "SELECT * FROM departments WHERE id = ?", (department_id,)
        ).fetchone()
        if not dept:
            raise ValueError("Department not found.")

        # Complete current Serving patient(s) in this department
        comp_cursor = conn.execute(
            """
            UPDATE patients
            SET queue_status = 'Completed',
                completed_at = COALESCE(completed_at, ?)
            WHERE department_id = ?
              AND registration_date = ?
              AND queue_status = 'Serving'
            """,
            (time_val, department_id, date_val),
        )
        completed_count = comp_cursor.rowcount

        # Find next Waiting patient
        next_patient = conn.execute(
            """
            SELECT *
            FROM patients
            WHERE department_id = ?
              AND registration_date = ?
              AND queue_status = 'Waiting'
            ORDER BY token_seq ASC
            LIMIT 1
            """,
            (department_id, date_val),
        ).fetchone()

        if not next_patient:
            conn.commit()
            return completed_count, None

        conn.execute(
            """
            UPDATE patients
            SET queue_status = 'Serving',
                called_at = ?
            WHERE id = ?
            """,
            (time_val, next_patient["id"]),
        )

        sms_msg = (
            f"Health Camp Call: Token {next_patient['token_number']} is NOW SERVING "
            f"at {dept['name']} ({dept['room_number']}). Please proceed immediately."
        )
        conn.execute(
            """
            INSERT INTO sms_logs (patient_id, phone, message, status)
            VALUES (?, ?, ?, 'Sent (Simulated)')
            """,
            (next_patient["id"], next_patient["phone"], sms_msg),
        )

        conn.commit()

        updated = conn.execute(
            """
            SELECT p.*, d.name AS department_name, d.room_number
            FROM patients p
            JOIN departments d ON p.department_id = d.id
            WHERE p.id = ?
            """,
            (next_patient["id"],),
        ).fetchone()
        return completed_count, dict(updated)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_patient_status(
    patient_id: int,
    new_status: str,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Update a specific patient's queue status safely."""
    if new_status not in VALID_STATUSES:
        raise ValueError(f"Invalid status: {new_status}")

    time_val = now_time_str()
    conn = get_db(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE;")
        patient = conn.execute(
            "SELECT * FROM patients WHERE id = ?", (patient_id,)
        ).fetchone()
        if not patient:
            conn.rollback()
            return None

        if new_status == "Serving":
            # Complete any existing Serving patient in the same department & day
            conn.execute(
                """
                UPDATE patients
                SET queue_status = 'Completed',
                    completed_at = COALESCE(completed_at, ?)
                WHERE department_id = ?
                  AND registration_date = ?
                  AND queue_status = 'Serving'
                  AND id != ?
                """,
                (time_val, patient["department_id"], patient["registration_date"], patient_id),
            )
            conn.execute(
                """
                UPDATE patients
                SET queue_status = 'Serving',
                    called_at = ?,
                    completed_at = NULL
                WHERE id = ?
                """,
                (time_val, patient_id),
            )
        elif new_status == "Completed":
            conn.execute(
                """
                UPDATE patients
                SET queue_status = 'Completed',
                    called_at = COALESCE(called_at, ?),
                    completed_at = ?
                WHERE id = ?
                """,
                (time_val, time_val, patient_id),
            )
        elif new_status == "Waiting":
            conn.execute(
                """
                UPDATE patients
                SET queue_status = 'Waiting',
                    called_at = NULL,
                    completed_at = NULL
                WHERE id = ?
                """,
                (patient_id,),
            )
        else:  # Skipped
            conn.execute(
                """
                UPDATE patients
                SET queue_status = 'Skipped'
                WHERE id = ?
                """,
                (patient_id,),
            )

        conn.commit()
        updated = conn.execute(
            """
            SELECT p.*, d.name AS department_name, d.code AS department_code, d.room_number
            FROM patients p
            JOIN departments d ON p.department_id = d.id
            WHERE p.id = ?
            """,
            (patient_id,),
        ).fetchone()
        return dict(updated)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_department_doctor_status(
    department_id: int,
    availability: str,
    doctor_name: Optional[str] = None,
    db_path: Optional[str] = None,
) -> bool:
    """Update a department's doctor availability and optional doctor name."""
    if availability not in VALID_AVAILABILITY:
        raise ValueError("Invalid doctor availability status.")

    conn = get_db(db_path)
    try:
        if doctor_name and doctor_name.strip():
            cur = conn.execute(
                """
                UPDATE departments
                SET doctor_availability = ?, doctor_name = ?
                WHERE id = ?
                """,
                (availability, doctor_name.strip()[:80], department_id),
            )
        else:
            cur = conn.execute(
                """
                UPDATE departments
                SET doctor_availability = ?
                WHERE id = ?
                """,
                (availability, department_id),
            )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_patients_filtered(
    target_date: Optional[str] = None,
    department_id: Optional[int] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieve patient records for admin views with safe parameterized filters."""
    conn = get_db(db_path)
    try:
        query = """
            SELECT p.*, d.name AS department_name, d.code AS department_code,
                   d.slug AS department_slug, d.room_number
            FROM patients p
            JOIN departments d ON p.department_id = d.id
            WHERE 1 = 1
        """
        params: List[Any] = []

        if target_date:
            query += " AND p.registration_date = ?"
            params.append(target_date)
        if department_id:
            query += " AND p.department_id = ?"
            params.append(department_id)
        if status and status in VALID_STATUSES:
            query += " AND p.queue_status = ?"
            params.append(status)
        if search and search.strip():
            like_val = f"%{search.strip()}%"
            query += " AND (p.token_number LIKE ? OR p.patient_name LIKE ? OR p.phone LIKE ?)"
            params.extend([like_val, like_val, like_val])

        query += " ORDER BY p.registration_date DESC, p.department_id ASC, p.token_seq ASC"
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_dashboard_metrics(
    target_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return aggregate daily statistics, feedback summary, and recent SMS logs."""
    date_val = target_date or today_str()
    conn = get_db(db_path)
    try:
        totals = conn.execute(
            """
            SELECT
                COUNT(*) AS total_registered,
                SUM(CASE WHEN queue_status = 'Waiting' THEN 1 ELSE 0 END) AS total_waiting,
                SUM(CASE WHEN queue_status = 'Serving' THEN 1 ELSE 0 END) AS total_serving,
                SUM(CASE WHEN queue_status = 'Completed' THEN 1 ELSE 0 END) AS total_completed,
                SUM(CASE WHEN queue_status = 'Skipped' THEN 1 ELSE 0 END) AS total_skipped
            FROM patients
            WHERE registration_date = ?
            """,
            (date_val,),
        ).fetchone()

        all_time = conn.execute(
            """
            SELECT
                COUNT(*) AS all_registered,
                SUM(CASE WHEN queue_status = 'Completed' THEN 1 ELSE 0 END) AS all_completed
            FROM patients
            """
        ).fetchone()

        fb_stats = conn.execute(
            """
            SELECT COUNT(*) AS count, ROUND(AVG(rating), 1) AS avg_rating
            FROM feedback
            """
        ).fetchone()

        recent_feedback = conn.execute(
            """
            SELECT f.*, d.name AS department_name
            FROM feedback f
            JOIN departments d ON f.department_id = d.id
            ORDER BY f.id DESC
            LIMIT 6
            """
        ).fetchall()

        recent_sms = conn.execute(
            """
            SELECT s.id, s.message, s.status, s.sent_at, p.token_number
            FROM sms_logs s
            JOIN patients p ON s.patient_id = p.id
            ORDER BY s.id DESC
            LIMIT 8
            """
        ).fetchall()

        return {
            "date": date_val,
            "total_registered": int(totals["total_registered"] or 0),
            "total_waiting": int(totals["total_waiting"] or 0),
            "total_serving": int(totals["total_serving"] or 0),
            "total_completed": int(totals["total_completed"] or 0),
            "total_skipped": int(totals["total_skipped"] or 0),
            "all_registered": int(all_time["all_registered"] or 0),
            "all_completed": int(all_time["all_completed"] or 0),
            "feedback_count": int(fb_stats["count"] or 0),
            "avg_rating": fb_stats["avg_rating"] or 0.0,
            "recent_feedback": [dict(r) for r in recent_feedback],
            "recent_sms": [dict(r) for r in recent_sms],
        }
    finally:
        conn.close()


def save_patient_feedback(
    token_number: str,
    rating: int,
    comments: str,
    target_date: Optional[str] = None,
    db_path: Optional[str] = None,
) -> bool:
    """Save patient feedback linked to a valid registered token."""
    date_val = target_date or today_str()
    clean_token = token_number.strip().upper()
    conn = get_db(db_path)
    try:
        patient = conn.execute(
            """
            SELECT id, department_id
            FROM patients
            WHERE token_number = ? AND registration_date = ?
            """,
            (clean_token, date_val),
        ).fetchone()
        if not patient:
            return False

        conn.execute(
            """
            INSERT INTO feedback (token_number, department_id, rating, comments)
            VALUES (?, ?, ?, ?)
            """,
            (clean_token, patient["department_id"], rating, comments.strip()[:400]),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def verify_admin_credentials(
    username: str,
    password: str,
    check_fn,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Verify admin username and hashed password, updating last_login on success."""
    conn = get_db(db_path)
    try:
        admin = conn.execute(
            "SELECT * FROM admins WHERE username = ?",
            (username.strip(),),
        ).fetchone()
        if not admin:
            return None
        if not check_fn(admin["password_hash"], password):
            return None

        conn.execute(
            "UPDATE admins SET last_login = datetime('now', 'localtime') WHERE id = ?",
            (admin["id"],),
        )
        conn.commit()
        return dict(admin)
    finally:
        conn.close()
