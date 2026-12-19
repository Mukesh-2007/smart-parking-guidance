"""
app.py
-------
ParkSense — College Smart Parking Guidance & Management System.
Features:
  - Real-time video slot occupancy detection (OpenCV Edge Density Vision Engine)
  - Role-based parking allocation (Faculty, Student, Visitor, Handicap)
  - Faculty & VIP slot reservation system
  - Campus Gate check-in/out with Digital QR Parking Pass generation
  - Campus Analytics (rush hours, category occupancy, peak trends)
  - Parking violations & security alerts
  - Multi-lot campus overview (Engineering Lot A, Library Lot B, Sports Lot C)
"""

from flask import Flask, jsonify, request, render_template, Response
import math
import cv2
import numpy as np
import os
import threading
import time
import random
from datetime import datetime, timedelta

import db
from detection_engine import ParkingDetectorManager

app = Flask(__name__)

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
default_video_path = r"c:\Users\mukes\Downloads\carPark.mp4"
default_pos_path = r"c:\Users\mukes\Downloads\CarParkPos"

def slot_center(bbox):
    x0, y0, x1, y1 = bbox
    return ((x0 + x1) / 2, (y0 + y1) / 2)

def distance(p1, p2):
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


class LotCameraWorker:
    """
    Dedicated background worker for a single parking lot camera.
    Supports RTSP CCTV streams, HTTP/MJPEG network streams, local webcams (0, 1),
    and local simulation video files (.mp4).
    """
    def __init__(self, lot_id, lot_name, camera_source, pos_path=None):
        self.lot_id = str(lot_id)
        self.lot_name = str(lot_name)
        self.camera_source = str(camera_source).strip() if camera_source else ""
        
        # Determine slot coordinates file for this lot
        if pos_path and os.path.exists(pos_path):
            self.pos_path = pos_path
        else:
            lot_pos = os.path.join(BASE_DIR, f"pos_{self.lot_id}")
            self.pos_path = lot_pos if os.path.exists(lot_pos) else default_pos_path

        self.detector = ParkingDetectorManager(preferred_engine="opencv")
        self.latest_frame = None
        self.latest_raw_frame = None
        self.status_dict = {}
        self.slots_list = []
        self.free_count = 0
        self.occupied_count = 0
        self.total_slots = 0

        self.frame_condition = threading.Condition()
        self.frame_sequence_id = 0
        self.status_lock = threading.Lock()

        self.is_running = False
        self.is_connected = False
        self.status_message = "Initializing..."
        self.reload_layout_requested = False
        self.thread = None

    def start(self):
        if not self.is_running:
            self.is_running = True
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def stop(self):
        self.is_running = False

    def load_scaled_coordinates(self):
        pos_list = []
        target_path = self.pos_path
        if not os.path.exists(target_path):
            target_path = default_pos_path

        if os.path.exists(target_path):
            try:
                with open(target_path, "r") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            parts = line.split(",")
                            if len(parts) >= 5:
                                slot_name = parts[4].strip()
                                pos_list.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), slot_name))
                            elif len(parts) == 4:
                                pos_list.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), f"S{len(pos_list)+1}"))
                            elif len(parts) == 2:
                                pos_list.append((int(parts[0]), int(parts[1]), 107, 48, f"S{len(pos_list)+1}"))
            except Exception as e:
                print(f"[{self.lot_id}] Error loading coordinates: {e}")

        # Scale coordinates to standard 1280x720 space
        target_w, target_h = 1280, 720
        scaled_pos_list = []
        for x, y, w, h, slot_id in pos_list:
            xs = int(x * (target_w / 3700.0))
            ys = int(y * (target_h / 2082.0))
            ws = int(w * (target_w / 3700.0))
            hs = int(h * (target_h / 2082.0))
            scaled_pos_list.append((xs, ys, ws, hs, slot_id, w * h))
        return scaled_pos_list

    def _create_placeholder_frame(self, message):
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        img[:] = (25, 18, 10)  # Dark KEC Navy
        for y in range(0, 720, 40):
            cv2.line(img, (0, y), (1280, y), (35, 25, 15), 1)
        for x in range(0, 1280, 40):
            cv2.line(img, (x, 0), (x, 720), (35, 25, 15), 1)

        cv2.rectangle(img, (260, 200), (1020, 520), (45, 30, 18), cv2.FILLED)
        cv2.rectangle(img, (260, 200), (1020, 520), (210, 120, 0), 2)

        cv2.putText(img, "KEC PARKSENSE · MULTI-CAMERA CCTV SYSTEM", (290, 260), cv2.FONT_HERSHEY_DUPLEX, 0.72, (0, 220, 80), 2, cv2.LINE_AA)
        cv2.putText(img, f"Facility: {self.lot_name} [{self.lot_id.upper()}]", (290, 310), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (255, 255, 255), 1, cv2.LINE_AA)
        src_disp = self.camera_source if self.camera_source else "None (Unconfigured)"
        cv2.putText(img, f"Camera Source: {src_disp[:55]}", (290, 355), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (180, 180, 180), 1, cv2.LINE_AA)
        status_col = (45, 50, 235) if "offline" in message.lower() or "error" in message.lower() else (0, 210, 255)
        cv2.putText(img, f"Status: {message}", (290, 410), cv2.FONT_HERSHEY_SIMPLEX, 0.58, status_col, 2, cv2.LINE_AA)
        cv2.putText(img, "Manage camera links via the 'Link Camera' toolbar button.", (290, 465), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (140, 140, 140), 1, cv2.LINE_AA)
        return img

    def _open_capture(self):
        src = self.camera_source
        if not src:
            return None
        try:
            if src.isdigit():
                # DirectShow USB webcam on Windows
                cap = cv2.VideoCapture(int(src), cv2.CAP_DSHOW)
            elif src.startswith("rtsp://"):
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
                cap = cv2.VideoCapture(src)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            else:
                cap = cv2.VideoCapture(src)
            return cap
        except Exception as e:
            print(f"[{self.lot_id}] Failed to open capture {src}: {e}")
            return None

    def _run(self):
        target_w, target_h = 1280, 720
        jpeg_params = [
            int(cv2.IMWRITE_JPEG_QUALITY), 82,
            int(cv2.IMWRITE_JPEG_OPTIMIZE), 1
        ]

        scaled_pos_list = self.load_scaled_coordinates()
        self.total_slots = len(scaled_pos_list)

        categories_cache = db.get_slot_categories()
        active_res = db.get_active_reservations(self.lot_id)
        res_cache = {r["slot_id"]: dict(r) for r in active_res}
        cache_counter = 0

        while self.is_running:
            if not self.camera_source:
                self.is_connected = False
                self.status_message = "No Camera Linked"
                placeholder = self._create_placeholder_frame("No CCTV Camera Linked to this Lot.")
                ret, buf = cv2.imencode('.jpg', placeholder, jpeg_params)
                if ret:
                    with self.frame_condition:
                        self.latest_frame = buf.tobytes()
                        self.latest_raw_frame = placeholder
                        self.frame_sequence_id += 1
                        self.frame_condition.notify_all()
                time.sleep(1.5)
                continue

            cap = self._open_capture()
            if cap is None or not cap.isOpened():
                self.is_connected = False
                self.status_message = "Camera Offline / Connecting..."
                placeholder = self._create_placeholder_frame(f"Camera Offline / Connecting to {self.camera_source[:40]}...")
                ret, buf = cv2.imencode('.jpg', placeholder, jpeg_params)
                if ret:
                    with self.frame_condition:
                        self.latest_frame = buf.tobytes()
                        self.latest_raw_frame = placeholder
                        self.frame_sequence_id += 1
                        self.frame_condition.notify_all()
                if cap:
                    cap.release()
                time.sleep(3.0)
                continue

            self.is_connected = True
            self.status_message = "Live Connected"
            fps = cap.get(cv2.CAP_PROP_FPS)
            delay = int(1000 / fps) if fps > 0 and fps < 100 else 30
            is_file = os.path.isfile(self.camera_source)
            frame_skip = 2 if is_file else 1

            while self.is_running:
                if self.reload_layout_requested:
                    scaled_pos_list = self.load_scaled_coordinates()
                    self.total_slots = len(scaled_pos_list)
                    self.reload_layout_requested = False

                cache_counter += 1
                if cache_counter >= 30:
                    cache_counter = 0
                    try:
                        active_res = db.get_active_reservations(self.lot_id)
                        res_cache = {r["slot_id"]: dict(r) for r in active_res}
                        categories_cache = db.get_slot_categories()
                        # Update DB free_spaces for multi-lot aggregation
                        db.update_lot(self.lot_id, self.lot_name, "Car Parking", self.total_slots, self.free_count)
                    except Exception:
                        pass

                t0 = time.time()

                if is_file and frame_skip > 1:
                    for _ in range(frame_skip - 1):
                        cap.grab()

                ok, frame = cap.read()
                if not ok:
                    if is_file:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    else:
                        print(f"[{self.lot_id}] Camera stream disconnected. Reconnecting...")
                        self.is_connected = False
                        break

                h, w = frame.shape[:2]
                if w != target_w or h != target_h:
                    frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

                annotated_frame, status_dict, free_cnt, occ_cnt = self.detector.detect(
                    frame, scaled_pos_list, categories=categories_cache, reservations=res_cache
                )

                ret, jpeg_buffer = cv2.imencode('.jpg', annotated_frame, jpeg_params)
                if ret:
                    frame_bytes = jpeg_buffer.tobytes()
                    with self.frame_condition:
                        self.latest_frame = frame_bytes
                        self.latest_raw_frame = frame
                        self.frame_sequence_id += 1
                        self.frame_condition.notify_all()

                    with self.status_lock:
                        self.status_dict = status_dict
                        self.free_count = free_cnt
                        self.occupied_count = occ_cnt
                        slots_temp = []
                        for slot_name, info in status_dict.items():
                            slots_temp.append({
                                "name": slot_name,
                                "state": info["state"],
                                "density": info.get("density", 0),
                                "bbox": info["bbox"]
                            })
                        self.slots_list = slots_temp

                elapsed = time.time() - t0
                target_sleep = ((delay * frame_skip) / 1000.0) - elapsed
                if target_sleep > 0.001:
                    time.sleep(target_sleep)

            cap.release()


