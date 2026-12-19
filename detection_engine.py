"""
detection_engine.py
-------------------
High-Performance Computer Vision Detection & Annotation Engine for KEC ParkSense.

Features:
  1. O(1) Integral Image Acceleration:
     Direct uint8 integral image computation on dilated edge masks, turning
     bounding-box non-zero pixel counting into 4-point constant-time lookups (sub-millisecond inference).
  2. Dual-Threshold Schmitt Trigger Hysteresis & Temporal Smoothing:
     Eliminates rapid flickering caused by shadows, camera noise, or passing vehicles.
     Maintains per-slot Exponential Moving Average (EMA) and multi-frame debounce confirmation.
  3. Dynamic Role & Reservation Integration:
     Visual highlights for Faculty (Blue), Student (Green), Visitor (Purple),
     Handicap (Cyan), and VIP/Faculty Reserved (Amber Gold) bays.
  4. Modern Institutional Top HUD & Semi-Transparent Tint Overlays:
     High-tech translucent illuminated slot fills, status pills, and HUD with live FPS,
     latency in milliseconds, and campus occupancy progress bar.
"""

import cv2
import numpy as np
import time
from datetime import datetime


# Role-based color palette in BGR format
ROLE_COLORS_BGR = {
    "faculty": (235, 120, 0),     # Royal Blue (#0052cc)
    "student": (50, 205, 50),     # Emerald Green (#008751)
    "visitor": (195, 75, 140),    # Amethyst Purple (#7c3aed)
    "handicap": (220, 215, 0),    # Cyan / Aqua (#06b6d4)
    "general": (65, 200, 85)      # Mint Green
}

OCCUPIED_COLOR_BGR = (45, 50, 235)   # Vivid Crimson / Rose Red
RESERVED_COLOR_BGR = (20, 185, 250)   # Amber Gold


