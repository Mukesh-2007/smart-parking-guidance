"""
simulate.py
-----------
Helper script to simulate parking events by modifying slot occupancies, 
redrawing parking_lot.png, and updating slot_layout.json.

Usage:
  python simulate.py toggle <slot_name>   (e.g., python simulate.py toggle A5)
  python simulate.py random
"""

import json
import random
import sys
from PIL import Image, ImageDraw

WIDTH, HEIGHT = 900, 500
ROWS, COLS = 2, 6
SLOT_W, SLOT_H = 120, 200
MARGIN_X, MARGIN_Y = 60, 60
GAP_X, GAP_Y = 20, 60

def draw_lot(slots):
    img = Image.new("RGB", (WIDTH, HEIGHT), (60, 63, 68))  # asphalt gray
    draw = ImageDraw.Draw(img)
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
            occupied = slots[slot_name]["ground_truth_occupied"]

            if occupied:
                # Use stored color or select random color if not present
                car_color = slots[slot_name].get("car_color", [200, 40, 40])
                pad = 14
                draw.rounded_rectangle(
                    [x0 + pad, y0 + pad, x1 - pad, y1 - pad],
                    radius=18,
                    fill=tuple(car_color),
                )
            
            # label
            draw.text((x0 + 8, y0 + 6), slot_name, fill=(255, 255, 255))

    img.save("parking_lot.png")

def main():
    try:
        with open("slot_layout.json", "r") as f:
            slots = json.load(f)
    except FileNotFoundError:
        print("Error: slot_layout.json not found. Run generate_sample_lot.py first.")
        sys.exit(1)

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python simulate.py toggle <slot_name>  - Toggle a specific slot (e.g. A5)")
        print("  python simulate.py random             - Randomize all slots")
        sys.exit(0)

    cmd = sys.argv[1].lower()
    if cmd == "toggle":
        if len(sys.argv) < 3:
            print("Error: Specify a slot name to toggle (e.g., A5)")
            sys.exit(1)
        slot_name = sys.argv[2].upper()
        if slot_name not in slots:
            print(f"Error: Slot {slot_name} does not exist.")
            sys.exit(1)

        # Toggle occupancy
        is_occupied = not slots[slot_name]["ground_truth_occupied"]
        slots[slot_name]["ground_truth_occupied"] = is_occupied
        if is_occupied:
            slots[slot_name]["car_color"] = random.choice([[200, 40, 40], [40, 70, 160], [90, 90, 90], [210, 210, 210]])
        else:
            slots[slot_name].pop("car_color", None)

        print(f"Toggled slot {slot_name} to {'occupied' if is_occupied else 'free'}")

    elif cmd == "random":
        for slot_name, info in slots.items():
            occupied = random.random() < 0.5
            info["ground_truth_occupied"] = occupied
            if occupied:
                info["car_color"] = random.choice([[200, 40, 40], [40, 70, 160], [90, 90, 90], [210, 210, 210]])
            else:
                info.pop("car_color", None)
        print("Randomized all slot states.")
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)

    # Save and redraw
    with open("slot_layout.json", "w") as f:
        json.dump(slots, f, indent=2)
    draw_lot(slots)
    print("Updated parking_lot.png and slot_layout.json successfully!")

if __name__ == "__main__":
    main()