class MultiCameraManager:
    """
    Coordinates multi-lot background cameras across campus facilities.
    """
    def __init__(self):
        self.workers = {}
        self.lock = threading.Lock()

    def start_all_from_db(self):
        lots = db.get_all_lots()
        for lot in lots:
            cam = lot.get("camera_source")
            if cam and str(cam).strip():
                self.start_worker(lot["id"], lot["name"], str(cam).strip(), lot.get("pos_file"))
            elif lot["id"] == "lot_a":
                # Ensure default lot_a worker always runs with carPark.mp4
                self.start_worker("lot_a", "Lot A: Engineering Wing", default_video_path, default_pos_path)

    def start_worker(self, lot_id, lot_name, camera_source, pos_file=None):
        with self.lock:
            if lot_id in self.workers:
                self.workers[lot_id].stop()
            worker = LotCameraWorker(lot_id, lot_name, camera_source, pos_file)
            self.workers[lot_id] = worker
            worker.start()
            print(f"Started camera worker for [{lot_id}]: {camera_source}")
            return worker

    def stop_worker(self, lot_id):
        with self.lock:
            if lot_id in self.workers:
                self.workers[lot_id].stop()
                del self.workers[lot_id]

    def stop_all(self):
        with self.lock:
            for w in list(self.workers.values()):
                w.stop()
            self.workers.clear()

    def get_worker(self, lot_id="lot_a"):
        with self.lock:
            if lot_id and lot_id in self.workers:
                return self.workers[lot_id]
            if "lot_a" in self.workers:
                return self.workers["lot_a"]
            if self.workers:
                return next(iter(self.workers.values()))
            return None

    def get_all_camera_status(self):
        lots = db.get_all_lots()
        result = []
        with self.lock:
            for l in lots:
                lid = l["id"]
                w = self.workers.get(lid)
                is_live = bool(w and w.is_connected)
                result.append({
                    "lot_id": lid,
                    "lot_name": l["name"],
                    "lot_type": l["lot_type"],
                    "camera_source": l.get("camera_source") or "",
                    "is_live": is_live,
                    "is_configured": bool(l.get("camera_source")),
                    "status_message": w.status_message if w else ("Live (Sim)" if l.get("is_live") else "No camera linked"),
                    "free_count": w.free_count if w else l["free_spaces"],
                    "total_capacity": w.total_slots if (w and w.total_slots > 0) else l["total_capacity"],
                    "fps": round(w.detector.fps_rolling, 1) if w else 0,
                    "latency_ms": round(w.detector.last_inference_ms, 1) if w else 0
                })
        return result

