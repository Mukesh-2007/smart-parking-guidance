"""
generate_sample_lot.py
-----------------------
Creates a synthetic top-down parking lot image (parking_lot.png) for
demo/testing purposes. In a real deployment, this file would instead be a
frame grabbed from a live CCTV/webcam feed - everything downstream
(detect_slots.py) does not care where the image came from.

Run: python3 generate_sample_lot.py
"""

from PIL import Image, ImageDraw
import random
import json

WIDTH, HEIGHT = 900, 500
ROWS, COLS = 2, 6
SLOT_W, SLOT_H = 120, 200
MARGIN_X, MARGIN_Y = 60, 60
GAP_X, GAP_Y = 20, 60

random.seed(7)

img = Image.new("RGB", (WIDTH, HEIGHT), (60, 63, 68))  # asphalt gray
draw = ImageDraw.Draw(img)

slots = {}
slot_id = 0
letters = "AB"

for row in range(ROWS):
    for col in range(COLS):
        x0 = MARGIN_X + col * (SLOT_W + GAP_X)
        y0 = MARGIN_Y + row * (SLOT_H + GAP_Y)
        x1 = x0 + SLOT_W
        y1 = y0 + SLOT_H

        # draw slot boundary (lane marking yellow)
        draw.rectangle([x0, y0, x1, y1], outline=(242, 183, 5), width=3)

        slot_name = f"{letters[row]}{col + 1}"
        occupied = random.random() < 0.5

        if occupied:
            # simulate a parked car as a colored rounded rectangle
            car_color = random.choice([(200, 40, 40), (40, 70, 160), (90, 90, 90), (210, 210, 210)])
            pad = 14
            draw.rounded_rectangle(
                [x0 + pad, y0 + pad, x1 - pad, y1 - pad],
                radius=18,
                fill=car_color,
            )

        # label
        draw.text((x0 + 8, y0 + 6), slot_name, fill=(255, 255, 255))

        slots[slot_name] = {
            "bbox": [x0, y0, x1, y1],
            "ground_truth_occupied": occupied,
        }
        slot_id += 1

img.save("parking_lot.png")
with open("slot_layout.json", "w") as f:
    json.dump(slots, f, indent=2)

print(f"Generated parking_lot.png with {len(slots)} slots")
print("Slot layout saved to slot_layout.json")
