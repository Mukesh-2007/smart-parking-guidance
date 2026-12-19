"""
detect_video_occupancy.py
-------------------------
Processes a video frame or a custom image of the parking lot using traditional 
OpenCV image processing (adaptive thresholding + pixel density check) to determine
which slots are occupied or free.

Usage:
  python detect_video_occupancy.py --frame 600
  python detect_video_occupancy.py --image path/to/image.jpg
"""

import argparse
import cv2
import numpy as np
import os

video_path = r"c:\Users\mukes\Downloads\carPark.mp4"
pos_path = r"c:\Users\mukes\Downloads\CarParkPos"
output_image_path = r"C:\Users\mukes\.gemini\antigravity-ide\brain\52a86022-0dc3-4c03-a2e5-d554f14c6e25\video_detection_result.jpg"

def process_frame(frame, pos_list, source_desc):
    # Preprocessing frame for edge density detection
    imgGray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    imgBlur = cv2.GaussianBlur(imgGray, (3, 3), 1)
    imgThreshold = cv2.adaptiveThreshold(imgBlur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                         cv2.THRESH_BINARY_INV, 9, 10)
    imgMedian = cv2.medianBlur(imgThreshold, 3)
    kernel = np.ones((3, 3), np.uint8)
    imgDilate = cv2.dilate(imgMedian, kernel, iterations=1)

    annotated_frame = frame.copy()
    free_count = 0
    occupied_count = 0
    status_dict = {}

    for item in pos_list:
        if len(item) == 6:
            xs, ys, ws, hs, slot_id, original_area = item
        else:
            xs, ys, ws, hs, slot_id = item
            original_area = ws * hs

        imgCrop = imgDilate[ys : ys + hs, xs : xs + ws]
        count = cv2.countNonZero(imgCrop)
        
        # Determine dynamic density threshold based on slot area to filter out small object noise
        density_threshold = 0.175 if original_area < 8000 else 0.11
        area = ws * hs
        density = count / area if area > 0 else 0
        is_occupied = density >= density_threshold
        
        state = "occupied" if is_occupied else "free"
        status_dict[slot_id] = state

        color = (0, 0, 255) if is_occupied else (0, 255, 0)
        cv2.rectangle(annotated_frame, (xs, ys), (xs + ws, ys + hs), color, 2)
        cv2.putText(annotated_frame, f"{slot_id} ({ws}x{hs}) {int(density*100)}%", (xs + 2, ys + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.35, color, 1)
        
        if is_occupied:
            occupied_count += 1
        else:
            free_count += 1

    # Overlay status bar
    cv2.rectangle(annotated_frame, (0, 0), (450, 50), (0, 0, 0), cv2.FILLED)
    cv2.putText(annotated_frame, f"PARKING STATUS ({source_desc})", (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
    cv2.putText(annotated_frame, f"Free: {free_count} | Occupied: {occupied_count}", (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

    return annotated_frame, free_count, occupied_count, status_dict

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frame", type=int, default=0, help="Frame index to process from the video (0 to 848)")
    parser.add_argument("--image", type=str, default="", help="Path to a custom image to process instead of a video frame")
    parser.add_argument("--live", action="store_true", help="Run real-time frame-by-frame occupancy detection with a live window")
    args = parser.parse_args()

    # Determine layout mode:
    # If the user specifies park_img1.avif, it's a completely different vertical parking lot layout.
    is_vertical_layout = args.image and "park_img1" in os.path.basename(args.image)

    # 1. Coordinate generation
    pos_list = []
    
    # Try loading from CarParkPos file first
    loaded_from_file = False
    if os.path.exists(pos_path):
        try:
            with open(pos_path, "r") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        parts = line.split(",")
                        if len(parts) >= 5:
                            slot_name = parts[4].strip()
                            pos_list.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), slot_name))
                            loaded_from_file = True
                        elif len(parts) == 4:
                            pos_list.append((int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]), f"S{len(pos_list)+1}"))
                            loaded_from_file = True
                        elif len(parts) == 2:
                            pos_list.append((int(parts[0]), int(parts[1]), 107, 48, f"S{len(pos_list)+1}"))
                            loaded_from_file = True
        except Exception as e:
            print(f"Error loading coordinates file: {e}")

    # Fallback to defaults if coordinates file was not loaded or empty
    if not loaded_from_file:
        if is_vertical_layout:
            print("No coordinates file found or empty. Using default vertical layout...")
            zones = [
                (61, 235, 3), (235, 784, 9), (800, 1033, 4), (1033, 1520, 8),
                (1535, 1778, 4), (1778, 2016, 4), (2016, 2265, 4), (2265, 2510, 4),
                (2530, 2757, 4), (2757, 2996, 4), (2996, 3242, 4), (3242, 3517, 4),
                (3517, 3680, 3)
            ]
            for x_start, x_end, num_slots in zones:
                w = (x_end - x_start) / num_slots
                for i in range(num_slots):
                    x = int(x_start + i * w)
                    slot_w = int(w) - 4
                    pos_list.append((x, 223, slot_w, 257, f"S{len(pos_list)+1}"))
                    pos_list.append((x, 490, slot_w, 257, f"S{len(pos_list)+1}"))
                    pos_list.append((x, 1449, slot_w, 281, f"S{len(pos_list)+1}"))
                    pos_list.append((x, 1737, slot_w, 281, f"S{len(pos_list)+1}"))
        else:
            print("No coordinates file found or empty. Using default horizontal layout (requires CarParkPos file)...")
            if not os.path.exists(pos_path):
                print(f"Error: {pos_path} not found.")
                exit(1)

    print(f"Loaded {len(pos_list)} slot coordinates.")

    # Scale coordinates once to target resolution 1280x720 for optimized speed
    target_w, target_h = 1280, 720
    scaled_pos_list = []
    for x, y, w, h, slot_id in pos_list:
        xs = int(x * (target_w / 3700.0))
        ys = int(y * (target_h / 2082.0))
        ws = int(w * (target_w / 3700.0))
        hs = int(h * (target_h / 2082.0))
        scaled_pos_list.append((xs, ys, ws, hs, slot_id, w * h))

    # 2. Execution mode
    if args.live:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            print(f"Error: Could not open video at {video_path}")
            exit(1)

        window_name = "Smart Parking Live Feed"
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window_name, 1280, 720)

        print("\n--- LIVE PLAYBACK CONTROLS ---")
        print("q                  : Quit live feed")

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        delay = int(1000 / fps) if fps > 0 else 30

        # Run at 15 FPS (processing every 2nd frame) to cut decoding overhead in half
        frame_skip = 2
        import time

        while True:
            start_time = time.time()

            # Fast-forward intermediate frames
            for _ in range(frame_skip - 1):
                cap.grab()

            frame_idx = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
            ok, frame = cap.read()
            if not ok:
                # Loop back to beginning for continuous demo
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue

            h, w = frame.shape[:2]
            if w != target_w or h != target_h:
                frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

            source_desc = f"Video Frame {frame_idx}/{total_frames}"
            annotated_frame, free_count, occupied_count, status_dict = process_frame(frame, scaled_pos_list, source_desc)

            cv2.imshow(window_name, annotated_frame)

            # POST status_dict & base64 encoded frame to Flask app server
            try:
                ret, jpeg_buffer = cv2.imencode('.jpg', annotated_frame)
                if ret:
                    import base64
                    import json
                    import urllib.request
                    
                    frame_b64 = base64.b64encode(jpeg_buffer).decode('utf-8')
                    payload = {
                        "status": status_dict,
                        "frame": frame_b64
                    }
                    
                    req = urllib.request.Request(
                        "http://localhost:5000/api/update",
                        data=json.dumps(payload).encode('utf-8'),
                        headers={'Content-Type': 'application/json'},
                        method='POST'
                    )
                    with urllib.request.urlopen(req, timeout=0.15) as response:
                        pass
            except Exception:
                # Silently ignore connection issues (e.g. if Flask app is not running yet)
                pass

            # Cap the frame rate dynamically based on time elapsed
            elapsed = int((time.time() - start_time) * 1000)
            sleep_time = max(1, (delay * frame_skip) - elapsed)
            key = cv2.waitKey(sleep_time) & 0xFF
            if key == ord('q'):
                break

        cap.release()
        cv2.destroyAllWindows()
        print("Live playback stopped.")

    else:
        # Image loading and resizing
        if args.image:
            if not os.path.exists(args.image):
                print(f"Error: Image {args.image} not found.")
                exit(1)
            # Load image using PIL to support AVIF/WEBP/PNG/JPG
            try:
                from PIL import Image
                pil_img = Image.open(args.image)
                frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
            except Exception as e:
                print(f"Error loading image with Pillow: {e}")
                exit(1)
                
            h, w = frame.shape[:2]
            if w != target_w or h != target_h:
                frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
                
            source_desc = f"Image: {os.path.basename(args.image)}"
        else:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened():
                print(f"Error: Could not open video at {video_path}")
                exit(1)
            
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            frame_idx = max(0, min(args.frame, total_frames - 1))
            
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
            ok, frame = cap.read()
            cap.release()
            
            if not ok:
                print(f"Error: Could not read frame {frame_idx} from video.")
                exit(1)
            
            h, w = frame.shape[:2]
            if w != target_w or h != target_h:
                frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
            source_desc = f"Video Frame {frame_idx}"

        annotated_frame, free_count, occupied_count, status_dict = process_frame(frame, scaled_pos_list, source_desc)

        os.makedirs(os.path.dirname(output_image_path), exist_ok=True)
        cv2.imwrite(output_image_path, annotated_frame)
        print(f"Processed {source_desc}. Free: {free_count}, Occupied: {occupied_count}")
        print(f"Saved visual detection result to {output_image_path}")

if __name__ == "__main__":
    main()