# Global camera manager instance
camera_manager = MultiCameraManager()

@app.route("/")
def dashboard():
    return render_template("dashboard.html")

# ----------------- Status & Guidance API -----------------

@app.route("/api/status")
def api_status():
    """
    Main endpoint polled by the frontend.
    Returns live slot occupancy, role categories, reservations, and role-based guidance.
    Supports query parameters: ?lot=lot_a & ?role=faculty | student | visitor
    """
    requested_lot = request.args.get("lot", "lot_a")
    requested_role = request.args.get("role", "all").lower()

    worker = camera_manager.get_worker(requested_lot)
    if worker:
        with worker.status_lock:
            slots = list(worker.slots_list)
        engine_status = worker.detector.get_engine_status()
        is_live = worker.is_connected
        active_lot_name = worker.lot_name
    else:
        slots = []
        engine_status = {"current_mode": "opencv", "last_inference_ms": 0, "fps": 0}
        is_live = False
        active_lot_name = requested_lot

    if not slots:
        return jsonify({
            "slots": [],
            "guidance": {
                "free_count": 0,
                "total": 0,
                "recommended_slot": None,
                "message": f"Initializing live campus camera feed for {active_lot_name}..."
            },
            "category_counts": {},
            "active_reservations_count": 0,
            "violations_count": 0,
            "engine": engine_status,
            "active_lot": requested_lot,
            "lot_name": active_lot_name,
            "is_live": is_live,
            "all_cameras": camera_manager.get_all_camera_status()
        })

    # Fetch DB states: categories, active reservations, violations
    categories = db.get_slot_categories()
    active_reservations = db.get_active_reservations(requested_lot)
    res_map = {r["slot_id"]: dict(r) for r in active_reservations}

    category_counts = {
        "faculty": {"free": 0, "total": 0, "reserved": 0},
        "student": {"free": 0, "total": 0, "reserved": 0},
        "visitor": {"free": 0, "total": 0, "reserved": 0},
        "handicap": {"free": 0, "total": 0, "reserved": 0}
    }

    enriched_slots = []
    ENTRANCE_SCALED = (0, 90)
    eligible_free_slots = []

    for s in slots:
        name = s["name"]
        cat = categories.get(name, "student")
        if cat not in category_counts:
            category_counts[cat] = {"free": 0, "total": 0, "reserved": 0}

        category_counts[cat]["total"] += 1

        is_reserved = name in res_map
        effective_state = s["state"]

        if is_reserved:
            category_counts[cat]["reserved"] += 1
            if effective_state == "free":
                effective_state = "reserved"

        if effective_state == "free":
            category_counts[cat]["free"] += 1
            if requested_role in ["all", cat]:
                eligible_free_slots.append(name)
        elif requested_role == "faculty" and effective_state == "reserved":
            pass

        slot_item = {
            "name": name,
            "state": effective_state,
            "original_state": s["state"],
            "category": cat,
            "bbox": s["bbox"],
            "density": s.get("density", 0),
            "reserved": is_reserved,
            "reservation_info": res_map.get(name)
        }
        enriched_slots.append(slot_item)

    # Calculate smart wayfinding
    best_slot = None
    if eligible_free_slots:
        ranked = sorted(
            eligible_free_slots,
            key=lambda s_name: distance(
                ENTRANCE_SCALED,
                slot_center(next(x["bbox"] for x in enriched_slots if x["name"] == s_name))
            )
        )
        best_slot = ranked[0]
        slot_cat = categories.get(best_slot, "general")
        msg = f"Nearest free {slot_cat.upper()} slot: {best_slot} ({active_lot_name})"
    else:
        if requested_role != "all":
            msg = f"All {requested_role.upper()} slots in {active_lot_name} are currently full."
        else:
            msg = f"{active_lot_name} is currently full. Directing to overflow lot."

    total_free = sum(c["free"] for c in category_counts.values())
    total_slots = len(enriched_slots)

    guidance = {
        "free_count": total_free,
        "total": total_slots,
        "recommended_slot": best_slot,
        "message": msg,
        "requested_role": requested_role,
        "lot_id": requested_lot
    }

    # Fetch active violations count
    violations = db.get_violations(include_resolved=False)

    return jsonify({
        "slots": enriched_slots,
        "guidance": guidance,
        "category_counts": category_counts,
        "active_reservations_count": len(active_reservations),
        "violations_count": len(violations),
        "engine": engine_status,
        "active_lot": requested_lot,
        "lot_name": active_lot_name,
        "is_live": is_live,
        "all_cameras": camera_manager.get_all_camera_status()
    })

