import cv2
import numpy as np
import json
from pathlib import Path

def get_opencv_config(domain: str):
    # Load website-specific OpenCV settings.
    legends_path = Path(__file__).with_name("seat_legends.json")

    with legends_path.open("r", encoding="utf-8") as file:
        legends = json.load(file)

    domain = domain.lower().strip().rstrip(".")

    for site_domain, site_data in legends.items():
        if domain == site_domain or domain.endswith("." + site_domain):
            return site_data.get("opencv")

    return None

def detect_seatmap(image, domain: str):

    # Validate the input image.
    if image is None or image.size == 0:
        raise ValueError("Invalid input image.")

    # Convert the image to HSV color space.
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

    # Load the website-specific color configuration.
    config = get_opencv_config(domain)

    if config is None:
        raise ValueError(f"No OpenCV configuration for {domain}.")

    # Build masks from the configured HSV ranges.
    masks = {}

    for status in ["available", "occupied"]:
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)

        for color_range in config[status]:
            lower = np.array(color_range["lower"])
            upper = np.array(color_range["upper"])

            color_mask = cv2.inRange(hsv, lower, upper)
            mask = cv2.bitwise_or(mask, color_mask)

        masks[status] = mask

    blue_mask = masks["available"]
    gray_mask = masks["occupied"]

    # Detect individual seats from the color masks.
    detected_seats = []

    for mask, status in [(blue_mask, 1), (gray_mask, 2)]:
        contours, _ = cv2.findContours(
            mask,
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE
        )

        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)

            # Filter out small or irregular elements.
            if w < 20 or h < 30:
                continue

            if not 0.5 <= w / h <= 1.0:
                continue

            detected_seats.append({
                "x": x,
                "y": y,
                "width": w,
                "height": h,
                "status": status
            })

    if not detected_seats:
        raise ValueError("No seat candidates detected.")

    # Estimate the typical seat dimensions.
    median_height = np.median([
        seat["height"] for seat in detected_seats
    ])

    median_width = np.median([
        seat["width"] for seat in detected_seats
    ])

    # Group seats by vertical position.
    row_tolerance = median_height * 0.35
    rows = []

    for seat in sorted(detected_seats, key=lambda s: s["y"]):
        for row in rows:
            row_y = np.median([s["y"] for s in row])

            if abs(seat["y"] - row_y) < row_tolerance:
                row.append(seat)
                break
        else:
            rows.append([seat])

    # Remove isolated elements.
    rows = [row for row in rows if len(row) >= 3]

    # Sort seats from left to right.
    for row in rows:
        row.sort(key=lambda s: s["x"])

    # Remove horizontally isolated elements.
    max_gap = median_width * 3
    filtered_rows = []

    for row in rows:
        groups = [[row[0]]]

        for seat in row[1:]:
            previous = groups[-1][-1]

            gap = seat["x"] - (
                previous["x"] + previous["width"]
            )

            if gap > max_gap:
                groups.append([seat])
            else:
                groups[-1].append(seat)

        # Keep the largest group of aligned seats.
        largest_group = max(groups, key=len)
        filtered_rows.append(largest_group)

    rows = filtered_rows

    if not rows:
        raise ValueError("No valid seat rows detected.")

    # Detect aisles and build the seat matrix.
    matrix = []
    seat_positions = {}
    aisle_threshold = median_width * 0.8

    for row_index, row in enumerate(rows):
        matrix_row = []

        for index, seat in enumerate(row):
            if index > 0:
                previous = row[index - 1]

                gap = seat["x"] - (
                    previous["x"] + previous["width"]
                )

                # Insert an aisle when the gap is large enough.
                if gap > aisle_threshold:
                    matrix_row.append(0)

            col_index = len(matrix_row)

            seat_positions[f"{row_index},{col_index}"] = seat

            matrix_row.append(seat["status"])

        matrix.append(matrix_row)

    # Validate matrix dimensions.
    cols = len(matrix[0])

    if any(len(row) != cols for row in matrix):
        raise ValueError("Inconsistent seat matrix dimensions.")

    # Return the detected seat map.
    return {
        "rows": len(matrix),
        "cols": cols,
        "matrix": matrix,
        "seat_positions": seat_positions
    }