class OpenCVDensityDetector:
    def __init__(self, debounce_frames=3, ema_alpha=0.35):
        self.kernel = np.ones((3, 3), np.uint8)
        self.debounce_frames = max(1, debounce_frames)
        self.ema_alpha = ema_alpha
        
        # State tracking per slot for hysteresis & debouncing:
        # slot_id -> {
        #   "state": "free" | "occupied",
        #   "pending_state": "free" | "occupied",
        #   "counter": int,
        #   "density_ema": float
        # }
        self.slot_tracker = {}

    def detect(self, frame, pos_list, categories=None, reservations=None, config=None):
        """
        Processes frame using adaptive thresholding, morphological dilation,
        and O(1) integral image density counting with hysteresis stabilization.
        """
        categories = categories or {}
        reservations = reservations or {}
        config = config or {}

        show_hud = config.get("show_hud", True)
        show_boxes = config.get("show_boxes", True)
        show_labels = config.get("show_labels", True)
        show_density = config.get("show_density", True)
        show_tint = config.get("show_tint", True)

        H, W = frame.shape[:2]

        # 1. Image preprocessing
        imgGray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        imgBlur = cv2.GaussianBlur(imgGray, (3, 3), 1)
        imgThreshold = cv2.adaptiveThreshold(
            imgBlur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, 9, 10
        )
        imgMedian = cv2.medianBlur(imgThreshold, 3)
        imgDilate = cv2.dilate(imgMedian, self.kernel, iterations=1)

        # 2. O(1) Integral Image Acceleration
        # Direct integral on uint8 mask: each non-zero pixel (255) adds 255 to integral accumulator.
        # Density count inside (x1, y1) to (x2, y2) = sum // 255 in 4 array lookups.
        integral = cv2.integral(imgDilate)

        status_dict = {}
        free_count = 0
        occupied_count = 0
        reserved_count = 0

        # Preparation for transparent overlay layer
        overlay = frame.copy() if (show_tint or show_boxes) else None

        for item in pos_list:
            if len(item) == 6:
                xs, ys, ws, hs, slot_id, original_area = item
            elif len(item) == 5:
                xs, ys, ws, hs, slot_id = item
                original_area = ws * hs
            else:
                xs, ys, ws, hs = item[:4]
                slot_id = f"S{len(status_dict)+1}"
                original_area = ws * hs

            # Safe clamped coordinates
            x1 = max(0, min(W, xs))
            y1 = max(0, min(H, ys))
            x2 = max(0, min(W, xs + ws))
            y2 = max(0, min(H, ys + hs))
            area = (x2 - x1) * (y2 - y1)

            # Instant O(1) integral density lookup
            if area > 0:
                pixel_sum = int(integral[y2, x2] - integral[y1, x2] - integral[y2, x1] + integral[y1, x1])
                nonzero_count = pixel_sum // 255
                raw_density = nonzero_count / float(area)
            else:
                raw_density = 0.0

            # 3. Dual-Threshold Hysteresis & Temporal Smoothing
            is_small_bay = (original_area < 8000)
            thresh_high = 0.170 if is_small_bay else 0.115
            thresh_low = 0.115 if is_small_bay else 0.075

            if slot_id not in self.slot_tracker:
                initial_state = "occupied" if raw_density >= thresh_high else "free"
                self.slot_tracker[slot_id] = {
                    "state": initial_state,
                    "pending_state": initial_state,
                    "counter": 0,
                    "density_ema": raw_density
                }

            tracker = self.slot_tracker[slot_id]
            # Update EMA density
            tracker["density_ema"] = (self.ema_alpha * raw_density) + ((1.0 - self.ema_alpha) * tracker["density_ema"])
            smoothed_density = tracker["density_ema"]
            current_state = tracker["state"]

            # Schmitt Trigger / Dual Threshold
            if current_state == "free":
                candidate_state = "occupied" if smoothed_density >= thresh_high else "free"
            else:
                candidate_state = "free" if smoothed_density <= thresh_low else "occupied"

            # Multi-frame debounce confirmation
            if candidate_state != current_state:
                if candidate_state == tracker["pending_state"]:
                    tracker["counter"] += 1
                    if tracker["counter"] >= self.debounce_frames:
                        tracker["state"] = candidate_state
                        tracker["counter"] = 0
                else:
                    tracker["pending_state"] = candidate_state
                    tracker["counter"] = 1
            else:
                tracker["pending_state"] = current_state
                tracker["counter"] = 0

            effective_state = tracker["state"]

            # Check if reserved in DB
            is_reserved = (slot_id in reservations)
            cat = categories.get(slot_id, "student").lower()

            if is_reserved:
                reserved_count += 1
                display_state = "reserved" if effective_state == "free" else "occupied"
            else:
                display_state = effective_state

            if display_state == "occupied":
                occupied_count += 1
            else:
                free_count += 1

            status_dict[slot_id] = {
                "state": display_state,
                "physical_state": effective_state,
                "density": round(float(smoothed_density), 3),
                "raw_density": round(float(raw_density), 3),
                "bbox": [x1, y1, x2, y2],
                "category": cat,
                "reserved": is_reserved,
                "reservation_info": reservations.get(slot_id)
            }

            # 4. Rendering Slot Overlays
            if overlay is not None:
                if display_state == "occupied":
                    slot_color = OCCUPIED_COLOR_BGR
                elif is_reserved:
                    slot_color = RESERVED_COLOR_BGR
                else:
                    slot_color = ROLE_COLORS_BGR.get(cat, ROLE_COLORS_BGR["general"])

                # Translucent fill
                if show_tint:
                    cv2.rectangle(overlay, (x1, y1), (x2, y2), slot_color, cv2.FILLED)

        # Blend transparent overlays into frame
        if overlay is not None and show_tint:
            annotated_frame = cv2.addWeighted(overlay, 0.22, frame, 0.78, 0)
        else:
            annotated_frame = frame.copy()

        # 5. Draw crisp borders, header tags, and density labels
        if show_boxes:
            for slot_id, info in status_dict.items():
                x1, y1, x2, y2 = info["bbox"]
                st = info["state"]
                is_res = info["reserved"]
                cat = info["category"]
                density_val = info["density"]

                if st == "occupied":
                    border_color = OCCUPIED_COLOR_BGR
                elif is_res:
                    border_color = RESERVED_COLOR_BGR
                else:
                    border_color = ROLE_COLORS_BGR.get(cat, ROLE_COLORS_BGR["general"])

                # Outer slot boundary
                cv2.rectangle(annotated_frame, (x1, y1), (x2, y2), border_color, 2)

                if show_labels:
                    # Slot tag text
                    if is_res:
                        res_holder = info.get("reservation_info", {}).get("reserved_for", "VIP")
                        # Shorten name if too long
                        res_short = res_holder.split()[0] if res_holder else "VIP"
                        tag_text = f"{slot_id} [RES: {res_short}]"
                    else:
                        role_tag = cat[:3].upper()
                        tag_text = f"{slot_id} [{role_tag}]"

                    if show_density:
                        tag_text += f" {int(density_val * 100)}%"

                    # Pill label background
                    (tw, th), baseline = cv2.getTextSize(tag_text, cv2.FONT_HERSHEY_SIMPLEX, 0.33, 1)
                    label_y2 = min(H, y1 + th + 6)
                    label_x2 = min(W, x1 + tw + 8)

                    cv2.rectangle(annotated_frame, (x1, y1), (label_x2, label_y2), (20, 20, 25), cv2.FILLED)
                    cv2.rectangle(annotated_frame, (x1, y1), (label_x2, label_y2), border_color, 1)

                    text_color = (255, 255, 255)
                    cv2.putText(
                        annotated_frame,
                        tag_text,
                        (x1 + 4, y1 + th + 2),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.33,
                        text_color,
                        1,
                        cv2.LINE_AA
                    )

        return annotated_frame, status_dict, free_count, occupied_count


