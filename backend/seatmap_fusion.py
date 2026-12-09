import re
from collections import Counter

# ============================================================
# Combines the OpenCV seat grid with the Gemini analysis.
#
# OpenCV gives the structure (rows, columns, aisles) and the status of
# each seat. Gemini gives what OpenCV cannot read: seat identifiers and
# prices. The two grids do not need to match exactly: seats are paired
# row by row, then identifiers are rebuilt from the row numbers and
# column letters that Gemini agrees on most.
# ============================================================

SEAT_ID = re.compile(r"^\s*(\d{1,3})\s*([A-Z])\s*$", re.IGNORECASE)


def seats_by_row(matrix):
    # Column indexes of the seats (non-zero cells) of each row.
    return [[c for c, value in enumerate(row) if value != 0] for row in matrix]


def best_row_offset(cv_rows, ai_rows):
    # Gemini may add or skip a partly visible row at the top or bottom.
    # Pick the row shift that gives the most rows with the same seat count.
    best_offset, best_score = 0, -1

    for offset in range(-len(ai_rows) + 1, len(cv_rows)):
        score = sum(
            1 for r, cv_row in enumerate(cv_rows)
            if 0 <= r - offset < len(ai_rows) and len(cv_row) == len(ai_rows[r - offset])
        )
        if score > best_score:
            best_offset, best_score = offset, score

    return best_offset, best_score