# ----------------- Campus Gate & Pass Management API -----------------

@app.route("/api/gate/entry", methods=["POST"])
def gate_entry():
    """
    Registers vehicle arrival at campus gate.
    Allocates closest vacant spot matching driver role, and generates digital QR pass.
    """
    data = request.get_json(force=True, silent=True) or {}
    plate = data.get("plate_number", "").upper().strip()
    owner_name = data.get("owner_name", "").strip()
    role = data.get("role", "student").lower().strip()
    department = data.get("department", "").strip()
    roll_id = data.get("roll_id", "").strip()
    phone = data.get("phone", "").strip()
    assigned_slot = data.get("assigned_slot", "").strip()

    if not plate:
        return jsonify({"status": "error", "message": "Plate number is required."}), 400

    # Auto-lookup registered vehicle
    existing_veh = db.get_vehicle(plate)
    if existing_veh:
        if not owner_name:
            owner_name = existing_veh["owner_name"]
        role = existing_veh["role"]
        department = existing_veh["department"]
        roll_id = existing_veh["roll_or_employee_id"]
        phone = existing_veh["phone"]
    else:
        if not owner_name:
            owner_name = f"Driver ({plate})"
        db.register_vehicle(plate, owner_name, role, department, roll_id, phone)

    # Automatically find best free slot if not explicitly provided
    if not assigned_slot:
        categories = db.get_slot_categories()
        active_reservations = db.get_active_reservations()
        res_slots = {r["slot_id"] for r in active_reservations}

        worker = camera_manager.get_worker("lot_a")
        with worker.status_lock:
            candidates = [
                s["name"] for s in worker.slots_list
                if s["state"] == "free" and s["name"] not in res_slots
            ]

        # Prioritize slot of matching category
        role_candidates = [s for s in candidates if categories.get(s) == role]
        if role_candidates:
            assigned_slot = role_candidates[0]
        elif candidates:
            assigned_slot = candidates[0]
        else:
            assigned_slot = "WAITING-BAY"

    # Create parking session
    session_data = db.create_entry_session(plate, assigned_slot, role)
    session_data["owner_name"] = owner_name
    session_data["department"] = department
    session_data["roll_id"] = roll_id

    return jsonify({
        "status": "success",
        "message": f"Entry authorized for {plate}. Assigned slot: {assigned_slot}",
        "session": session_data
    })

