import cv2
import numpy as np
from pathlib import Path

# Load the test screenshot.
image_path = Path(__file__).with_name(
    "test_seatmap_2_avec_distinction_affichees.png"
)

image = cv2.imread(str(image_path))

if image is None:
    raise ValueError("Unable to load the image.")

# Convert the image to HSV color space.
hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)

# Detect blue seats.
lower_blue = np.array([80, 40, 40])
upper_blue = np.array([140, 255, 255])

blue_mask = cv2.inRange(hsv, lower_blue, upper_blue)

# Detect gray seats.
lower_gray = np.array([0, 0, 110])
upper_gray = np.array([179, 20, 165])

gray_mask = cv2.inRange(hsv, lower_gray, upper_gray)

# Highlight detected colors.
result = image.copy()

result[blue_mask > 0] = (0, 255, 0)
result[gray_mask > 0] = (0, 0, 255)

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

        # Draw a bounding box around each candidate.
        cv2.rectangle(
            result,
            (x, y),
            (x + w, y + h),
            (255, 0, 255),
            2
        )

print(f"Detected candidates: {len(detected_seats)}")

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

print(f"Filtered seats: {sum(len(row) for row in rows)}")

# Display detected rows.
print(f"Detected rows: {len(rows)}")

for index, row in enumerate(rows):
    print(f"Row {index + 1}: {len(row)} seats")

# Detect aisles and build the seat matrix.
matrix = []
aisle_threshold = median_width * 0.8

for row in rows:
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

        matrix_row.append(seat["status"])

    matrix.append(matrix_row)

# Display the generated matrix.
print("\nGenerated matrix:")

for row in matrix:
    print(row)

print(f"\nRows: {len(matrix)}")
print(f"Columns per row: {[len(row) for row in matrix]}")

available = sum(row.count(1) for row in matrix)
occupied = sum(row.count(2) for row in matrix)

print(f"Available seats: {available}")
print(f"Occupied seats: {occupied}")

# Display the results.
cv2.imshow("Original image", image)
cv2.imshow("Blue mask", blue_mask)
cv2.imshow("Gray mask", gray_mask)
cv2.imshow("Classification", result)

cv2.waitKey(0)
cv2.destroyAllWindows()