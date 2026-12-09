import cv2
import numpy as np
import json
from collections import Counter
from pathlib import Path

# ============================================================
# Generic OpenCV seat map detection
#
# Works without any website-specific colour: seats are found as many
# shapes of the same size, laid out on a grid, on top of the page
# background. A website configuration (seat_legends.json) is optional
# and only refines the available / unavailable classification.
# ============================================================

# Colours are quantized to 32 levels per channel, so that a flat UI colour
# and its tiny variations fall in the same bin.
COLOR_STEP = 8

# Vertical closing used to rejoin seats cut by a thin horizontal stripe
# (only used by the website-specific colour masks).
STRIPE_CLOSING_KERNEL = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 5))

def find_site_config(domain: str):
    # Return the seat_legends.json entry of a website, or None.
    legends_path = Path(__file__).with_name("seat_legends.json")

    with legends_path.open("r", encoding="utf-8") as file:
        legends = json.load(file)

    domain = (domain or "").lower().strip().rstrip(".")

    for site_domain, site_data in legends.items():
        # A website can be reached through several national domains.
        for known in [site_domain, *site_data.get("domains", [])]:
            if domain == known or domain.endswith("." + known):
                return site_data

    return None


def get_opencv_config(domain: str):
    # Load website-specific OpenCV settings.
    site = find_site_config(domain)
    return site.get("opencv") if site else None


def build_status_masks(hsv, config):
    # Build one mask per seat status from the configured HSV ranges.
    masks = {}

    for status in ["available", "occupied"]:
        mask = np.zeros(hsv.shape[:2], dtype=np.uint8)

        for color_range in config[status]:
            lower = np.array(color_range["lower"])
            upper = np.array(color_range["upper"])

            color_mask = cv2.inRange(hsv, lower, upper)
            mask = cv2.bitwise_or(mask, color_mask)

        masks[status] = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, STRIPE_CLOSING_KERNEL)

    return masks


def quantize_colors(image):
    # One integer code per pixel for its quantized BGR colour.
    q = (image // COLOR_STEP).astype(np.int32)
    return (q[:, :, 0] << 10) | (q[:, :, 1] << 5) | q[:, :, 2]


def code_to_bgr(code):
    # Centre of a quantized colour bin, as a BGR pixel.
    half = COLOR_STEP // 2
    return np.array([
        ((code >> 10) & 31) * COLOR_STEP + half,
        ((code >> 5) & 31) * COLOR_STEP + half,
        (code & 31) * COLOR_STEP + half
    ], dtype=np.uint8)


def smooth_regions(image, edge_threshold=12):
    # Large connected areas where the colour changes only gradually.
    pixels = image.astype(np.int16)
    edges = np.zeros(image.shape[:2], dtype=bool)

    step_x = np.abs(pixels[:, 1:] - pixels[:, :-1]).max(axis=2) > edge_threshold
    step_y = np.abs(pixels[1:] - pixels[:-1]).max(axis=2) > edge_threshold
    edges[:, :-1] |= step_x
    edges[:, 1:] |= step_x
    edges[:-1] |= step_y
    edges[1:] |= step_y

    height, width = edges.shape
    total = height * width
    count, labels, stats, _ = cv2.connectedComponentsWithStats((~edges).astype(np.uint8), connectivity=4)

    large = [
        i for i in range(1, count)
        if stats[i, cv2.CC_STAT_AREA] > total * 0.02
        or stats[i, cv2.CC_STAT_WIDTH] > width * 0.5
        or stats[i, cv2.CC_STAT_HEIGHT] > height * 0.5
    ]

    return np.isin(labels, large) if large else np.zeros(edges.shape, dtype=bool)


def background_mask(codes, image=None):
    # The background is made of large regions of one flat colour (page,
    # cabin floor, panels). Seats are small regions, even when there are
    # many of them of the same colour.
    height, width = codes.shape
    total = height * width
    counts = np.bincount(codes.ravel())
    background = np.zeros(codes.shape, dtype=bool)
    regions = []

    for code in np.nonzero(counts > total * 0.01)[0]:
        mask = (codes == code).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)

        large = [
            i for i in range(1, count)
            if stats[i, cv2.CC_STAT_AREA] > total * 0.02
            or stats[i, cv2.CC_STAT_WIDTH] > width * 0.5
            or stats[i, cv2.CC_STAT_HEIGHT] > height * 0.5
        ]

        if large:
            region = np.isin(labels, large)
            background |= region
            regions.append((code_to_bgr(code).astype(np.int32), region))

    if image is None:
        return background

    # Illustrated pages (plane drawings, maps, gradients) have no flat
    # colour. Their large areas without any sharp edge are background too.
    background |= smooth_regions(image)

    # Soft shadows (tooltips, cards) are gradients with no flat colour.
    # Pixels close to a background colour and connected to a background
    # region of that same colour are added to it, so a shadow cannot glue
    # neighbouring seats together.
    pixels = image.astype(np.int32)
    extended = background.copy()

    for color, region in regions:
        near = ((np.abs(pixels - color).max(axis=2) <= 20) | region).astype(np.uint8)
        count, labels = cv2.connectedComponents(near, connectivity=4)
        touching = np.unique(labels[region])
        extended |= np.isin(labels, touching[touching > 0])

    return extended


