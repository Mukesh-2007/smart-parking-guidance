# ParkSense — College Smart Parking Management & Guidance System

An enterprise-grade, real-time computer-vision-powered Smart Parking System designed specifically for college campuses. It bridges OpenCV video edge density detection, role-based slot allocation (Faculty, Students, Visitors), automated gate check-in/out with Digital QR Passes, and interactive campus analytics.

---

## Key Features

1. **High-Performance Computer Vision Engine**:
   - **OpenCV Edge-Density Detector**: Ultra-fast (30+ FPS), lightweight adaptive thresholding and morphological filtering running efficiently on CPU without requiring heavy deep learning weight files.

2. **College Role & Zone Management**:
   - **Faculty / Staff Zones** (Blue): Priority bays with automated wayfinding for professors and staff.
   - **Student Zones** (Green): General bays for enrolled student vehicles.
   - **Visitor / Guest Zones** (Purple): Short-term parking for guest lecturers and parents.
   - **Handicap / EV Zones** (Cyan): Accessible parking spaces.
   - **Role-Based Wayfinding**: Guidance dynamically routes drivers to the closest vacant bay matching their role.

3. **Faculty & VIP Slot Reservations**:
   - Reserve specific bays for department heads, professors, or keynote speakers.
   - Reserved slots show in amber/yellow with the professor's name and are protected from general allocation.

4. **Campus Gate & Digital QR Passes**:
   - **Fast Entry Check-in**: Automatic vehicle lookup by license plate or Student Roll Number.
   - **Digital QR Parking Permit**: Generates a printable digital pass with assigned bay, timestamp, and token.
   - **Automated Exit & Settlement**: Calculates elapsed parking duration and applies college fee policies (free for Faculty, nominal for visitors).

5. **Campus Rush-Hour Analytics**:
   - Powered by Chart.js.
   - Tracks hourly arrival curves (8:00 AM class arrival rush, 1:00 PM lunch surge, 4:30 PM departure peak).
   - Category distribution (Faculty vs Student vs Visitor).
   - Daily turnover rate and average parking duration metrics.

6. **Security & Parking Violations**:
   - Real-time logging of parking infractions (e.g., student car parked in faculty bay, overstay alerts).
   - Security personnel can review and resolve alerts with one click.

7. **Multi-Lot Campus Monitoring**:
   - Monitor multiple campus areas:
     - **Lot A: Engineering Wing** (Live AI video stream)
     - **Lot B: Library & Admin Block** (Overflow parking)
     - **Lot C: Sports Complex & Two-Wheelers** (Bicycle and scooter pavilion)

---

## System Architecture

```
                                  ┌──────────────────────────────────────────────┐
                                  │       ParkSense College Campus System        │
                                  └──────────────────────────────────────────────┘
                                                         │
           ┌───────────────────────────┬─────────────────┴─────────────┬──────────────────────────┐
           ▼                           ▼                               ▼                          ▼
  ┌─────────────────┐        ┌──────────────────┐            ┌──────────────────┐       ┌──────────────────┐
  │ OpenCV Engine   │        │ College Gate &   │            │ Role Zones &     │       │ Campus Analytics │
  │ (Vision Edge)   │        │ Digital QR Pass  │            │ Reservations     │       │ & Security Logs  │
  ├─────────────────┤        ├──────────────────┤            ├──────────────────┤       ├──────────────────┤
  │ - OpenCV density│        │ - Vehicle Entry  │            │ - Faculty Zones  │       │ - Peak hour rush │
  │ - Fast CPU feed │        │ - Exit & Billing │            │ - Student Zones  │       │ - Utilization %  │
  │ - Real-time ROI │        │ - Digital QR slip│            │ - Visitor Spaces │       │ - Violations     │
  │   occupancy math│        │ - SQLite DB      │            │ - VIP Booking    │       │ - Multi-lot view │
  └─────────────────┘        └──────────────────┘            └──────────────────┘       └──────────────────┘
```

---

## File Structure

| File | Role |
|---|---|
| `app.py` | Main Flask application containing REST endpoints, background camera processing, and wayfinding. |
| `detection_engine.py` | OpenCV edge-density computer vision detection layer with real-time video annotation. |
| `db.py` | SQLite database layer managing campus vehicles, parking sessions, reservations, lots, and violations. |
| `templates/dashboard.html` | High-impact KEC institutional portal with White, Green, and Blue styling, live video, QR pass modal, and charts. |
| `parking_space_picker.py` | Interactive desktop tool for manual slot annotation. |
| `detect_video_occupancy.py` | Standalone script for testing video frame detection. |

---

## Quick Start Guide

### 1. Install Dependencies
```bash
pip install flask opencv-python pillow numpy ultralytics torch torchvision
```

### 2. Run the Application
```bash
python app.py
```
Open your browser at **`http://localhost:5000`** to access the live dashboard.

---

## API Summary

- `GET /api/status?role=faculty|student|visitor` — Live slot states, category breakdown, and role-filtered wayfinding.
- `GET /api/engine` — Retrieve active computer vision engine status and inference latency.
- `GET /video_feed` — Ultra-low-latency, event-driven MJPEG camera stream with real-time HUD annotations.
- `GET /api/stream/snapshot` — Instant video frame snapshot download (pass `?clean=1` for raw unannotated feed).
- `GET /api/stream/config` & `POST /api/stream/config` — Real-time stream overlay toggles (HUD, bounding boxes, labels, density %, glow tint).
- `POST /api/gate/entry` — Check-in vehicle, auto-assign slot, generate pass.
- `POST /api/gate/exit` — Check-out vehicle and calculate fee.
- `GET /api/gate/sessions` — List active campus parkings.
- `GET /api/reservations` & `POST /api/reservations` — Manage faculty slot reservations.
- `GET /api/analytics` — Campus occupancy trends and rush-hour data for Chart.js.
- `GET /api/violations` & `POST /api/violations/resolve` — Security alerts watch.
- `GET /api/lots` — Aggregated campus-wide multi-lot metrics and summary.
- `POST /api/lots` — Create and add a new campus parking lot/zone.
- `POST /api/lots/<lot_id>` — Update an existing lot's name, type, capacity, free spaces, or status.
- `DELETE /api/lots/<lot_id>` — Remove a custom parking lot from the database.
