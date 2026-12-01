import cv2
from pathlib import Path
from seat_detection import detect_seatmap

# Load the test screenshot.
image_path = Path(__file__).with_name(
    "test_seatmap_2_avec_distinction_affichees.png"
)

image = cv2.imread(str(image_path))

if image is None:
    raise ValueError("Unable to load the image.")

# Detect the seat map.
data = detect_seatmap(image, "airfrance.fr")

matrix = data["matrix"]
seat_positions = data["seat_positions"]

# Display the generated matrix.
print("\nGenerated matrix:")

for row in matrix:
    print(row)

print(f"\nRows: {data['rows']}")
print(f"Columns: {data['cols']}")
print(f"Detected seats: {len(seat_positions)}")

available = sum(row.count(1) for row in matrix)
occupied = sum(row.count(2) for row in matrix)

print(f"Available seats: {available}")
print(f"Occupied seats: {occupied}")

# Visualize the detected seats.
result = image.copy()

for position, seat in seat_positions.items():
    x = seat["x"]
    y = seat["y"]
    w = seat["width"]
    h = seat["height"]

    color = (0, 255, 0) if seat["status"] == 1 else (0, 0, 255)

    cv2.rectangle(
        result,
        (x, y),
        (x + w, y + h),
        color,
        2
    )

# Display the results.
cv2.imshow("Original image", image)
cv2.imshow("Detected seats", result)

cv2.waitKey(0)
cv2.destroyAllWindows()