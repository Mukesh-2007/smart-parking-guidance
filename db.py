"""
db.py
-----
SQLite Database Layer for ParkSense College Smart Parking System.
Stores registered campus vehicles, active & historical parking sessions,
faculty slot reservations, parking violations, and slot categories.
"""

import sqlite3
import os
import secrets
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "college_parking.db")

def get_db_connection(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

def init_db(db_path=DB_PATH):
    conn = get_db_connection(db_path)
    cur = conn.cursor()

    # 1. Registered campus vehicles (Students, Faculty, Staff, Visitors)
    cur.execute('''
        CREATE TABLE IF NOT EXISTS vehicles (
            plate_number TEXT PRIMARY KEY,
            owner_name TEXT NOT NULL,
            role TEXT NOT NULL, -- 'faculty', 'student', 'visitor', 'staff'
            department TEXT,
            roll_or_employee_id TEXT,
            phone TEXT,
            registered_at TEXT
        )
    ''')

    # 2. Parking sessions (gate entry and exit logs with digital pass tokens)
    cur.execute('''
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pass_token TEXT UNIQUE NOT NULL,
            plate_number TEXT NOT NULL,
            slot_id TEXT NOT NULL,
            role TEXT NOT NULL,
            entry_time TEXT NOT NULL,
            exit_time TEXT,
            duration_minutes INTEGER DEFAULT 0,
            fee REAL DEFAULT 0.0,
            status TEXT DEFAULT 'active' -- 'active', 'completed'
        )
    ''')

    # 3. Faculty / VIP slot reservations
    cur.execute('''
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id TEXT NOT NULL,
            reserved_for TEXT NOT NULL,
            role TEXT DEFAULT 'faculty',
            plate_number TEXT,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            duration_hours REAL DEFAULT 4,
            notes TEXT,
            status TEXT DEFAULT 'active' -- 'active', 'completed', 'cancelled'
        )
    ''')
    try:
        cur.execute("ALTER TABLE reservations ADD COLUMN duration_hours REAL DEFAULT 4")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE reservations ADD COLUMN lot_id TEXT DEFAULT 'lot_a'")
    except Exception:
        pass

    # 4. Violations & security alerts
    cur.execute('''
        CREATE TABLE IF NOT EXISTS violations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slot_id TEXT,
            plate_number TEXT,
            violation_type TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            details TEXT,
            resolved INTEGER DEFAULT 0
        )
    ''')

    # 5. Slot role categorization (Faculty, Student, Visitor, Handicap/EV)
    cur.execute('''
        CREATE TABLE IF NOT EXISTS slot_categories (
            slot_id TEXT PRIMARY KEY,
            category TEXT NOT NULL -- 'faculty', 'student', 'visitor', 'handicap'
        )
    ''')

    # 6. Campus parking lots
    cur.execute('''
        CREATE TABLE IF NOT EXISTS parking_lots (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            lot_type TEXT NOT NULL,
            status TEXT DEFAULT 'active', -- 'live', 'active', 'maintenance', 'closed'
            total_capacity INTEGER NOT NULL DEFAULT 50,
            free_spaces INTEGER NOT NULL DEFAULT 20,
            description TEXT,
            is_live INTEGER DEFAULT 0,
            camera_source TEXT,
            pos_file TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    ''')

    try:
        cur.execute("ALTER TABLE parking_lots ADD COLUMN camera_source TEXT")
    except Exception:
        pass
    try:
        cur.execute("ALTER TABLE parking_lots ADD COLUMN pos_file TEXT")
    except Exception:
        pass

    conn.commit()
    conn.close()

    # Pre-seed sample college data if database is brand new
    seed_default_data(db_path)

def seed_default_data(db_path=DB_PATH):
    conn = get_db_connection(db_path)
    cur = conn.cursor()

    # Check if vehicles already seeded
    cur.execute("SELECT COUNT(*) FROM vehicles")
    if cur.fetchone()[0] == 0:
        sample_vehicles = [
            ("TN-33-AX-1001", "Dr. R. Thangarajan (HOD)", "faculty", "Computer Science & Engg", "FAC-CSE-01", "+91 98427 12345"),
            ("TN-33-BK-2024", "Prof. S. Murugesan", "faculty", "Information Technology", "FAC-IT-05", "+91 98427 67890"),
            ("TN-38-ME-3301", "Dr. K. Krishnamurthy", "faculty", "Mechanical Engineering", "FAC-MECH-02", "+91 94430 11223"),
            ("TN-56-ST-4021", "Kaviya Sundaram", "student", "Artificial Intelligence & DS", "22ADR045", "+91 91234 56789"),
            ("TN-33-ST-5112", "Vigneshwaran R.", "student", "Computer Science", "21CSR105", "+91 91234 56780"),
            ("TN-33-EC-7890", "Arjun Patel", "student", "Electronics & Comm. (ECE)", "23ECR018", "+91 91234 56781"),
            ("MH-12-VS-9988", "Dr. S. K. Gupta (Guest)", "visitor", "Guest Keynote Speaker", "VIS-GUEST-01", "+91 99999 88888"),
            ("TN-36-CV-2211", "Sneha Roy", "student", "Civil Engineering", "21CVR012", "+91 98450 11223"),
        ]
        cur.executemany(
            "INSERT INTO vehicles (plate_number, owner_name, role, department, roll_or_employee_id, phone, registered_at) VALUES (?, ?, ?, ?, ?, ?, datetime('now'))",
            sample_vehicles
        )

    # Check if slot categories already seeded
    cur.execute("SELECT COUNT(*) FROM slot_categories")
    if cur.fetchone()[0] == 0:
        # Default distribution:
        # S1 - S6: Faculty
        # S7 - S8: Visitor
        # S9 - S10: Handicap
        # S11 - S100: Student
        slot_cat_mapping = []
        for i in range(1, 100):
            sid = f"S{i}"
            if i in [1, 2, 3, 4, 5, 6]:
                cat = "faculty"
            elif i in [7, 8]:
                cat = "visitor"
            elif i in [9, 10]:
                cat = "handicap"
            else:
                cat = "student"
            slot_cat_mapping.append((sid, cat))
        
        # Also seed A1-A6, B1-B6 from synthetic lot
        for r in ["A", "B"]:
            for c in range(1, 7):
                sid = f"{r}{c}"
                cat = "faculty" if c <= 2 else ("visitor" if c == 3 else "student")
                slot_cat_mapping.append((sid, cat))

        cur.executemany("INSERT OR IGNORE INTO slot_categories (slot_id, category) VALUES (?, ?)", slot_cat_mapping)

    # Check if sample active reservation exists
    cur.execute("SELECT COUNT(*) FROM reservations")
    if cur.fetchone()[0] == 0:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        end_str = (datetime.now() + timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S")
        sample_res = [
            ("S1", "Dr. Rajesh Kumar (HOD CS)", "faculty", "KA-01-MG-1001", now_str, end_str, "Department Academic Council Meeting", "active"),
            ("S2", "Prof. Anita Rao", "faculty", "KA-01-MG-1002", now_str, end_str, "Morning Lecture 9:00 - 12:00", "active"),
            ("S7", "Dr. S. K. Gupta (Keynote Speaker)", "visitor", "MH-12-VS-9988", now_str, end_str, "AI Symposium Guest", "active"),
        ]
        cur.executemany(
            "INSERT INTO reservations (slot_id, reserved_for, role, plate_number, start_time, end_time, notes, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            sample_res
        )

    # Check if sample violations exist
    cur.execute("SELECT COUNT(*) FROM violations")
    if cur.fetchone()[0] == 0:
        cur.execute('''
            INSERT INTO violations (slot_id, plate_number, violation_type, timestamp, details, resolved)
            VALUES (?, ?, ?, datetime('now', '-45 minutes'), ?, ?)
        ''', ("S3", "KA-05-ST-2021", "Unauthorized Faculty Slot", "Student vehicle parked in Faculty designated bay S3", 0))

    # Add historical sessions for analytics if empty
    cur.execute("SELECT COUNT(*) FROM sessions")
    if cur.fetchone()[0] == 0:
        base_time = datetime.now()
        hist_sessions = [
            (f"PASS-{secrets.token_hex(3).upper()}", "KA-01-MG-1001", "S1", "faculty", (base_time - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"), None, 0, 0.0, "active"),
            (f"PASS-{secrets.token_hex(3).upper()}", "KA-05-ST-2022", "S12", "student", (base_time - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"), None, 0, 0.0, "active"),
            (f"PASS-{secrets.token_hex(3).upper()}", "KA-05-ST-2023", "S14", "student", (base_time - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M:%S"), (base_time - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M:%S"), 240, 20.0, "completed"),
            (f"PASS-{secrets.token_hex(3).upper()}", "MH-12-VS-9988", "S7", "visitor", (base_time - timedelta(hours=1, minutes=30)).strftime("%Y-%m-%d %H:%M:%S"), None, 0, 30.0, "active"),
            (f"PASS-{secrets.token_hex(3).upper()}", "KA-04-ST-3344", "S15", "student", (base_time - timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S"), (base_time - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"), 240, 20.0, "completed"),
        ]
        cur.executemany(
            "INSERT INTO sessions (pass_token, plate_number, slot_id, role, entry_time, exit_time, duration_minutes, fee, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            hist_sessions
        )

    # Check if parking lots already seeded
    cur.execute("SELECT COUNT(*) FROM parking_lots")
    if cur.fetchone()[0] == 0:
        sample_lots = [
            ("lot_a", "Lot A: Engineering Wing", "Car Parking", "live", 69, 0, "Primary faculty & student lot with live AI video stream.", 1),
            ("lot_b", "Lot B: Library & Admin Block", "Car Parking (Overflow)", "active", 45, 18, "Secondary lot for research scholars, visitors, and guest faculty.", 0),
            ("lot_c", "Lot C: Sports Complex & 2-Wheelers", "Two-Wheeler Shed", "active", 120, 42, "Dedicated covered shed for student motorcycles, scooters & bicycles.", 0),
        ]
        cur.executemany(
            "INSERT INTO parking_lots (id, name, lot_type, status, total_capacity, free_spaces, description, is_live) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            sample_lots
        )

    # Ensure lot_a has default camera_source configured
    cur.execute("UPDATE parking_lots SET camera_source = ?, is_live = 1, status = 'live' WHERE id = 'lot_a' AND (camera_source IS NULL OR camera_source = '')", (r"c:\Users\mukes\Downloads\carPark.mp4",))

    conn.commit()
    conn.close()

# ----------------- CRUD Operations -----------------

def get_vehicle(plate_number):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM vehicles WHERE UPPER(plate_number) = UPPER(?)", (plate_number.strip(),))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def register_vehicle(plate_number, owner_name, role, department="", roll_id="", phone=""):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO vehicles (plate_number, owner_name, role, department, roll_or_employee_id, phone, registered_at)
        VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
        ON CONFLICT(plate_number) DO UPDATE SET
            owner_name=excluded.owner_name,
            role=excluded.role,
            department=excluded.department,
            roll_or_employee_id=excluded.roll_or_employee_id,
            phone=excluded.phone
    ''', (plate_number.upper().strip(), owner_name.strip(), role.lower(), department.strip(), roll_id.strip(), phone.strip()))
    conn.commit()
    conn.close()

def create_entry_session(plate_number, slot_id, role, pass_token=None):
    if not pass_token:
        pass_token = f"PASS-{secrets.token_hex(3).upper()}"
    entry_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO sessions (pass_token, plate_number, slot_id, role, entry_time, status)
        VALUES (?, ?, ?, ?, ?, 'active')
    ''', (pass_token, plate_number.upper().strip(), slot_id.strip(), role.lower(), entry_time))
    session_id = cur.lastrowid
    conn.commit()
    conn.close()
    return {
        "session_id": session_id,
        "pass_token": pass_token,
        "plate_number": plate_number.upper().strip(),
        "slot_id": slot_id.strip(),
        "role": role.lower(),
        "entry_time": entry_time
    }

def checkout_session(token_or_plate):
    conn = get_db_connection()
    cur = conn.cursor()
    # Find active session by token or plate number
    cur.execute('''
        SELECT * FROM sessions 
        WHERE status = 'active' AND (UPPER(pass_token) = UPPER(?) OR UPPER(plate_number) = UPPER(?))
        ORDER BY id DESC LIMIT 1
    ''', (token_or_plate.strip(), token_or_plate.strip()))
    session = cur.fetchone()
    if not session:
        conn.close()
        return None

    entry_dt = datetime.strptime(session["entry_time"], "%Y-%m-%d %H:%M:%S")
    exit_dt = datetime.now()
    exit_time = exit_dt.strftime("%Y-%m-%d %H:%M:%S")
    duration_minutes = max(1, int((exit_dt - entry_dt).total_seconds() / 60))

    # Fee logic: Faculty/Staff = free ($0), Student = $10 flat, Visitor = $20/hr
    role = session["role"].lower()
    fee = 0.0
    if role == "student":
        fee = 10.0
    elif role == "visitor":
        fee = round(max(20.0, (duration_minutes / 60.0) * 20.0), 2)

    cur.execute('''
        UPDATE sessions
        SET exit_time = ?, duration_minutes = ?, fee = ?, status = 'completed'
        WHERE id = ?
    ''', (exit_time, duration_minutes, fee, session["id"]))
    conn.commit()
    conn.close()

    return {
        "session_id": session["id"],
        "pass_token": session["pass_token"],
        "plate_number": session["plate_number"],
        "slot_id": session["slot_id"],
        "role": session["role"],
        "entry_time": session["entry_time"],
        "exit_time": exit_time,
        "duration_minutes": duration_minutes,
        "fee": fee
    }

def get_active_sessions():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sessions WHERE status = 'active' ORDER BY id DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_recent_sessions(limit=25):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (limit,))
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_active_reservations(lot_id=None):
    conn = get_db_connection()
    cur = conn.cursor()
    # Auto-expire reservations whose end_time has passed
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("UPDATE reservations SET status = 'completed' WHERE status = 'active' AND end_time <= ?", (now_str,))
    conn.commit()

    if lot_id:
        cur.execute('''
            SELECT r.*, COALESCE(l.name, r.lot_id) AS lot_name 
            FROM reservations r
            LEFT JOIN parking_lots l ON r.lot_id = l.id
            WHERE r.status = 'active' AND r.lot_id = ?
            ORDER BY r.id DESC
        ''', (lot_id,))
    else:
        cur.execute('''
            SELECT r.*, COALESCE(l.name, r.lot_id) AS lot_name 
            FROM reservations r
            LEFT JOIN parking_lots l ON r.lot_id = l.id
            WHERE r.status = 'active'
            ORDER BY r.id DESC
        ''')
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def create_reservation(slot_id, reserved_for, role="faculty", plate_number="", start_time=None, end_time=None, notes="", duration_hours=4.0, lot_id="lot_a"):
    try:
        dur = float(duration_hours or 4.0)
    except (ValueError, TypeError):
        dur = 4.0

    if not lot_id:
        lot_id = "lot_a"

    if not start_time:
        start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not end_time:
        try:
            start_dt = datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S")
        except Exception:
            start_dt = datetime.now()
        end_time = (start_dt + timedelta(hours=dur)).strftime("%Y-%m-%d %H:%M:%S")

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO reservations (lot_id, slot_id, reserved_for, role, plate_number, start_time, end_time, duration_hours, notes, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')
    ''', (lot_id.strip(), slot_id.strip(), reserved_for.strip(), role.lower(), plate_number.upper().strip(), start_time, end_time, dur, notes.strip()))
    res_id = cur.lastrowid
    conn.commit()
    conn.close()
    return res_id

def cancel_reservation(reservation_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("UPDATE reservations SET status = 'cancelled' WHERE id = ?", (reservation_id,))
    conn.commit()
    conn.close()

def get_violations(include_resolved=False):
    conn = get_db_connection()
    cur = conn.cursor()
    if include_resolved:
        cur.execute("SELECT * FROM violations ORDER BY id DESC")
    else:
        cur.execute("SELECT * FROM violations WHERE resolved = 0 ORDER BY id DESC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def log_violation(slot_id, plate_number, violation_type, details=""):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO violations (slot_id, plate_number, violation_type, timestamp, details, resolved)
        VALUES (?, ?, ?, datetime('now'), ?, 0)
    ''', (slot_id, plate_number, violation_type, details))
    conn.commit()
    conn.close()

def resolve_violation(violation_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("UPDATE violations SET resolved = 1 WHERE id = ?", (violation_id,))
    conn.commit()
    conn.close()

def get_slot_categories():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT slot_id, category FROM slot_categories")
    rows = {r["slot_id"]: r["category"] for r in cur.fetchall()}
    conn.close()
    return rows

def set_slot_category(slot_id, category):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO slot_categories (slot_id, category) VALUES (?, ?)
        ON CONFLICT(slot_id) DO UPDATE SET category=excluded.category
    ''', (slot_id.strip(), category.lower().strip()))
    conn.commit()
    conn.close()

def get_analytics_data():
    conn = get_db_connection()
    cur = conn.cursor()

    # Total registered vehicles by role
    cur.execute("SELECT role, COUNT(*) as count FROM vehicles GROUP BY role")
    vehicles_by_role = {r["role"]: r["count"] for r in cur.fetchall()}

    # Sessions by role
    cur.execute("SELECT role, COUNT(*) as count FROM sessions GROUP BY role")
    sessions_by_role = {r["role"]: r["count"] for r in cur.fetchall()}

    # Hourly distribution of traffic (simulation + recorded sessions)
    hourly_traffic = [
        {"hour": "08:00", "count": 28, "rush": "Morning Arrival"},
        {"hour": "09:00", "count": 64, "rush": "Peak Class Rush"},
        {"hour": "10:00", "count": 58, "rush": "High"},
        {"hour": "11:00", "count": 42, "rush": "Normal"},
        {"hour": "12:00", "count": 35, "rush": "Normal"},
        {"hour": "13:00", "count": 52, "rush": "Lunch Rush"},
        {"hour": "14:00", "count": 45, "rush": "Normal"},
        {"hour": "15:00", "count": 39, "rush": "Normal"},
        {"hour": "16:00", "count": 68, "rush": "Departure Rush"},
        {"hour": "17:00", "count": 31, "rush": "Evening Emptying"},
    ]

    # Active counts (auto-expire past reservations first)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute("UPDATE reservations SET status = 'completed' WHERE status = 'active' AND end_time <= ?", (now_str,))
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM sessions WHERE status = 'active'")
    active_sessions_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM reservations WHERE status = 'active'")
    active_reservations_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM violations WHERE resolved = 0")
    active_violations_count = cur.fetchone()[0]

    conn.close()

    return {
        "vehicles_by_role": vehicles_by_role,
        "sessions_by_role": sessions_by_role,
        "hourly_traffic": hourly_traffic,
        "active_sessions_count": active_sessions_count,
        "active_reservations_count": active_reservations_count,
        "active_violations_count": active_violations_count,
        "avg_duration_minutes": 115,
        "peak_hour": "09:00 - 10:00 AM",
        "turnover_rate": "2.4 cars/slot/day"
    }

# ----------------- Lots Management -----------------

def get_all_lots():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM parking_lots ORDER BY is_live DESC, id ASC")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows

def get_lot(lot_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM parking_lots WHERE id = ?", (lot_id,))
    row = cur.fetchone()
    conn.close()
    return dict(row) if row else None

def create_lot(lot_id, name, lot_type, total_capacity, free_spaces=0, description="", status="active", is_live=0, camera_source=None, pos_file=None):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        INSERT INTO parking_lots (id, name, lot_type, status, total_capacity, free_spaces, description, is_live, camera_source, pos_file)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (lot_id.strip(), name.strip(), lot_type.strip(), status.strip(), int(total_capacity), int(free_spaces), description.strip(), int(is_live), camera_source, pos_file))
    conn.commit()
    conn.close()
    return lot_id

def update_lot(lot_id, name, lot_type, total_capacity, free_spaces, description="", status="active", camera_source=None, pos_file=None):
    conn = get_db_connection()
    cur = conn.cursor()
    if camera_source is not None:
        is_live = 1 if (camera_source and camera_source.strip()) else 0
        cur.execute('''
            UPDATE parking_lots
            SET name = ?, lot_type = ?, status = ?, total_capacity = ?, free_spaces = ?, description = ?, camera_source = ?, pos_file = ?, is_live = ?
            WHERE id = ?
        ''', (name.strip(), lot_type.strip(), status.strip(), int(total_capacity), int(free_spaces), description.strip(), camera_source.strip() if camera_source else None, pos_file, is_live, lot_id.strip()))
    else:
        cur.execute('''
            UPDATE parking_lots
            SET name = ?, lot_type = ?, status = ?, total_capacity = ?, free_spaces = ?, description = ?
            WHERE id = ?
        ''', (name.strip(), lot_type.strip(), status.strip(), int(total_capacity), int(free_spaces), description.strip(), lot_id.strip()))
    conn.commit()
    conn.close()
    return True

def set_lot_camera(lot_id, camera_source, pos_file=None):
    conn = get_db_connection()
    cur = conn.cursor()
    cam_str = camera_source.strip() if camera_source else None
    is_live = 1 if cam_str else 0
    cur.execute('''
        UPDATE parking_lots
        SET camera_source = ?, pos_file = ?, is_live = ?
        WHERE id = ?
    ''', (cam_str, pos_file, is_live, lot_id.strip()))
    conn.commit()
    conn.close()
    return True

def delete_lot(lot_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT is_live FROM parking_lots WHERE id = ?", (lot_id,))
    row = cur.fetchone()
    if row and row["is_live"] == 1:
        conn.close()
        return False, "Cannot delete the primary live camera lot."
    cur.execute("DELETE FROM parking_lots WHERE id = ?", (lot_id,))
    conn.commit()
    conn.close()
    return True, "Lot deleted successfully."

# Initialize on module import
init_db()