class ParkingDetectorManager:
    """
    Manager layer coordinating frame detection, latency tracking, HUD rendering,
    and video overlay customizations.
    """
    def __init__(self, preferred_engine="opencv"):
        self.mode = "opencv"
        self.opencv_detector = OpenCVDensityDetector()
        self.last_inference_ms = 0.0
        self.fps_rolling = 30.0
        self.last_frame_timestamp = time.time()
        
        # User-customizable overlay options
        self.config = {
            "show_hud": True,
            "show_boxes": True,
            "show_labels": True,
            "show_density": True,
            "show_tint": True
        }

    def update_config(self, new_config):
        if isinstance(new_config, dict):
            for k, v in new_config.items():
                if k in self.config:
                    self.config[k] = bool(v)

    def set_engine(self, engine_name):
        return True, "OpenCV Computer Vision Engine Active"

    def get_engine_status(self):
        return {
            "current_mode": "opencv",
            "last_inference_ms": round(self.last_inference_ms, 2),
            "fps": round(self.fps_rolling, 1),
            "config": dict(self.config)
        }

    def detect(self, frame, pos_list, categories=None, reservations=None):
        t0 = time.time()

        # Update FPS rolling estimate
        dt = t0 - self.last_frame_timestamp
        self.last_frame_timestamp = t0
        if dt > 0:
            instant_fps = 1.0 / dt
            self.fps_rolling = (0.2 * instant_fps) + (0.8 * self.fps_rolling)

        # Run core detector
        annotated_frame, status_dict, free_count, occupied_count = self.opencv_detector.detect(
            frame,
            pos_list,
            categories=categories,
            reservations=reservations,
            config=self.config
        )

        self.last_inference_ms = (time.time() - t0) * 1000.0

        # Draw Institutional HUD Banner if enabled
        if self.config.get("show_hud", True):
            total_slots = len(pos_list)
            occ_pct = int(((total_slots - free_count) / total_slots * 100)) if total_slots > 0 else 0
            res_count = sum(1 for s in status_dict.values() if s.get("reserved"))

            hud_w = 780
            hud_h = 58
            
            # Semi-transparent deep navy card
            hud_bg = (30, 20, 10) # BGR
            cv2.rectangle(annotated_frame, (0, 0), (hud_w, hud_h), hud_bg, cv2.FILLED)
            cv2.line(annotated_frame, (0, hud_h), (hud_w, hud_h), (210, 120, 0), 2) # Blue accent line

            # Line 1: Institutional Title + Latency / FPS
            cv2.putText(
                annotated_frame,
                "KEC PARKSENSE",
                (14, 22),
                cv2.FONT_HERSHEY_DUPLEX,
                0.58,
                (0, 230, 80), # Emerald Green
                1,
                cv2.LINE_AA
            )
            cv2.putText(
                annotated_frame,
                "· REAL-TIME AI VISION [INTEGRAL O(1)]",
                (175, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (255, 255, 255),
                1,
                cv2.LINE_AA
            )

            latency_fps_txt = f"{self.last_inference_ms:.1f}ms · {self.fps_rolling:.0f} FPS"
            cv2.putText(
                annotated_frame,
                latency_fps_txt,
                (hud_w - 145, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.40,
                (0, 220, 255), # Amber/Yellow
                1,
                cv2.LINE_AA
            )

            # Line 2: Occupancy summary metrics
            stat_txt = f"Free: {free_count}  |  Occupied: {occupied_count}  |  Reserved: {res_count}  |  Total: {total_slots}  ({occ_pct}% Occ)"
            cv2.putText(
                annotated_frame,
                stat_txt,
                (14, 44),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                (240, 240, 240),
                1,
                cv2.LINE_AA
            )

            # Mini visual occupancy progress bar on top HUD
            bar_x = hud_w - 240
            bar_y = 35
            bar_w = 220
            bar_h = 10
            cv2.rectangle(annotated_frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (60, 60, 70), cv2.FILLED)
            fill_w = int(bar_w * (occ_pct / 100.0))
            if fill_w > 0:
                bar_color = (45, 50, 235) if occ_pct > 85 else (0, 210, 80)
                cv2.rectangle(annotated_frame, (bar_x, bar_y), (bar_x + fill_w, bar_y + bar_h), bar_color, cv2.FILLED)
            cv2.rectangle(annotated_frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h), (120, 120, 130), 1)

        return annotated_frame, status_dict, free_count, occupied_count