def shapes_from_mask(mask):
    # Compact, filled shapes of a binary mask.
    # Connected components rather than outer contours: a seat enclosed by a
    # thin closed line (tooltip border, panel frame) must still be found.
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    shapes = []

    for i in range(1, count):
        x, y, w, h, area = stats[i]

        if w < 8 or h < 8:
            continue

        # Seats are filled, roughly rectangular shapes.
        if area < 0.6 * w * h:
            continue

        if not 0.4 <= w / h <= 2.5:
            continue

        shapes.append({"x": int(x), "y": int(y), "width": int(w), "height": int(h)})

    return shapes


def find_seat_candidates(image):
    # Every compact foreground shape is a possible seat.
    codes = quantize_colors(image)
    foreground = ~background_mask(codes, image)
    candidates = shapes_from_mask(foreground.astype(np.uint8))

    # Seats drawn edge to edge merge into one foreground shape. Regions of a
    # single colour separate them, as long as neighbours differ in colour or
    # are split by a border line.
    counts = np.bincount(codes[foreground])
    for code in np.nonzero(counts > codes.size * 0.001)[0]:
        mask = ((codes == code) & foreground).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, STRIPE_CLOSING_KERNEL)
        candidates += shapes_from_mask(mask)

    return candidates, codes


def remove_duplicates(seats, seat_w, seat_h):
    # The same seat can be found by several masks: keep the shape closest
    # to the usual seat size, and drop the others centred inside it.
    def distance(s):
        return abs(s["width"] - seat_w) / seat_w + abs(s["height"] - seat_h) / seat_h

    kept = []
    for seat in sorted(seats, key=distance):
        if not any(
            k["x"] <= seat["cx"] <= k["x"] + k["width"] and k["y"] <= seat["cy"] <= k["y"] + k["height"]
            for k in kept
        ):
            kept.append(seat)

    return kept


def dominant_seat_size(candidates):
    # Seats are the most repeated shape on the page. Larger shapes weigh
    # more, so that the many letters of a text-heavy page do not win.
    best_group, best_score = [], 0

    for candidate in candidates:
        w, h = candidate["width"], candidate["height"]
        group = [
            c for c in candidates
            if abs(c["width"] - w) <= 0.15 * w and abs(c["height"] - h) <= 0.15 * h
        ]
        score = len(group) * np.sqrt(w * h)

        if len(group) >= 4 and score > best_score:
            best_group, best_score = group, score

    if len(best_group) < 4:
        raise ValueError("No repeated seat shape found.")

    return (
        float(np.median([c["width"] for c in best_group])),
        float(np.median([c["height"] for c in best_group]))
    )


def cluster_positions(values, tolerance):
    # Groups sorted 1D positions: a new group starts after a gap > tolerance.
    order = sorted(range(len(values)), key=lambda i: values[i])
    groups = []

    for i in order:
        if groups and values[i] - values[groups[-1][-1]] <= tolerance:
            groups[-1].append(i)
        else:
            groups.append([i])

    return groups


def keep_main_block(seats, axis, size):
    # Drops shapes far away from the seat map (legend icons, buttons...).
    # Positions are grouped; groups separated by a gap much larger than the
    # usual seat pitch are separate blocks, and only the largest one is kept.
    centers = [s[axis] for s in seats]
    groups = cluster_positions(centers, size * 0.5)
    group_centers = [np.median([centers[i] for i in g]) for g in groups]

    steps = [b - a for a, b in zip(group_centers, group_centers[1:])]
    pitch = np.median([s for s in steps if s < 2 * size]) if any(s < 2 * size for s in steps) else size

    blocks = [[groups[0]]]
    for step, group in zip(steps, groups[1:]):
        if step > 4 * pitch:
            blocks.append([group])
        else:
            blocks[-1].append(group)

    main = max(blocks, key=lambda block: sum(len(g) for g in block))
    return [seats[i] for group in main for i in group]


