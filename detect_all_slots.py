import cv2
import numpy as np
import os
from PIL import Image

image_path = r"C:\Users\mukes\Downloads\park_img1.avif"
output_image_path = r"C:\Users\mukes\.gemini\antigravity-ide\brain\52a86022-0dc3-4c03-a2e5-d554f14c6e25\video_detection_result_all.jpg"

# Predefined slot threshold
occupancy_pixel_threshold = 900

# Vertical slot columns layout defined by yellow divider peaks:
# [235, 784, 1033, 1535, 1778, 2016, 2265, 2515, 2757, 2996, 3242, 3517]
zones = [
    # Group 1 (Left section)
    (61, 235, 3),      # 3 slots
    (235, 784, 9),     # 9 slots
    # Group 2 (Center-Left section)
    (800, 1033, 4),    # 4 slots
    (1033, 1520, 8),   # 8 slots
    # Group 3 (Center-Right section)
    (1535, 1778, 4),   # 4 slots
    (1778, 2016, 4),   # 4 slots
    (2016, 2265, 4),   # 4 slots
    (2265, 2510, 4),   # 4 slots
    # Group 4 (Right section)
    (2530, 2757, 4),   # 4 slots
    (2757, 2996, 4),   # 4 slots
    (2996, 3242, 4),   # 4 slots
    (3242, 3517, 4),   # 4 slots
    (3517, 3680, 3)    # 3 slots
]

# Generate vertical slot coordinates
pos_list = []
for x_start, x_end, num_slots in zones:
    w = (x_end - x_start) / num_slots
    for i in range(num_slots):
        x = int(x_start + i * w)
        slot_w = int(w) - 4
        
        # Row 1 (Upper Middle)
        pos_list.append((x, 223, slot_w, 257, "R1"))
        # Row 2 (Lower Middle)
        pos_list.append((x, 490, slot_w, 257, "R2"))
        # Row 3 (Upper Bottom)
        pos_list.append((x, 1449, slot_w, 281, "R3"))
        # Row 4 (Lower Bottom)
        pos_list.append((x, 1737, slot_w, 281, "R4"))

print(f"Generated {len(pos_list)} vertical slot coordinates.")

pil_img = Image.open(image_path)
frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

# Resize to standard coordinates resolution
target_w, target_h = 3700, 2082
frame = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

# Preprocessing frame for edge density detection
imgGray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
imgBlur = cv2.GaussianBlur(imgGray, (3, 3), 1)
imgThreshold = cv2.adaptiveThreshold(imgBlur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY_INV, 25, 16)
imgMedian = cv2.medianBlur(imgThreshold, 5)
kernel = np.ones((3, 3), np.uint8)
imgDilate = cv2.dilate(imgMedian, kernel, iterations=1)

annotated_frame = frame.copy()
free_count = 0
occupied_count = 0
valid_slots_count = 0

for x, y, w, h, label in pos_list:
    # Ensure coordinates are within image bounds
    if x + w > target_w or y + h > target_h:
        continue
        
    imgCrop = imgDilate[y : y + h, x : x + w]
    count = cv2.countNonZero(imgCrop)
    
    is_occupied = count >= occupancy_pixel_threshold
    valid_slots_count += 1
    
    color = (0, 0, 255) if is_occupied else (0, 255, 0)
    cv2.rectangle(annotated_frame, (x, y), (x + w, y + h), color, 2)
    cv2.putText(annotated_frame, f"{label} ({w}x{h})", (x + 2, y + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.3, color, 1)
    
    if is_occupied:
        occupied_count += 1
    else:
        free_count += 1

# Overlay status bar
cv2.rectangle(annotated_frame, (0, 0), (650, 60), (0, 0, 0), cv2.FILLED)
cv2.putText(annotated_frame, f"FULL PARKING LOT DETECTOR (Vertical Slots)", (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
cv2.putText(annotated_frame, f"Total slots: {valid_slots_count} | Free: {free_count} | Occupied: {occupied_count}", (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1)

# Ensure output directory exists and save frame
os.makedirs(os.path.dirname(output_image_path), exist_ok=True)
cv2.imwrite(output_image_path, annotated_frame)
print(f"Processed image. Valid: {valid_slots_count}, Free: {free_count}, Occupied: {occupied_count}")
print(f"Saved result to {output_image_path}")
