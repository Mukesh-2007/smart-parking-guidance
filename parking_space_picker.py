r"""
parking_space_picker.py
-------------------------
Interactive tool to manually define, add, or delete parking slot coordinates by clicking and dragging.
Shows live occupancy feedback (Red = Occupied, Green = Free) while editing.

Usage:
  python parking_space_picker.py --image "C:/Users/mukes/Downloads/park_img1.avif"
  python parking_space_picker.py --video "C:/Users/mukes/Downloads/carPark.mp4"
"""

import argparse
import cv2
import numpy as np
import os
from PIL import Image

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=str, default="", help="Path to the parking lot image")
    parser.add_argument("--video", type=str, default="", help="Path to the parking lot video (uses first frame)")
    parser.add_argument("--output", type=str, default=r"c:\Users\mukes\Downloads\CarParkPos", 
                        help="File to save coordinates (default: c:\\Users\\mukes\\Downloads\\CarParkPos)")
    args = parser.parse_args()

    # Determine input source
    if args.image:
        if not os.path.exists(args.image):
            print(f"Error: Image {args.image} not found.")
            return
        try:
            pil_img = Image.open(args.image)
            img_original = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        except Exception as e:
            print(f"Error loading image: {e}")
            return
    elif args.video:
        if not os.path.exists(args.video):
            print(f"Error: Video {args.video} not found.")
            return
        cap = cv2.VideoCapture(args.video)
        success, img_original = cap.read()
        cap.release()
        if not success:
            print("Error: Could not read first frame of video.")
            return
    else:
        # Default to standard video first frame
        default_vid = r"c:\Users\mukes\Downloads\carPark.mp4"
        if os.path.exists(default_vid):
            cap = cv2.VideoCapture(default_vid)
            success, img_original = cap.read()
            cap.release()
        else:
            print("Error: Please specify --image or --video parameter.")
            return

    # Resize to standard coordinate system resolution
    target_w, target_h = 3700, 2082
    img = cv2.resize(img_original, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

    # Preprocessing frame for edge density detection (once at startup)
    imgGray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    imgBlur = cv2.GaussianBlur(imgGray, (3, 3), 1)
    imgThreshold = cv2.adaptiveThreshold(imgBlur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                         cv2.THRESH_BINARY_INV, 25, 10)
    imgMedian = cv2.medianBlur(imgThreshold, 5)
    kernel = np.ones((3, 3), np.uint8)
    imgDilate = cv2.dilate(imgMedian, kernel, iterations=1)

    # Load existing positions if file exists
    pos_list = []
    if os.path.exists(args.output):
        try:
            with open(args.output, "r") as f:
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
            print(f"Loaded {len(pos_list)} existing slots from {args.output}")
        except Exception as e:
            print(f"Error loading coordinates file: {e}")

    # Drag-and-draw state variables
    drawing = False
    ix, iy = -1, -1
    cx, cy = -1, -1

    def save_positions():
        try:
            with open(args.output, "w") as f:
                for idx, item in enumerate(pos_list):
                    x, y, w, h = item[:4]
                    name = item[4] if len(item) > 4 else f"S{idx+1}"
                    f.write(f"{x},{y},{w},{h},{name}\n")
        except Exception as e:
            print(f"Error saving coordinates file: {e}")

    def mouse_click(event, x, y, flags, param):
        nonlocal pos_list, drawing, ix, iy, cx, cy
        
        # 1. Left button down: Start drawing rectangle
        if event == cv2.EVENT_LBUTTONDOWN:
            drawing = True
            ix, iy = x, y
            cx, cy = x, y
            
        # 2. Mouse move: Update preview coordinate
        elif event == cv2.EVENT_MOUSEMOVE:
            if drawing:
                cx, cy = x, y
                
        # 3. Left button up: Finish drawing rectangle
        elif event == cv2.EVENT_LBUTTONUP:
            if drawing:
                drawing = False
                x_start = min(ix, x)
                y_start = min(iy, y)
                w = abs(ix - x)
                h = abs(iy - y)
                # Only add if it's not a tiny accidental click
                if w > 5 and h > 5:
                    pos_list.append((x_start, y_start, w, h, f"S{len(pos_list)+1}"))
                    save_positions()
            
        # 4. Right click: Delete clicked slot
        elif event == cv2.EVENT_RBUTTONDOWN:
            for i, (pos_x, pos_y, w, h) in enumerate(pos_list):
                if pos_x < x < pos_x + w and pos_y < y < pos_y + h:
                    pos_list.pop(i)
                    save_positions()
                    break

    window_name = "Parking Space Picker"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 1280, 720)
    cv2.setMouseCallback(window_name, mouse_click)

    print("\n--- CONTROLS ---")
    print("Click & Drag Mouse : Draw a slot manually")
    print("Right Click        : Remove slot at cursor position")
    print("q                  : Save positions & Quit")

    while True:
        img_display = img.copy()
        
        free_count = 0
        occupied_count = 0
        
        # Draw and evaluate all existing slots in real-time
        for idx, item in enumerate(pos_list):
            x, y, w, h = item[:4]
            name = item[4] if len(item) > 4 else f"S{idx+1}"
            # Crop image threshold once inside this slot bounds
            if x >= 0 and y >= 0 and x + w <= target_w and y + h <= target_h:
                imgCrop = imgDilate[y : y + h, x : x + w]
                count = cv2.countNonZero(imgCrop)
            else:
                count = 0
                
            area = w * h
            density_threshold = 0.175 if area < 8000 else 0.11
            density = count / area if area > 0 else 0
            is_occupied = density >= density_threshold
            
            if is_occupied:
                occupied_count += 1
                color = (0, 0, 255)  # Red for Occupied
            else:
                free_count += 1
                color = (0, 255, 0)  # Green for Free
                
            cv2.rectangle(img_display, (x, y), (x + w, y + h), color, 2)
            cv2.putText(img_display, f"{name} ({int(density*100)}%)", (x + 2, y + 15), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.35, color, 1)

        # Draw real-time preview rectangle while dragging
        if drawing:
            cv2.rectangle(img_display, (ix, iy), (cx, cy), (0, 255, 255), 2)
            preview_w = abs(ix - cx)
            preview_h = abs(iy - cy)
            cv2.putText(img_display, f"Size: {preview_w}x{preview_h}", (min(ix, cx) + 5, min(iy, cy) - 10), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

        # Draw details overlay panel
        cv2.rectangle(img_display, (10, 10), (700, 105), (0, 0, 0), cv2.FILLED)
        cv2.putText(img_display, "Interactive Live Occupancy Editor", (20, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(img_display, "Click & Drag left mouse button to draw slots. Right click to delete.", (20, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (200, 200, 200), 1)
        cv2.putText(img_display, f"Free: {free_count} | Occupied: {occupied_count} | q: Save & Exit", (20, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

        cv2.imshow(window_name, img_display)
        key = cv2.waitKey(1) & 0xFF
        
        if key == ord('q'):
            break

    cv2.destroyAllWindows()
    save_positions()
    print(f"Saved total of {len(pos_list)} coordinates to {args.output}")

if __name__ == "__main__":
    main()