def seat_body_color(codes, seat):
    # Most frequent colour inside the seat, away from its border.
    x, y, w, h = seat["x"], seat["y"], seat["width"], seat["height"]
    inner = codes[y + h // 5: y + h - h // 5, x + w // 5: x + w - w // 5]
    return int(Counter(inner.ravel().tolist()).most_common(1)[0][0])


def classify_color(code, config):
    # 1 = available, 2 = unavailable.
    hsv = cv2.cvtColor(code_to_bgr(code).reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0]

    # Website-specific ranges take priority when they exist.
    if config:
        for status, value in [("occupied", 2), ("available", 1)]:
            for color_range in config.get(status, []):
                if np.all(hsv >= color_range["lower"]) and np.all(hsv <= color_range["upper"]):
                    return value

    # Generic rule: grey seats are unavailable on most booking websites.
    # Chroma (max - min channel) separates a bluish grey (about 16) from a
    # very light blue (about 50) better than the HSV saturation does.
    bgr = code_to_bgr(code).astype(int)
    chroma = int(bgr.max() - bgr.min())
    if chroma < 28 and int(hsv[2]) < 225:
        return 2

    return 1


def detect_seatmap(image, domain: str = ""):

    # Validate the input image.
    if image is None or image.size == 0:
        raise ValueError("Invalid input image.")

    candidates, codes = find_seat_candidates(image)

    if not candidates:
        raise ValueError("No seat candidates detected.")

    return build_seat_grid(candidates, codes, domain)


def build_seat_grid(candidates, codes, domain):

    # Keep the shapes that have the size of a seat.
    seat_w, seat_h = dominant_seat_size(candidates)
    seats = [
        dict(c, cx=c["x"] + c["width"] / 2, cy=c["y"] + c["height"] / 2)
        for c in candidates
        if 0.7 * seat_w <= c["width"] <= 1.5 * seat_w
        and 0.7 * seat_h <= c["height"] <= 1.5 * seat_h
    ]
    seats = remove_duplicates(seats, seat_w, seat_h)

    # Remove shapes that are far from the main seat block.
    seats = keep_main_block(seats, "cx", seat_w)
    seats = keep_main_block(seats, "cy", seat_h)

    # Global grid: the same columns are shared by every row, so a missing
    # seat can no longer be mistaken for an aisle.
    column_groups = cluster_positions([s["cx"] for s in seats], seat_w * 0.5)
    row_groups = cluster_positions([s["cy"] for s in seats], seat_h * 0.5)

    # A column or row holding a single shape is most likely noise.
    if len(row_groups) >= 3:
        column_groups = [g for g in column_groups if len(g) >= 2]
    if len(column_groups) >= 3:
        row_groups = [g for g in row_groups if len(g) >= 2]

    if len(row_groups) < 1 or len(column_groups) < 2:
        raise ValueError("No valid seat grid detected.")

    column_of = {i: c for c, group in enumerate(column_groups) for i in group}
    row_of = {i: r for r, group in enumerate(row_groups) for i in group}

    # Insert an aisle between two columns that are far apart.
    column_centers = [np.median([seats[i]["cx"] for i in g]) for g in column_groups]
    steps = [b - a for a, b in zip(column_centers, column_centers[1:])]
    pitch = min(steps) if steps else seat_w

    matrix_column = []
    position = 0
    for c in range(len(column_groups)):
        if c > 0 and steps[c - 1] > 1.5 * pitch:
            position += 1
        matrix_column.append(position)
        position += 1

    rows, cols = len(row_groups), position
    matrix = [[0] * cols for _ in range(rows)]
    seat_positions = {}
    config = get_opencv_config(domain)

    for i, seat in enumerate(seats):
        if i not in row_of or i not in column_of:
            continue

        r, c = row_of[i], matrix_column[column_of[i]]
        color = seat_body_color(codes, seat)
        status = classify_color(color, config)

        matrix[r][c] = status
        seat_positions[f"{r},{c}"] = {
            "x": seat["x"],
            "y": seat["y"],
            "width": seat["width"],
            "height": seat["height"],
            "status": status,
            "color": color
        }

    # Reject results that do not look like a seat map.
    seat_count = len(seat_positions)
    grid_size = rows * len(column_groups)

    if seat_count < 6:
        raise ValueError(f"Too few seats detected ({seat_count}).")

    if seat_count < 0.8 * grid_size:
        raise ValueError(f"Seat grid too sparse ({seat_count}/{grid_size} positions filled).")

    # In a cabin, most rows have the same number of seats. A grid where they
    # vary a lot is a sign that other page elements were taken for seats.
    per_row = [sum(1 for value in row if value) for row in matrix]
    usual = Counter(per_row).most_common(1)[0][0]
    if sum(1 for n in per_row if n == usual) < 0.6 * rows:
        raise ValueError(f"Irregular seat grid (seats per row: {per_row}).")

    missing = grid_size - seat_count
    if missing:
        # Positions with no visible seat (hidden by a tooltip, cut at the
        # border or really empty) stay 0: never guess their status.
        print(f"OpenCV: {missing} grid positions without a visible seat.", flush=True)

    return {
        "rows": rows,
        "cols": cols,
        "matrix": matrix,
        "seat_positions": seat_positions
    }
