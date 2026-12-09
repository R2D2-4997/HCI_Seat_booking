"""
Automated tests of the seat map pipeline (no Gemini call: Gemini is mocked).

Run from the backend folder:
    .venv/Scripts/python.exe -m unittest discover -s tests -v

Real screenshots are not in the repository: the tests that need them are
skipped when the files are missing. The synthetic seat maps imitate other
booking website styles (colours, sizes, layouts); they test the generic
detection, not the real websites.
"""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from schemas import SeatmapPayload  # noqa: E402
from seat_detection import detect_seatmap, find_site_config  # noqa: E402
from seatmap_fusion import fuse_seatmaps, normalize_seatmap  # noqa: E402

REFERENCE = BACKEND_DIR / "test_seatmap_2_avec_distinction_affichees.png"
SECOND = BACKEND_DIR / "test_seatmap.png"

REFERENCE_MATRIX = [
    [2, 2, 2, 0, 1, 2, 1],
    [2, 2, 2, 0, 2, 2, 2],
    [2, 2, 1, 0, 1, 2, 1],
    [1, 2, 1, 0, 1, 2, 1],
    [1, 2, 1, 0, 1, 2, 1],
    [2, 2, 2, 0, 2, 1, 2],
    [2, 1, 2, 0, 1, 1, 2],
    [2, 2, 1, 0, 1, 1, 1],
]