@app.route("/api/gate/exit", methods=["POST"])
def gate_exit():
    """
    Processes vehicle exit by token or plate number.
    Calculates duration and fee.
    """
    data = request.get_json(force=True, silent=True) or {}
    query = data.get("query", "").strip()
    if not query:
        return jsonify({"status": "error", "message": "Pass token or plate number required."}), 400

    res = db.checkout_session(query)
    if not res:
        return jsonify({"status": "error", "message": f"No active parking session found for '{query}'."}), 404

    return jsonify({
        "status": "success",
        "message": f"Exit completed for {res['plate_number']}. Total Fee: ${res['fee']:.2f}",
        "session": res
    })

@app.route("/api/gate/sessions")
def gate_sessions():
    active = db.get_active_sessions()
    recent = db.get_recent_sessions(limit=15)
    return jsonify({"active": active, "recent": recent})

@app.route("/api/gate/vehicle/<plate>")
def gate_lookup_vehicle(plate):
    veh = db.get_vehicle(plate)
    if veh:
        return jsonify({"found": True, "vehicle": veh})
    return jsonify({"found": False})

# ----------------- Reservation API -----------------

@app.route("/api/reservations", methods=["GET", "POST"])
def reservations():
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        lot_id = data.get("lot_id", "lot_a").strip() or "lot_a"
        slot_id = data.get("slot_id", "").strip().upper()
        reserved_for = data.get("reserved_for", "").strip()
        role = data.get("role", "faculty").strip()
        plate = data.get("plate_number", "").strip().upper()
        start_time = data.get("start_time", "").strip()
        end_time = data.get("end_time", "").strip()
        duration_hours = data.get("duration_hours", 4)
        notes = data.get("notes", "").strip()

        if not slot_id or not reserved_for:
            return jsonify({"status": "error", "message": "Slot ID and Reserved For are required."}), 400

        try:
            dur_float = float(duration_hours) if duration_hours else 4.0
        except (ValueError, TypeError):
            dur_float = 4.0

        if not start_time:
            start_dt = datetime.now()
            start_time = start_dt.strftime("%Y-%m-%d %H:%M:%S")
        else:
            try:
                start_dt = datetime.strptime(start_time, "%Y-%m-%d %H:%M:%S")
            except Exception:
                start_dt = datetime.now()

        if not end_time:
            end_time = (start_dt + timedelta(hours=dur_float)).strftime("%Y-%m-%d %H:%M:%S")

        res_id = db.create_reservation(slot_id, reserved_for, role, plate, start_time, end_time, notes, dur_float, lot_id=lot_id)
        lot_obj = db.get_lot(lot_id)
        lot_name = lot_obj["name"] if lot_obj else lot_id
        return jsonify({
            "status": "success",
            "reservation_id": res_id,
            "message": f"Slot {slot_id} in {lot_name} reserved for {reserved_for} ({dur_float:g}h, until {end_time})."
        })

    else:
        requested_lot = request.args.get("lot")
        active_res = db.get_active_reservations(requested_lot)
        return jsonify({"reservations": active_res})

@app.route("/api/reservations/<int:res_id>", methods=["DELETE"])
def delete_reservation(res_id):
    db.cancel_reservation(res_id)
    return jsonify({"status": "success", "message": "Reservation cancelled."})

# ----------------- Violations API -----------------

@app.route("/api/violations", methods=["GET", "POST"])
def violations():
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        slot_id = data.get("slot_id", "").strip()
        plate = data.get("plate_number", "").strip()
        v_type = data.get("violation_type", "General Infraction").strip()
        details = data.get("details", "").strip()

        db.log_violation(slot_id, plate, v_type, details)
        return jsonify({"status": "success", "message": "Violation logged."})
    else:
        active_v = db.get_violations(include_resolved=False)
        return jsonify({"violations": active_v})

@app.route("/api/violations/resolve", methods=["POST"])
def resolve_violation():
    data = request.get_json(force=True, silent=True) or {}
    v_id = data.get("violation_id")
    if not v_id:
        return jsonify({"status": "error", "message": "violation_id is required."}), 400
    db.resolve_violation(int(v_id))
    return jsonify({"status": "success", "message": f"Violation #{v_id} resolved."})

# ----------------- Campus Analytics API -----------------

