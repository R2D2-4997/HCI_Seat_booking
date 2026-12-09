"""
Diagnostic tool for the OpenCV seat detection.

Saves, in diagnostics/output/ (ignored by Git):
  <image>_background.png  background mask (white = background)
  <image>_candidates.png  every candidate shape (orange) and the seats kept
                          in the final grid (green = available, red = unavailable)
and prints the resulting matrix.

Usage (from the backend folder):
    .venv/Scripts/python.exe diagnostics/diagnose_seatmap.py test_seatmap.png [domain]
"""

import sys
from pathlib import Path

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from seat_detection import (  # noqa: E402
    background_mask, detect_seatmap, find_seat_candidates, quantize_colors
)

OUTPUT_DIR = Path(__file__).resolve().parent / "output"


def main():
    image_path = Path(sys.argv[1])
    if not image_path.is_absolute():
        image_path = BACKEND_DIR / image_path
    domain = sys.argv[2] if len(sys.argv) > 2 else ""

    image = cv2.imread(str(image_path))
    if image is None:
        raise SystemExit(f"Unable to load {image_path}")

    OUTPUT_DIR.mkdir(exist_ok=True)
    stem = image_path.stem
    print(f"Image: {image_path.name} {image.shape[1]}x{image.shape[0]}, domain: {domain or '(none)'}")

    background = background_mask(quantize_colors(image), image)
    cv2.imwrite(str(OUTPUT_DIR / f"{stem}_background.png"), background.astype(np.uint8) * 255)

    candidates, _ = find_seat_candidates(image)
    annotated = image.copy()
    for c in candidates:
        cv2.rectangle(annotated, (c["x"], c["y"]), (c["x"] + c["width"], c["y"] + c["height"]), (0, 165, 255), 1)
    print(f"Candidates: {len(candidates)}")

    try:
        result = detect_seatmap(image, domain)
    except ValueError as error:
        print(f"detect_seatmap failed: {error}")
    else:
        for seat in result["seat_positions"].values():
            color = (0, 200, 0) if seat["status"] == 1 else (0, 0, 255)
            x, y, w, h = seat["x"], seat["y"], seat["width"], seat["height"]
            cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)

        available = sum(row.count(1) for row in result["matrix"])
        occupied = sum(row.count(2) for row in result["matrix"])
        print(f"Matrix {result['rows']}x{result['cols']}: {len(result['seat_positions'])} seats "
              f"({available} available, {occupied} unavailable)")
        for row in result["matrix"]:
            print(" ", row)

    cv2.imwrite(str(OUTPUT_DIR / f"{stem}_candidates.png"), annotated)
    print(f"Images saved in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