def draw_seatmap(layout, style):
    """Draws a synthetic seat map. `layout` is a matrix (0 aisle, 1, 2)."""
    w, h = style["seat"]
    gap, aisle, margin = style["gap"], style["aisle"], 60
    rows, cols = len(layout), len(layout[0])
    width = margin * 2 + cols * (w + gap) + aisle * sum(1 for v in layout[0] if v == 0)
    height = margin * 2 + rows * (h + style["row_gap"]) + 80

    image = np.full((height, width + 300, 3), style["page"], np.uint8)
    # Cabin floor, then a side panel with text, like a real booking page.
    cv2.rectangle(image, (margin // 2, margin // 2), (width - margin // 2, height - margin // 2), style["floor"], -1)
    cv2.rectangle(image, (width + 20, 20), (width + 280, 200), (60, 40, 20), -1)
    for i in range(6):
        cv2.putText(image, "Seat legend text", (width + 30, 240 + 25 * i),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (40, 40, 40), 1)

    for r, row in enumerate(layout):
        x = margin
        y = margin + r * (h + style["row_gap"])
        cv2.putText(image, str(r + 1), (margin - 30, y + h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
        for value in row:
            if value == 0:
                x += aisle
                continue
            color = style["available"] if value == 1 else style["occupied"]
            cv2.rectangle(image, (x, y), (x + w - 1, y + h - 1), color, -1)
            if style.get("border"):
                cv2.rectangle(image, (x, y), (x + w - 1, y + h - 1), style["border"], 1)
            if style.get("cross") and value == 2:
                cv2.line(image, (x + 4, y + 4), (x + w - 5, y + h - 5), style["cross"], 2)
                cv2.line(image, (x + w - 5, y + 4), (x + 4, y + h - 5), style["cross"], 2)
            x += w + gap
    return image


LAYOUT_3_3 = [
    [1, 2, 2, 0, 1, 1, 2],
    [2, 2, 1, 0, 2, 1, 1],
    [1, 1, 1, 0, 2, 2, 2],
    [2, 1, 2, 0, 1, 2, 1],
    [1, 2, 1, 0, 1, 1, 1],
    [2, 2, 2, 0, 2, 1, 2],
]

LAYOUT_2_4_2 = [
    [1, 2, 0, 1, 1, 2, 1, 0, 2, 1],
    [2, 2, 0, 1, 2, 2, 1, 0, 1, 1],
    [1, 1, 0, 2, 2, 1, 1, 0, 2, 2],
    [1, 2, 0, 1, 1, 1, 2, 0, 1, 2],
    [2, 1, 0, 2, 1, 2, 1, 0, 1, 1],
]

# Colours in BGR.
STYLES = {
    "green_on_white": dict(seat=(36, 40), gap=6, aisle=40, row_gap=14, page=(255, 255, 255),
                           floor=(245, 245, 245), available=(80, 170, 60), occupied=(170, 170, 170)),
    "small_seats": dict(seat=(16, 18), gap=4, aisle=20, row_gap=8, page=(255, 255, 255),
                        floor=(235, 235, 235), available=(200, 120, 30), occupied=(150, 150, 150)),
    "touching_with_border": dict(seat=(44, 48), gap=0, aisle=50, row_gap=10, page=(250, 250, 250),
                                 floor=(230, 228, 226), available=(140, 60, 10), occupied=(120, 118, 115),
                                 border=(255, 255, 255)),
    "grey_with_cross": dict(seat=(40, 44), gap=5, aisle=45, row_gap=12, page=(255, 255, 255),
                            floor=(240, 240, 240), available=(230, 160, 90), occupied=(190, 190, 190),
                            cross=(90, 90, 90)),
    "dark_theme": dict(seat=(38, 38), gap=6, aisle=40, row_gap=12, page=(30, 30, 30),
                       floor=(50, 50, 50), available=(60, 200, 240), occupied=(110, 110, 110)),
}


class SyntheticStyles(unittest.TestCase):

    def check(self, layout, style_name):
        result = detect_seatmap(draw_seatmap(layout, STYLES[style_name]), "unknown-airline.example")
        self.assertEqual(result["matrix"], layout, style_name)

    def test_styles_3_3(self):
        for name in STYLES:
            with self.subTest(style=name):
                self.check(LAYOUT_3_3, name)

    def test_layout_2_4_2(self):
        for name in ["green_on_white", "touching_with_border"]:
            with self.subTest(style=name):
                self.check(LAYOUT_2_4_2, name)

    def test_missing_seat_stays_empty(self):
        # A seat hidden by a tooltip: the grid keeps its place, as 0.
        style = STYLES["green_on_white"]
        image = draw_seatmap(LAYOUT_3_3, style)
        w, h = style["seat"]
        x, y = 60, 60 + 2 * (h + style["row_gap"])
        cv2.rectangle(image, (x - 2, y - 2), (x + w + 1, y + h + 1), style["floor"], -1)

        result = detect_seatmap(image, "")
        expected = [row[:] for row in LAYOUT_3_3]
        expected[2][0] = 0
        self.assertEqual(result["matrix"], expected)


@unittest.skipUnless(REFERENCE.exists(), "reference screenshot not available")
class RealScreenshots(unittest.TestCase):

    def test_reference_without_site_config(self):
        result = detect_seatmap(cv2.imread(str(REFERENCE)), "")
        self.assertEqual(result["matrix"], REFERENCE_MATRIX)

    def test_reference_with_site_config(self):
        result = detect_seatmap(cv2.imread(str(REFERENCE)), "www.airfrance.fr")
        self.assertEqual(result["matrix"], REFERENCE_MATRIX)

    @unittest.skipUnless(SECOND.exists(), "second screenshot not available")
    def test_second_screenshot(self):
        # Seats 21A-C are hidden by a tooltip: they stay empty (0).
        result = detect_seatmap(cv2.imread(str(SECOND)), "")
        self.assertEqual(result["matrix"], [
            [0, 0, 0, 0, 2, 2, 2, 0, 2, 2, 2],
            [2, 2, 2, 0, 2, 1, 2, 0, 2, 1, 2],
            [2, 2, 2, 0, 2, 2, 1, 0, 1, 1, 1],
            [1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1],
            [2, 2, 2, 0, 1, 1, 1, 0, 1, 1, 1],
            [2, 2, 1, 0, 1, 1, 1, 0, 1, 1, 1],
            [2, 2, 2, 0, 2, 1, 2, 0, 2, 1, 2],
            [2, 2, 2, 0, 1, 1, 1, 0, 2, 2, 2],
        ])


def fake_gemini(matrix, first_row=1, letters="ABCDEFGHJK", wrong=()):
    """A Gemini-like answer: ids from row numbers and letters, some errors."""
    ai_matrix, metadata = [], {}
    for r, row in enumerate(matrix):
        ai_row, letter = [], 0
        for c, value in enumerate(row):
            if value == 0:
                ai_row.append(0)
                continue
            ai_value = 3 - value if (r, c) in wrong else value
            ai_row.append(ai_value)
            metadata[f"{r},{c}"] = {
                "id": f"{first_row + r}{letters[letter]}",
                "price": "20 EUR" if ai_value == 1 else None,
                "status": "available" if ai_value == 1 else "occupied",
            }
            letter += 1
        ai_matrix.append(ai_row)
    return {"rows": len(ai_matrix), "cols": len(ai_matrix[0]), "matrix": ai_matrix, "seatsMetadata": metadata}


class Fusion(unittest.TestCase):

    def setUp(self):
        image = draw_seatmap(LAYOUT_3_3, STYLES["green_on_white"])
        self.opencv = detect_seatmap(image, "")

    def test_opencv_status_wins_and_ids_are_rebuilt(self):
        ai = fake_gemini(LAYOUT_3_3, first_row=21, wrong={(0, 0), (3, 5)})
        fused = fuse_seatmaps(self.opencv, ai)
        self.assertEqual(fused["matrix"], LAYOUT_3_3)
        self.assertEqual(fused["seatsMetadata"]["0,0"]["id"], "21A")
        self.assertEqual(fused["seatsMetadata"]["5,6"]["id"], "26F")
        # Gemini was wrong on 0,0: no price kept for a reclassified seat.
        self.assertIsNone(fused["seatsMetadata"]["0,0"]["price"])

    def test_gemini_with_an_extra_row(self):
        # Gemini also reads a partly visible row above the map.
        extra = [[2, 2, 2, 0, 2, 2, 2]] + LAYOUT_3_3
        fused = fuse_seatmaps(self.opencv, fake_gemini(extra, first_row=20))
        self.assertEqual(fused["seatsMetadata"]["0,0"]["id"], "21A")

    def test_unusual_colour_convention_follows_gemini(self):
        # A site where green means "taken": Gemini reads the legend and
        # disagrees on every green seat, so that colour is reclassified.
        flipped = [[3 - v if v else 0 for v in row] for row in LAYOUT_3_3]
        fused = fuse_seatmaps(self.opencv, fake_gemini(flipped))
        self.assertEqual(fused["matrix"], flipped)

    def test_unalignable_results_raise(self):
        ai = fake_gemini([[1, 1, 0, 1, 1, 1, 1, 1]] * 2)
        with self.assertRaises(ValueError):
            fuse_seatmaps(self.opencv, ai)


class Normalization(unittest.TestCase):

    def test_ragged_gemini_matrix(self):
        result = normalize_seatmap({
            "matrix": [[0, 0, 0], [1, 2], [1, 0, 2, 1], [0, 0]],
            "seatsMetadata": {"1,0": {"id": "1A", "price": "10", "status": "occupied"}, "1,2": {"id": "x"}},
        })
        self.assertEqual(result["matrix"], [[1, 2, 0, 0], [1, 0, 2, 1]])
        self.assertEqual((result["rows"], result["cols"]), (2, 4))
        # Keys shifted with the removed first row, status follows the matrix.
        self.assertEqual(result["seatsMetadata"]["0,0"], {"id": "1A", "price": "10", "status": "available"})
        self.assertEqual(set(result["seatsMetadata"]), {"0,0", "0,1", "1,0", "1,2", "1,3"})

    def test_unknown_values_become_empty(self):
        result = normalize_seatmap({"matrix": [[1, 7, 2]]})
        self.assertEqual(result["matrix"], [[1, 0, 2]])


class Domains(unittest.TestCase):

    def test_national_air_france_domains(self):
        for domain in ["www.airfrance.fr", "www.airfrance.co.kr", "wwws.airfrance.co.kr", "airfrance.com"]:
            self.assertIsNotNone(find_site_config(domain), domain)
        self.assertIsNone(find_site_config("www.koreanair.com"))


class Endpoint(unittest.TestCase):
    """The FastAPI handler with a mocked Gemini."""

    def call(self, image, gemini):
        _, png = cv2.imencode(".png", image)
        import base64
        payload = SeatmapPayload(
            image_base64="data:image/png;base64," + base64.b64encode(png.tobytes()).decode(),
            domain="unknown-airline.example",
        )
        # Never overwrite the real last screenshot kept for diagnostics.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(main, "LAST_REQUEST_IMAGE", Path(folder) / "last.png"), \
                mock.patch.object(main, "analyze_seatmap_with_vision", gemini):
            return asyncio.run(main.process_seatmap(payload))

    def test_hybrid(self):
        image = draw_seatmap(LAYOUT_3_3, STYLES["green_on_white"])
        response = self.call(image, lambda *a, **k: fake_gemini(LAYOUT_3_3, wrong={(1, 1)}))
        self.assertEqual(response["source"], "hybrid_vision")
        self.assertEqual(response["matrix"], LAYOUT_3_3)
        self.assertEqual(response["seats_metadata"]["1,1"]["id"], "2B")

    def test_gemini_failure_uses_opencv(self):
        def failing(*args, **kwargs):
            raise RuntimeError("quota exceeded")

        response = self.call(draw_seatmap(LAYOUT_3_3, STYLES["dark_theme"]), failing)
        self.assertEqual(response["source"], "opencv_only")
        self.assertEqual(response["matrix"], LAYOUT_3_3)

    def test_opencv_failure_uses_normalized_gemini(self):
        blank = np.full((300, 300, 3), 255, np.uint8)
        ragged = {"matrix": [[1, 2, 0, 1], [2, 1]], "seatsMetadata": {}}
        response = self.call(blank, lambda *a, **k: ragged)
        self.assertEqual(response["source"], "vision_ai")
        self.assertEqual(response["matrix"], [[1, 2, 0, 1], [2, 1, 0, 0]])

    def test_incompatible_results_keep_gemini(self):
        image = draw_seatmap(LAYOUT_3_3, STYLES["green_on_white"])
        gemini_layout = [[1, 1, 0, 1, 1, 1, 1, 1]] * 2
        response = self.call(image, lambda *a, **k: fake_gemini(gemini_layout))
        self.assertEqual(response["source"], "vision_ai")
        self.assertEqual(response["matrix"], gemini_layout)

    def test_seat_boxes_are_sent(self):
        # Every OpenCV seat comes with its rectangle in the screenshot, and
        # the rectangle really covers a seat of the drawn image.
        image = draw_seatmap(LAYOUT_3_3, STYLES["green_on_white"])
        response = self.call(image, lambda *a, **k: fake_gemini(LAYOUT_3_3))
        metadata = response["seats_metadata"]
        seats = [key for key, info in metadata.items()]
        self.assertTrue(seats)
        for key in seats:
            x, y, w, h = metadata[key]["box"]
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)
            centre = image[y + h // 2, x + w // 2]
            self.assertFalse((centre == 255).all(), f"seat {key} box is on the background")

    def test_dom_layout_is_normalized(self):
        payload = SeatmapPayload(dynamic_layout={
            "rows": 2, "cols": 4,
            "matrix": [[1, 2, 0, 1], [1, 1]],
            "seatsMetadata": {"0,0": {"id": "1A", "price": "10 €", "status": "available"}},
        })
        response = asyncio.run(main.process_seatmap(payload))
        self.assertEqual(response["source"], "dom")
        self.assertEqual(response["matrix"], [[1, 2, 0, 1], [1, 1, 0, 0]])
        self.assertEqual(response["seats_metadata"]["0,0"]["id"], "1A")


if __name__ == "__main__":
    unittest.main()