def pair_seats(cv_matrix, ai_matrix):
    # Pairs each OpenCV seat with the Gemini seat at the same place,
    # only in rows where both found the same number of seats.
    cv_rows, ai_rows = seats_by_row(cv_matrix), seats_by_row(ai_matrix)
    offset, score = best_row_offset(cv_rows, ai_rows)

    if score < max(1, len(cv_rows) // 2):
        return {}

    pairs = {}
    for r, cv_row in enumerate(cv_rows):
        ai_r = r - offset
        if 0 <= ai_r < len(ai_rows) and len(cv_row) == len(ai_rows[ai_r]):
            for cv_c, ai_c in zip(cv_row, ai_rows[ai_r]):
                pairs[(r, cv_c)] = (ai_r, ai_c)

    return pairs


def most_common(values):
    values = [v for v in values if v is not None]
    return Counter(values).most_common(1)[0][0] if values else None


def fuse_seatmaps(opencv_result, ai_result):

    cv_matrix = [row[:] for row in opencv_result["matrix"]]
    ai_matrix = ai_result.get("matrix") or []
    ai_metadata = ai_result.get("seatsMetadata") or {}

    pairs = pair_seats(cv_matrix, ai_matrix)

    if not pairs:
        raise ValueError("Gemini and OpenCV grids could not be aligned.")

    # Row numbers and column letters, voted from Gemini's identifiers.
    row_votes, col_votes = {}, {}
    for (r, c), (ai_r, ai_c) in pairs.items():
        match = SEAT_ID.match(str(ai_metadata.get(f"{ai_r},{ai_c}", {}).get("id") or ""))
        if match:
            row_votes.setdefault(r, []).append(int(match.group(1)))
            col_votes.setdefault(c, []).append(match.group(2).upper())

    row_numbers = {r: most_common(v) for r, v in row_votes.items()}
    col_letters = {c: most_common(v) for c, v in col_votes.items()}

    # Rows without a vote follow their neighbour (rows are consecutive on
    # screen; a skipped number such as 13 is rare and only shifts the label).
    for r in range(1, len(cv_matrix)):
        if r not in row_numbers and row_numbers.get(r - 1) is not None:
            row_numbers[r] = row_numbers[r - 1] + 1
    for r in range(len(cv_matrix) - 2, -1, -1):
        if r not in row_numbers and row_numbers.get(r + 1) is not None:
            row_numbers[r] = row_numbers[r + 1] - 1

    # Seat colours whose meaning differs from the generic "grey = taken"
    # rule: if Gemini clearly disagrees on most seats of one colour, trust
    # Gemini for that colour (it reads the page legend).
    positions = opencv_result.get("seat_positions", {})
    by_color = {}
    for (r, c), (ai_r, ai_c) in pairs.items():
        color = positions.get(f"{r},{c}", {}).get("color")
        ai_value = ai_matrix[ai_r][ai_c]
        if color is not None and ai_value in (1, 2):
            by_color.setdefault(color, []).append((cv_matrix[r][c], ai_value))

    for color, votes in by_color.items():
        disagree = [ai for cv, ai in votes if ai != cv]
        if len(votes) >= 3 and len(disagree) >= 0.75 * len(votes):
            new_value = most_common(disagree)
            print(f"Fusion: seat colour {color} reclassified as {new_value} following Gemini.", flush=True)
            for key, seat in positions.items():
                if seat.get("color") == color:
                    r, c = map(int, key.split(","))
                    cv_matrix[r][c] = new_value

    fused_metadata = {}
    corrected = 0

    for r, row in enumerate(cv_matrix):
        for c, value in enumerate(row):
            if value == 0:
                continue

            ai_cell = pairs.get((r, c))
            ai_meta = ai_metadata.get(f"{ai_cell[0]},{ai_cell[1]}", {}) if ai_cell else {}
            ai_value = ai_matrix[ai_cell[0]][ai_cell[1]] if ai_cell else None

            if ai_value is not None and ai_value != value:
                corrected += 1

            if row_numbers.get(r) is not None and col_letters.get(c):
                seat_id = f"{row_numbers[r]}{col_letters[c]}"
            else:
                seat_id = ai_meta.get("id") or None

            # Keep a price only for an available seat Gemini agrees on.
            price = ai_meta.get("price") if value == 1 and ai_value == 1 else None

            fused_metadata[f"{r},{c}"] = {
                "id": seat_id,
                "price": price,
                "status": "available" if value == 1 else "occupied",
                **seat_box(positions.get(f"{r},{c}"))
            }

    print(
        f"Fusion completed: {len(pairs)} seats paired, {corrected} Gemini classifications corrected.",
        flush=True
    )

    return {
        "rows": opencv_result["rows"],
        "cols": opencv_result["cols"],
        "matrix": cv_matrix,
        "seatsMetadata": fused_metadata
    }


def seat_box(position):
    # Seat rectangle in the received screenshot, [x, y, width, height] in
    # pixels. The extension uses it to click the seat on the website when
    # the seat is not a DOM element (canvas, image or unlabelled seat map).
    if not position:
        return {}
    return {"box": [position["x"], position["y"], position["width"], position["height"]]}


def build_opencv_result(opencv_result):

    matrix = opencv_result["matrix"]
    positions = opencv_result.get("seat_positions", {})
    metadata = {}

    # Build metadata without inventing seat identifiers or prices.
    for r, row in enumerate(matrix):
        for c, value in enumerate(row):

            if value == 0:
                continue

            metadata[f"{r},{c}"] = {
                "id": "",
                "price": None,
                "status": "available" if value == 1 else "occupied",
                **seat_box(positions.get(f"{r},{c}"))
            }

    return {
        "rows": opencv_result["rows"],
        "cols": opencv_result["cols"],
        "matrix": matrix,
        "seatsMetadata": metadata
    }


def normalize_seatmap(result):
    # Makes any result safe for the extension and the Dot Pad: a
    # rectangular matrix of 0 / 1 / 2, matching rows and cols, and one
    # metadata entry per seat whose status matches the matrix.
    raw = result.get("matrix") or []
    matrix = []

    for row in raw:
        if not isinstance(row, list):
            continue
        matrix.append([value if value in (0, 1, 2) else 0 for value in row])

    # Drop empty rows at the top and bottom (metadata keys shift with them).
    top = 0
    while matrix and not any(matrix[0]):
        matrix.pop(0)
        top += 1
    while matrix and not any(matrix[-1]):
        matrix.pop()

    if not matrix:
        raise ValueError("Empty seat map.")

    cols = max(len(row) for row in matrix)
    matrix = [row + [0] * (cols - len(row)) for row in matrix]

    old_metadata = result.get("seatsMetadata") or {}
    metadata = {}

    for r, row in enumerate(matrix):
        for c, value in enumerate(row):
            if value == 0:
                continue
            old_entry = old_metadata.get(f"{r + top},{c}")
            entry = dict(old_entry) if isinstance(old_entry, dict) else {}
            entry.setdefault("id", None)
            entry.setdefault("price", None)
            entry["status"] = "available" if value == 1 else "occupied"
            if value == 2:
                entry["price"] = None
            metadata[f"{r},{c}"] = entry

    return {
        "rows": len(matrix),
        "cols": cols,
        "matrix": matrix,
        "seatsMetadata": metadata
    }