@app.route("/api/analytics")
def analytics():
    data = db.get_analytics_data()
    return jsonify(data)

# ----------------- Multi-Lot Campus API -----------------

@app.route("/api/lots", methods=["GET", "POST"])
def campus_lots():
    """
    GET: Returns aggregated campus-wide status across all parking lots from SQLite.
    POST: Adds a new parking lot to the campus system.
    """
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        name = data.get("name", "").strip()
        lot_type = data.get("lot_type", "Car Parking").strip()
        status = data.get("status", "active").strip()
        description = data.get("description", "").strip()
        camera_source = data.get("camera_source", "").strip() or None
        
        try:
            total_capacity = max(1, int(data.get("total_capacity", 50)))
        except (ValueError, TypeError):
            total_capacity = 50

        try:
            free_spaces = max(0, min(total_capacity, int(data.get("free_spaces", total_capacity))))
        except (ValueError, TypeError):
            free_spaces = total_capacity

        if not name:
            return jsonify({"status": "error", "message": "Lot name is required."}), 400

        # Generate unique lot_id
        clean_name = "".join(c if c.isalnum() else "_" for c in name.lower()).strip("_")
        while "__" in clean_name:
            clean_name = clean_name.replace("__", "_")
        if not clean_name.startswith("lot"):
            base_id = "lot_" + clean_name
        else:
            base_id = clean_name
        base_id = base_id[:25] if base_id else "lot"
        lot_id = base_id
        counter = 1
        while db.get_lot(lot_id):
            lot_id = f"{base_id}_{counter}"
            counter += 1

        is_live = 1 if camera_source else 0
        db.create_lot(
            lot_id=lot_id,
            name=name,
            lot_type=lot_type,
            total_capacity=total_capacity,
            free_spaces=free_spaces,
            description=description,
            status="live" if is_live else status,
            is_live=is_live,
            camera_source=camera_source
        )

        if camera_source:
            camera_manager.start_worker(lot_id, name, camera_source)

        return jsonify({
            "status": "success",
            "message": f"Lot '{name}' added successfully.",
            "lot_id": lot_id
        })

    # GET request: aggregate all lots across database and live camera workers
    raw_lots = db.get_all_lots()
    lots = []

    for l in raw_lots:
        lid = l["id"]
        worker = camera_manager.workers.get(lid)
        is_live = bool(worker and worker.is_connected)
        
        if worker and worker.is_connected:
            cur_free = worker.free_count
            cur_total = worker.total_slots if worker.total_slots > 0 else l["total_capacity"]
        else:
            cur_free = l["free_spaces"]
            cur_total = l["total_capacity"]

        occ_pct = int(((cur_total - cur_free) / cur_total * 100)) if cur_total > 0 else 0

        lots.append({
            "id": l["id"],
            "name": l["name"],
            "type": l["lot_type"],
            "status": "live" if is_live else l["status"],
            "free": cur_free,
            "total": cur_total,
            "occupancy_pct": occ_pct,
            "description": l.get("description", ""),
            "camera_source": l.get("camera_source") or "",
            "is_live": is_live
        })

    total_free = sum(l["free"] for l in lots)
    total_cap = sum(l["total"] for l in lots)

    return jsonify({
        "lots": lots,
        "campus_summary": {
            "total_free": total_free,
            "total_capacity": total_cap,
            "overall_occupancy_pct": int(((total_cap - total_free) / total_cap * 100)) if total_cap > 0 else 0
        }
    })

@app.route("/api/lots/<lot_id>", methods=["GET", "POST", "PUT", "DELETE"])
def manage_single_lot(lot_id):
    """
    GET: Retrieve lot details.
    POST/PUT: Update lot details.
    DELETE: Delete a non-live lot.
    """
    lot = db.get_lot(lot_id)
    if not lot:
        return jsonify({"status": "error", "message": f"Lot '{lot_id}' not found."}), 404

    if request.method == "DELETE":
        success, msg = db.delete_lot(lot_id)
        if not success:
            return jsonify({"status": "error", "message": msg}), 400
        camera_manager.stop_worker(lot_id)
        return jsonify({"status": "success", "message": msg})

    elif request.method in ["POST", "PUT"]:
        data = request.get_json(force=True, silent=True) or {}
        name = data.get("name", lot["name"]).strip()
        lot_type = data.get("lot_type", lot["lot_type"]).strip()
        status = data.get("status", lot["status"]).strip()
        description = data.get("description", lot.get("description", "")).strip()
        camera_source = data.get("camera_source")

        try:
            total_capacity = max(1, int(data.get("total_capacity", lot["total_capacity"])))
        except (ValueError, TypeError):
            total_capacity = lot["total_capacity"]

        try:
            free_spaces = max(0, min(total_capacity, int(data.get("free_spaces", lot["free_spaces"]))))
        except (ValueError, TypeError):
            free_spaces = lot["free_spaces"]

        if not name:
            return jsonify({"status": "error", "message": "Lot name cannot be empty."}), 400

        cam_str = camera_source.strip() if (camera_source is not None and isinstance(camera_source, str)) else lot.get("camera_source")

        db.update_lot(
            lot_id=lot_id,
            name=name,
            lot_type=lot_type,
            total_capacity=total_capacity,
            free_spaces=free_spaces,
            description=description,
            status=status,
            camera_source=cam_str
        )

        if cam_str:
            camera_manager.start_worker(lot_id, name, cam_str)
        elif camera_source is not None and not cam_str:
            camera_manager.stop_worker(lot_id)

        return jsonify({"status": "success", "message": f"Lot '{name}' updated successfully."})

    else: # GET
        return jsonify({"lot": lot})

