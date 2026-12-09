# Backend / Computer Vision — Development Log

Working branch: `feature/seatmap-improvements` (created from `main` at `169256c`, which includes PR #5).
Nothing in this log has been committed or pushed yet.

---

## 2026-12-09 — Phase 1: baseline and diagnostics

### Environment check

| Item | Status |
|---|---|
| Branch | `feature/seatmap-improvements`, created from an up-to-date `main` (PR #5 merged) |
| Working tree | Clean, apart from Samuel's local test files (untracked) |
| `backend/.env` | Present and ignored by Git. **It was received as `backend/env` (no leading dot)**: `vision.py` could not load it under that name, and Git did not ignore it. It was renamed to `.env` (contents not read). |
| Python | 3.14.7, virtual environment in `backend/.venv` |
| Dependencies | `requirements.txt` installs fine (OpenCV 5.1.0, NumPy 2.5.5) |
| Gemini model in `vision.py` | `gemini-3.5-flash-lite` (`test_gemini.py` uses `gemini-3.8-flash`, a different model) |
| Test screenshots | `test_seatmap_2_avec_distinction_affichees.png` (1920×952) and `test_seatmap.png` (545×678) are present. `test_seatmap_2.png` was not provided (known to be corrupted). |
| Gemini calls | None in this session (OpenCV only). |

Note: the reference screenshot shows a passenger name in the booking panel. Do not publish it as is.

### Baseline (before any change)

Reference screenshot: the expected 8×7 matrix is reproduced exactly (48 seats, 21 available, 27 unavailable).

`test_seatmap.png`: `ValueError: Inconsistent seat matrix dimensions.` Row by row, the result matches the logs Samuel obtained:

```
row 21: [2, 2, 2, 0, 2, 2, 2]                    <- seats A–C hidden by the tooltip
row 27: [2, 2, 2, 0, 2, 0, 2, 0, 2, 0, 2]        <- light blue 27E and 27K missing, read as aisles
row 28: [2, 2, 2]                                <- light blue 28D–H missing, so J–L dropped as "isolated"
```

### Diagnostic tool

New script `backend/diagnostics/diagnose_seatmap.py`. It replaces `test_colors.py`, which uses `cv2.imshow` and cannot work with `opencv-python-headless`. It saves the following to `backend/diagnostics/output/` (ignored by Git):

- `<image>_mask_available.png`, `<image>_mask_occupied.png`: HSV masks
- `<image>_contours.png`: every contour, green/red if kept, orange with the reason if rejected
- `<image>_seats.png`: seats used in the final matrix (only when the matrix is valid)

It also prints each rejected contour (position, size, reason) and the resulting matrix.

```powershell
cd backend
.\.venv\Scripts\python.exe diagnostics\diagnose_seatmap.py test_seatmap.png
.\.venv\Scripts\python.exe diagnostics\diagnose_seatmap.py test_seatmap_2_avec_distinction_affichees.png
```

---

## 2026-12-09 — Fix 1: light blue seats split by their stripe

**Objective:** detect the visible light blue ("standard") seats on `test_seatmap.png`.

**Initial problem:** the 5 light blue seats (27E, 27K, 28D, 28E, 28H) were missing from the matrix.

**Root cause (confirmed with the masks and contours):**
- The seat colour itself is **not** the problem. The light blue body is HSV (99, 52, 249), inside the `available` range `[80–140, 40–255, 40–255]`.
- Each light blue seat has a dark horizontal stripe, HSV (113, 36, 120). Its saturation (36) is below the lower bound (40), so the stripe is missing from the mask and **cuts each seat into two contours**:
  - upper part 40×39 px: aspect ratio 1.03 > 1.0, rejected
  - lower part 40×16 px: height < 30, rejected
- On medium blue seats, the stripe stays inside the range, so they were not affected.
- Consequence: the missing seats left gaps that the row reconstruction read as aisles (row 27). In row 28, it also split the row so that seats J–L were dropped by the "largest group" filter.

**Change** (`backend/seat_detection.py`):
- New function `build_status_masks(hsv, config)`: the existing mask-building code, moved out of `detect_seatmap` so the diagnostic script uses exactly the same masks.
- After thresholding, each mask goes through a **vertical morphological closing** (`STRIPE_CLOSING_KERNEL`, 1×5 px), which fills gaps of a few pixels between the two parts of a seat.
- The "inconsistent dimensions" error now lists every row, so the backend log shows which rows differ. Only `main.py` catches this error, and it just prints it.

**Why this approach:**
- Lowering the saturation bound to about 35 would also work on this screenshot. But it widens the colour range for every image and gets close to grey/white UI elements, which goes against the "avoid widening thresholds" guideline.
- The closing works on the shape instead of the colour. The kernel is only 1 px wide, so seats side by side can never merge. It is 5 px tall, far less than the vertical gap between two rows (about 30 px on `test_seatmap.png`, more on the reference screenshot).
- Alternatives not kept: relaxing the size/ratio filters (more false positives from text and buttons), or `RETR_TREE` / hierarchy-based merging (more complex for the same result).

**Results**

| Screenshot | Metric | Before | After |
|---|---|---|---|
| Reference (1920×952) | Matrix | expected 8×7 | expected 8×7, **identical** |
| Reference | Seats detected / correctly classified | 48/48, 48/48 | 48/48, 48/48 |
| `test_seatmap.png` | Contours kept (available mask) | 28 | 33 |
| `test_seatmap.png` | Fully visible seats detected, rows 22–28 (ground truth: 7 rows × 9 = 63, checked visually) | 55/63 | **63/63** |
| `test_seatmap.png` | Classification of detected seats, rows 22–28 | all correct | 63/63 correct |
| `test_seatmap.png` | False positives (contours kept that are not seats) | 0 | 0 |
| `test_seatmap.png` | Final matrix | `ValueError` | still `ValueError` (see below) |

Rows 22–28 after the fix (all match the screenshot):

```
22: [2, 2, 2, 0, 2, 1, 2, 0, 2, 1, 2]
23: [2, 2, 2, 0, 2, 2, 1, 0, 1, 1, 1]
24: [1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1]
25: [2, 2, 2, 0, 1, 1, 1, 0, 1, 1, 1]
26: [2, 2, 1, 0, 1, 1, 1, 0, 1, 1, 1]
27: [2, 2, 2, 0, 2, 1, 2, 0, 2, 1, 2]
28: [2, 2, 2, 0, 1, 1, 1, 0, 2, 2, 2]
```

**Regression test:** the reference matrix is unchanged and all 48 seats are still detected and correctly classified.

### Remaining limitations

1. **Row 21 / tooltip (section 10.3 of the brief).** The "22B Seats Occupied" tooltip hides the top of seats 21A–C. Only a 41×20 px strip remains visible, which the size filter rejects (correctly: the seat status cannot be checked). Row 21 therefore has 7 columns instead of 11, and the whole OpenCV result is rejected. In production, the backend then falls back to Gemini. This is now the only cause of the error on this screenshot.
2. **Rows are rebuilt independently (section 10.5).** One missing seat at the edge of a row is enough to make the whole matrix invalid. A global column/aisle grid would allow the other rows to be kept and the missing positions to be marked explicitly. That would need a way to represent "unknown" seats, which affects the contract with the extension and the Dot Pad, so the team must agree on it first.
3. **Fixed pixel thresholds (section 10.4)** are unchanged (`w < 20`, `h < 30`, ratio 0.5–1.0). The 1×5 closing kernel is also fixed. Both screenshots pass, but a strongly zoomed-out capture could still fail.
4. Only two screenshots, both from Air France, have been tested.

### Recommended next steps

1. Decide with the team how to handle partially hidden seats: hide the tooltip before the capture (that touches extension files owned by others), or build a global column grid with an explicit "unknown" state.
2. Scale the size thresholds and the closing kernel to the median seat size.
3. Collect more Air France screenshots (different zoom levels and cabins) before tuning anything else.

*(Points 1 and 2 are addressed by the generic detection below: global grid, and no fixed pixel sizes.)*

---

## 2026-12-09 — Generic detection for any airline website

**Objective (from the team):** seat detection that works whatever the airline website, so that the seat map finally reaches the Dot Pad.

### Problems found along the whole chain (capture → backend → Dot Pad)

1. **OpenCV only ran for configured domains.** Every other airline went through Gemini only (about 80 % correct statuses).
2. **The Air France configuration did not match the real site used in tests.** `www.airfrance.co.kr` did not match the `airfrance.fr` key, so the real Air France test had no OpenCV and no legend.
3. **Rows were rebuilt independently.** One hidden seat was enough to reject the whole OpenCV result.
4. **Nothing guaranteed a rectangular matrix.** A Gemini answer with rows of different lengths makes the Dot Pad code throw (`tactile-map.js`: "Inconsistent row length.").
5. **Extension DOM extraction (`extract.js`, owned by another member).** The seat regex matched "7 December" as seat 7D and "32kg" as seat 32K. `layout.js` then fills every row number between the min and the max with "occupied" seats. That gives fake rows up to 32, which is very likely the "extra rows on the Dot Pad" bug from the last report. Because the DOM "succeeded", the screenshot analysis never ran.

### New OpenCV detection (`seat_detection.py`, rewritten)

No colour configuration is needed any more:

1. **Background.** Colours are quantized (32 levels per channel). Large connected regions of one colour (page, cabin floor, panels) are background. Pixels close to a background colour (≤ 20 per channel) and connected to a region of that same colour are added to it, which removes soft shadows of tooltips and cards.
2. **Candidates.** The connected components of the foreground (not outer contours: a seat inside a closed thin line must still be found), plus the components of each frequent colour inside the foreground. The latter separates seats drawn edge to edge, and gets a 1×5 vertical closing for striped seats. Only filled (≥ 60 % of the box) and roughly rectangular shapes are kept.
3. **Seat size.** The most repeated shape size, weighted by size so that letters do not win. Shapes from 0.7× to 1.5× that size are kept, and duplicates found by several masks are removed. There are no fixed pixel thresholds any more (only a minimum of 8 px).
4. **Main block.** Shapes far from the seat map (a gap > 4 × the seat pitch, such as legend icons or buttons) are dropped.
5. **Global grid.** Column and row positions are clustered over the whole map. An aisle is a gap > 1.5 × the column pitch. A grid position without a visible seat stays **0**: never invented, never "available".
6. **Status.** The body colour of each seat (most frequent colour inside it) is tested first against the website HSV ranges when a configuration exists. Otherwise the generic rule applies: **grey = unavailable** (chroma < 28 and not white), anything else = available. Chroma is used instead of HSV saturation because the airfrance.co.kr grey is slightly bluish (saturation 35).
7. **Self-check.** The result is rejected (and Gemini is used instead) if it has fewer than 6 seats or if less than 60 % of the grid positions are filled.

### Fusion with Gemini (`seatmap_fusion.py`, rewritten)

- OpenCV gives the structure and the statuses. Gemini gives identifiers and prices.
- The grids no longer need to match exactly. Seats are paired row by row, with the best vertical offset (Gemini often adds or drops a partly visible row), and only in rows where both found the same number of seats.
- **Identifiers are rebuilt** from the majority row number of each row and the majority letter of each column. Every seat gets a consistent id, including seats in rows that could not be paired. Rows with no vote follow their neighbour (+1 / -1).
- **Websites with another colour convention.** If Gemini disagrees on at least 75 % of the paired seats of one colour (at least 3 seats), that whole colour follows Gemini. Gemini reads the legend; OpenCV keeps per-seat consistency. Isolated Gemini mistakes (the original problem) are still corrected.
- A price is kept only for a seat that is available and on which Gemini agrees.
- `normalize_seatmap()` is applied to **every** response: rectangular matrix of 0/1/2, empty top/bottom rows removed (metadata keys shifted with them), one metadata entry per seat with a status that matches the matrix.

### Other changes

- `main.py`: OpenCV runs for every domain. If fusion is impossible, the **OpenCV structure is kept** (`opencv_only`, no ids) instead of the Gemini matrix: the OpenCV grid has passed its self-check, and a wrong structure is worse on the Dot Pad than a missing seat name. The fallbacks "Gemini fails → OpenCV" and "OpenCV fails → Gemini" are unchanged.
- `seat_legends.json`: optional `"domains"` list (Air France national domains added). `vision.py` uses the same lookup for the legend sent to Gemini.
- `extension/content/extract.js` (**another member's file, one line**): the seat regex now requires word boundaries. "7 December" and "32kg" no longer match; "Seat 22B", "22B Seats Occupied", "Siège 3C", "row 4 F", "seat-14K" and "좌석 31A" still match (checked with Node).
- `diagnostics/diagnose_seatmap.py` updated for the new pipeline (background mask, candidates, kept seats).
- New automated tests: `tests/test_seatmap_pipeline.py` (17 tests, Gemini mocked).

### Results (OpenCV alone, no website configuration given)

| Screenshot | Ground truth (checked visually) | Before (PR #5 code) | After |
|---|---|---|---|
| Air France reference 1920×952 | 48 seats, 8×7 | 48/48 (with the Air France config only) | **48/48, identical matrix, without any config** |
| `test_seatmap.png` 545×678 (3-3-3, tooltip) | 63 fully visible seats in rows 22–28, plus 6 in row 21 | rejected (`ValueError`), 0 seats used | **67 seats, 8×11 matrix, all correct**; 22B and 22C missing (stuck to the tooltip shadow), 21A–C hidden → 0 |
| airfrance.co.kr screenshot 1916×967 (seats edge to edge) | 35 visible seats, 6×7 | no OpenCV (domain not configured) | **34/35 seats, all correctly classified**; 1D missing (highlighted border) |
| 5 synthetic styles (white/green, small 16×18 px, edge to edge with border, grey with cross, dark theme), 3-3 and 2-4-2 | exact matrices | — | **all exact** |

No false positive (a seat that does not exist) was found in any of these matrices.

Automated tests: `.venv\Scripts\python.exe -m unittest discover -s tests -v` → **17 tests OK** (Gemini mocked, no API call).

### Limitations and untested points

- **Not tested in Chrome or on the real Dot Pad** in this session, and no real Gemini call was made. The next step is an end-to-end test on the airline site.
- Only one airline's real screenshots (Air France, 3 captures). The synthetic tests imitate other styles but are not real websites.
- Seats drawn only as an outline (same fill colour as the floor) are not detected: Gemini fallback.
- "Grey = unavailable" is a convention. For other conventions, the correction depends on Gemini answering.
- When a seat is hidden, the grid shows an empty place (0), not "unknown". The extension has no "unknown" value.
- Row numbers inferred by "+1" are wrong if the airline skips a number (e.g. no row 13) in a row that Gemini could not pair.
- The DOM extraction (`extract.js` / `layout.js`) still fills missing seats with "occupied" between the first and the last row found. The regex fix removes the known false matches, but the rule itself belongs to its owner.

---

## 2026-12-09 — First real tests (Air France, Transavia) and full-map capture

### End-to-end test results (Chrome + Dot Pad simulator on iPad)

- **Air France (airfrance.co.kr):** the extension found the seats in the DOM, so the backend just returned the DOM layout (no OpenCV / Gemini). Rows and statuses matched the website on the Dot Pad after the regex fix in `extract.js`.
- **Transavia (transavia.com):** no DOM seats, so the screenshot path was used. OpenCV rejected the image ("grid too sparse"), and the Gemini fallback produced a seat map whose seats and statuses were correct according to the tester. **Problem:** only the rows visible on screen were analysed (rows 13–23); scrolling on the Dot Pad could not reach rows 1–12.

### Fix 1 — capture of the whole seat map (`extension/content/capture.js`, new)

`chrome.tabs.captureVisibleTab` only captures the visible part of the tab. The extension now:
1. finds the element that scrolls the seat map (the page itself or an inner scroll container);
2. measures the fixed bars (header, booking summary) so they are cut out of each capture;
3. scrolls the map step by step (at most 8 steps, 600 ms apart: Chrome allows about 2 captures per second), capturing each step;
4. stitches the pieces at their exact scroll offsets in a canvas and sends **one** tall PNG to the backend (no change to the backend contract);
5. restores the original scroll position.

`main.js` now calls `captureFullSeatmap()` instead of a single screenshot; `capture.js` is added to `manifest.json` (common files: to be reviewed by the team). Test shortcut: **Alt+Shift+S** forces the screenshot path even when the DOM finds seats (comparison DOM vs image on the same page).

Not yet tested in Chrome at the time of writing.

### Fix 2 — illustrated backgrounds (`seat_detection.py`)

Transavia draws the plane on an illustrated map with gradients: no flat colour, so the background detection kept everything as foreground. New function `smooth_regions()`: large connected areas with no sharp edge (colour step ≤ 12 between neighbouring pixels) are also background.

Side effect, positive: on the previous screenshots, the seats close to the tooltip shadow are now separated too.

| Screenshot | Before | After |
|---|---|---|
| Air France reference | 48/48 | 48/48 (identical) |
| `test_seatmap.png` | 67/69 visible seats | **69/69** (only 21A–C, hidden by the tooltip, stay 0) |
| airfrance.co.kr | 34/35 | **36/36**, all statuses correct |
| Transavia (2 compressed WebP screenshots) | rejected | still rejected → Gemini fallback |

**Transavia limitation:** the seats are 3D renderings with shading, price labels and ✕ icons, packed on a blue floor. They cannot be separated reliably by the generic rules, so Gemini is used. This was deliberately not tuned further on two compressed screenshots, to avoid overfitting. A lossless capture taken by the extension would be needed to go further.

### Other

- `vision.py`: the full Gemini prompt (about 170 lines) was printed on every request and buried the useful log lines. It is replaced by a one-line summary.
- `tests/test_seatmap_pipeline.py`: the second screenshot is now checked in full (17 tests OK).
- `diagnostics/run_all.ps1`: runs the diagnostic on several screenshots at once.

### Second Transavia test (full capture) and arbitration change

- The full capture reached the backend. First attempt: Gemini returned **503 UNAVAILABLE** (model overloaded), so the backend fell back to OpenCV, whose grid was **wrong**: 16 rows of 2–3 seats instead of 6 per row.
- Second attempt: Gemini answered, the grids could not be aligned, and the backend kept OpenCV (wrong again).

Changes:
- `main.py`: when fusion is impossible, the **Gemini result is kept again** (the original behaviour from PR #5). The earlier choice "keep the OpenCV structure" turned out wrong on Transavia. OpenCV alone is only used when Gemini fails.
- `seat_detection.py`: stricter self-check. At least 80 % of grid positions must be filled (was 60 %), and at least 60 % of rows must have the usual number of seats. An irregular grid is rejected instead of being shown on the Dot Pad.
- `vision.py`: up to 2 retries (3 s then 6 s) when Gemini is busy (503 / 429). Other errors are not retried, to save the quota.
- `main.py`: the last screenshot received is saved to `diagnostics/output/last_request.png` (ignored by Git) so that it can be analysed with `diagnose_seatmap.py`. The tests redirect this file to a temporary folder.

Results: 17 tests OK, and the three Air France screenshots are unchanged (48/48, 69/69, 36/36).

**Not yet verified:** a new Transavia run with these changes, and why OpenCV builds a wrong grid on the stitched Transavia capture (`last_request.png` is needed for that).

### Robustness fixes (extension + backend)

- **Fake rows from the DOM** (`layout.js`): the grid used every row number between the first and the last one found, so a skipped row 13, or a stray text match, became a full row of "occupied" seats on the Dot Pad. Only rows where a seat was found are kept now.
- **Too few DOM seats** (`main.js`): fewer than 6 seats, or a single row/column, is not treated as a seat map. The screenshot analysis is used instead.
- **Seat positions sent to the extension**: each OpenCV seat now has `box: [x, y, w, h]` (pixels in the received screenshot) in `seats_metadata`. `capture.js` keeps the capture geometry, and `makeSeatTarget()` turns each box back into a position on the page. The cursor overlay, the automatic scrolling and the click on the website therefore also work for image or canvas seat maps. Before, the click fell back to the **centre of the canvas**, which selected a random seat. That fallback was removed.
- **Honest voice feedback**: when no click could be sent to the website, the voice says that the seat is selected on the Dot Pad only. When the seat id is unknown (OpenCV only), the voice gives "row X, place Y" instead of "Seat , unavailable".
- **Separate error messages**: "server not running" vs "seat map could not be read" (FR / EN / KO).
- **The DOM path is normalized too** in `main.py`, like the image path.
- **Timings in the backend log**: OpenCV time, Gemini time and total time for each request.

Tests: 19 backend tests OK (2 new ones: seat boxes cover the drawn seats; DOM normalization). The layout and voice-label logic was checked in Node with browser stubs.

**Not yet verified in Chrome:** the click from a screenshot position (`makeSeatTarget`), especially on pages with a scroll container.

### Transavia full test: status errors from Gemini

- The full capture works: 1920x3689 px, rows 1 to 31. OpenCV rejected its own grid (good), and Gemini returned 31x7 in about 50 s.
- On the Dot Pad, rows 1-6 were correct, but rows 7-10 had 5 wrong statuses. All of them were **white "€0" seats next to grey "×" seats**: Gemini confuses light grey and white in the downscaled image.
- Changes: a prompt rule (`prompts.py`, rule 12 bis) says the symbol drawn on a seat (×, padlock, price) wins over its colour. `vision.py` now sends the image with `media_resolution` HIGH and a 60 s timeout. One check on the saved capture (186 seats): **6 wrong statuses** remain (rows 7, 8, 9, 19), so Gemini alone is still not reliable for light seats. The call took 77 s, including 2 retries for "model busy".
- OpenCV on Transavia: the blue cabin floor has a dotted grid, so it is not seen as background. When I bridged those lines, the seats of a half-row stayed glued to each other and to the fuselage wall. Splitting those blocks gave a wrong 2x3 grid, and the bridging broke an Air France screenshot. **Both attempts were reverted.**
- Next idea: read the Transavia seats from the DOM (exact statuses and click targets), if the seats are page elements.

### Transavia read from the DOM (no screenshot, no Gemini)

- On Transavia, seats are `<label for="seatid-7E">` elements linked to hidden radio inputs (`id="seatid-7E"`). `extract.js` ignored labels, so the extension fell back to the screenshot path.
- `extract.js` now reads labels. The seat id comes from the label's `for` attribute. A disabled input means an unavailable seat. A label whose `for` points to no input is also unavailable: Transavia creates no input for seats that can never be booked (rows 30-31). The label is the element clicked.
- Tested in Chrome with the Dot Pad simulator: statuses and the click on the website are correct, and the analysis is instant instead of about 50 s. The last fix (rows 30-31) is **not tested yet**.
