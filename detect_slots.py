"""
detect_slots.py
-----------------
DETECTION LAYER of the Smart Parking Guidance System.

Today: reads a frame (image) and uses OpenCV edge-density analysis to decide
if each marked slot is free or occupied.

Tomorrow (hardware upgrade path): this file is the ONLY thing that needs to
change. Replace get_slot_status() internals with a function that reads
IR/ultrasonic sensor values (e.g. over Serial/MQTT from an ESP32) and returns
the exact same dictionary shape. Nothing in app.py, the guidance logic, or
the dashboard needs to change.

Detection approach (baseline, explainable in a report):
  1. Crop each slot's bounding box (ROI) from the frame.
  2. Convert to grayscale + run Canny edge detection.
  3. An EMPTY slot is mostly flat asphalt -> very few edges.
     An OCCUPIED slot has a car -> much higher edge density.
  4. Threshold the edge pixel ratio to classify free/occupied.

  This baseline script is intentionally simple so it is fast, dependency-light, and easy
  to demo.
"""

import cv2
import json
import numpy as np


def load_layout(layout_path="slot_layout.json"):
    with open(layout_path, "r") as f:
        return json.load(f)


def get_slot_status(image_path="parking_lot.png", layout_path="slot_layout.json",
                     color_distance_threshold=18.0, asphalt_bgr=(60, 63, 68)):
    """
    Returns a dict like:
        {"A1": "free", "A2": "occupied", ...}

    This is the ONLY function the rest of the system calls. Swap its guts
    for a hardware-sensor reader later and everything downstream keeps working.

    Detection logic: compare each slot ROI's mean color against the known
    empty-asphalt color. A large color distance means something (a car) is
    covering the slot. (A real deployment would instead train a small
    classifier so it isn't tied to a fixed asphalt color / fixed camera.)
    """
    layout = load_layout(layout_path)
    frame = cv2.imread(image_path)
    if frame is None:
        raise FileNotFoundError(f"Could not read {image_path}")

    asphalt = np.array(asphalt_bgr, dtype=np.float32)

    status = {}
    for slot_name, info in layout.items():
        x0, y0, x1, y1 = info["bbox"]
        # shrink the ROI slightly so we don't pick up the yellow boundary lines
        pad = 14
        roi = frame[y0 + pad:y1 - pad, x0 + pad:x1 - pad]

        mean_color = roi.reshape(-1, 3).mean(axis=0)
        distance = np.linalg.norm(mean_color - asphalt)

        status[slot_name] = "occupied" if distance > color_distance_threshold else "free"

    return status


def evaluate_against_ground_truth(status, layout_path="slot_layout.json"):
    """Quick accuracy check against the synthetic ground truth (demo only)."""
    layout = load_layout(layout_path)
    correct = 0
    for slot_name, predicted in status.items():
        truth = "occupied" if layout[slot_name]["ground_truth_occupied"] else "free"
        if truth == predicted:
            correct += 1
    return correct / len(status)


if __name__ == "__main__":
    result = get_slot_status()
    print("Detected slot status:")
    for slot, state in result.items():
        print(f"  {slot}: {state}")

    acc = evaluate_against_ground_truth(result)
    print(f"\nAccuracy vs ground truth: {acc * 100:.1f}%")