# ----------------- Detection Engine Switcher API -----------------

@app.route("/api/engine", methods=["GET", "POST"])
def toggle_engine():
    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        requested_engine = data.get("engine", "opencv").lower()
        success, message = detector_manager.set_engine(requested_engine)
        return jsonify({
            "status": "success" if success else "error",
            "mode": detector_manager.mode,
            "message": message,
            "engine": detector_manager.get_engine_status()
        })
    else:
        return jsonify(detector_manager.get_engine_status())

# ----------------- Layout & Video Endpoints -----------------

@app.route("/api/layout", methods=["GET", "POST"])
def api_layout():
    # Use the lot_a worker's pos_path, fall back to default
    worker = camera_manager.get_worker("lot_a")
    active_pos_path = (worker.pos_path if worker else None) or default_pos_path

    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        slots_data = data.get("slots", [])
        
        try:
            lines = []
            for idx, s in enumerate(slots_data):
                bbox = s["bbox"]
                xs, ys, x1, y1 = bbox
                ws = x1 - xs
                hs = y1 - ys
                name = str(s.get("name", f"S{idx+1}")).strip() or f"S{idx+1}"
                cat = str(s.get("category", "student")).strip()
                
                # Persist category in DB
                db.set_slot_category(name, cat)

                # Scale back up to native 3700x2082 space
                x_native = int(xs * (3700.0 / 1280.0))
                y_native = int(ys * (2082.0 / 720.0))
                ws_native = int(ws * (3700.0 / 1280.0))
                hs_native = int(hs * (2082.0 / 720.0))
                
                lines.append(f"{x_native},{y_native},{ws_native},{hs_native},{name}\n")
                
            with open(active_pos_path, "w") as f:
                f.writelines(lines)

            # Signal the camera worker to reload its layout
            if worker:
                worker.reload_layout_requested = True

            return jsonify({"status": "success", "message": f"Saved {len(slots_data)} slots."})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500
            
    else:
        categories = db.get_slot_categories()
        pos_list = []
        if os.path.exists(active_pos_path):
            try:
                with open(active_pos_path, "r") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            parts = line.split(",")
                            if len(parts) >= 5:
                                pos_list.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), parts[4].strip()))
                            elif len(parts) == 4:
                                pos_list.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), f"S{len(pos_list)+1}"))
                            elif len(parts) == 2:
                                pos_list.append((int(parts[0]), int(parts[1]), 107, 48, f"S{len(pos_list)+1}"))
            except Exception as e:
                print(f"Error loading coordinates file: {e}")
                
        scaled_slots = []
        for idx, item in enumerate(pos_list):
            x, y, w, h, name = item
            xs = int(x * (1280.0 / 3700.0))
            ys = int(y * (720.0 / 2082.0))
            ws = int(w * (1280.0 / 3700.0))
            hs = int(h * (720.0 / 2082.0))
            scaled_slots.append({
                "name": name,
                "category": categories.get(name, "student"),
                "bbox": [xs, ys, xs + ws, ys + hs]
            })
            
        return jsonify({"slots": scaled_slots})

def gen_frames(lot_id="lot_a"):
    """
    Event-driven, low-latency MJPEG frame generator for any designated lot camera.
    Blocks on worker.frame_condition until a fresh frame is ready, completely
    preventing duplicate frame transmissions, client buffer lag, and CPU waste.
    """
    worker = camera_manager.get_worker(lot_id)
    if not worker:
        return
    last_sent_id = -1
    while worker.is_running:
        with worker.frame_condition:
            while worker.frame_sequence_id == last_sent_id:
                if not worker.frame_condition.wait(timeout=0.25):
                    break
            cur_frame = worker.latest_frame
            last_sent_id = worker.frame_sequence_id

        if cur_frame is not None:
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + cur_frame + b'\r\n')

@app.route("/video_feed")
@app.route("/video_feed/<lot_id>")
def video_feed(lot_id=None):
    if not lot_id:
        lot_id = request.args.get("lot", "lot_a")
    return Response(gen_frames(lot_id), mimetype='multipart/x-mixed-replace; boundary=frame')

@app.route("/api/stream/snapshot")
@app.route("/api/stream/snapshot/<lot_id>")
def stream_snapshot(lot_id=None):
    """
    Captures the current live video frame as a JPEG image download.
    Pass ?clean=1 to get the unannotated raw camera feed.
    """
    if not lot_id:
        lot_id = request.args.get("lot", "lot_a")
    clean = request.args.get("clean", "0") == "1"
    worker = camera_manager.get_worker(lot_id)
    if not worker:
        return jsonify({"status": "error", "message": f"Lot '{lot_id}' not found."}), 404

    with worker.frame_condition:
        raw = worker.latest_raw_frame
        annotated = worker.latest_frame

    if clean and raw is not None:
        ret, buf = cv2.imencode('.jpg', raw, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        if ret:
            return Response(
                buf.tobytes(),
                mimetype="image/jpeg",
                headers={"Content-Disposition": f"attachment; filename=kec_{lot_id}_raw.jpg"}
            )

    if annotated is not None:
        return Response(
            annotated,
            mimetype="image/jpeg",
            headers={"Content-Disposition": f"inline; filename=kec_{lot_id}_snapshot.jpg"}
        )

    return jsonify({"status": "error", "message": "No live frame currently available."}), 404

@app.route("/api/stream/config", methods=["GET", "POST"])
def stream_config():
    """
    Endpoint to dynamically toggle stream overlay layers:
    show_hud, show_boxes, show_labels, show_density, show_tint.
    """
    requested_lot = request.args.get("lot", "lot_a")
    worker = camera_manager.get_worker(requested_lot)
    detector = worker.detector if worker else None

    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        if detector:
            detector.update_config(data)
            return jsonify({"status": "success", "config": detector.config})
        return jsonify({"status": "error", "message": "Detector not found"}), 404

    if detector:
        return jsonify({"status": "success", "config": detector.config})
    return jsonify({"status": "error", "message": "Detector not found"}), 404

# ----------------- Dynamic Camera Management API -----------------

@app.route("/api/camera/sources")
def camera_sources():
    """Returns all lots with their linked camera sources and live status."""
    return jsonify({
        "status": "success",
        "cameras": camera_manager.get_all_camera_status()
    })

@app.route("/api/camera/test", methods=["POST"])
def camera_test():
    """
    Tests an RTSP / HTTP / Webcam connection on-the-fly without saving.
    """
    data = request.get_json(force=True, silent=True) or {}
    source = data.get("camera_source", "").strip()
    if not source:
        return jsonify({"status": "error", "message": "Camera source URL or index required."}), 400

    try:
        if source.isdigit():
            cap = cv2.VideoCapture(int(source), cv2.CAP_DSHOW)
        elif source.startswith("rtsp://"):
            os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
            cap = cv2.VideoCapture(source)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        else:
            cap = cv2.VideoCapture(source)

        if not cap.isOpened():
            return jsonify({"status": "error", "message": f"Could not connect to camera source '{source}'."}), 400

        ok, frame = cap.read()
        cap.release()
        if not ok or frame is None:
            return jsonify({"status": "error", "message": "Camera connected but failed to receive a video frame."}), 400

        h, w = frame.shape[:2]
        return jsonify({
            "status": "success",
            "message": f"Camera stream active! Live Resolution: {w}x{h} px.",
            "resolution": f"{w}x{h}"
        })
    except Exception as e:
        return jsonify({"status": "error", "message": f"Connection exception: {str(e)}"}), 500

@app.route("/api/camera/link", methods=["POST"])
def camera_link():
    """
    Links an RTSP/HTTP/Webcam camera to a lot and activates live AI background processing.
    """
    data = request.get_json(force=True, silent=True) or {}
    lot_id = data.get("lot_id", "").strip()
    camera_source = data.get("camera_source", "").strip()
    pos_file = data.get("pos_file", "").strip() or None

    lot = db.get_lot(lot_id)
    if not lot:
        return jsonify({"status": "error", "message": f"Lot '{lot_id}' not found."}), 404

    if not camera_source:
        db.set_lot_camera(lot_id, None, None)
        camera_manager.stop_worker(lot_id)
        return jsonify({"status": "success", "message": f"Camera unlinked from {lot['name']}."})

    db.set_lot_camera(lot_id, camera_source, pos_file)
    camera_manager.start_worker(lot_id, lot["name"], camera_source, pos_file)

    return jsonify({
        "status": "success",
        "message": f"Camera linked successfully to {lot['name']}! AI detection stream is active.",
        "lot_id": lot_id,
        "camera_source": camera_source
    })


if __name__ == "__main__":
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true' or not app.debug:
        camera_manager.start_all_from_db()
        print("KEC ParkSense Multi-Camera System initialized across campus lots.")

    app.run(debug=True, host="0.0.0.0", port=5000)
