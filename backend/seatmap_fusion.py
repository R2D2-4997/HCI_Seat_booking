def fuse_seatmaps(opencv_result, ai_result):

    # Retrieve both matrices.
    cv_matrix = opencv_result["matrix"]
    ai_matrix = ai_result["matrix"]

    # Check matrix dimensions.
    if len(cv_matrix) != len(ai_matrix):
        raise ValueError("Row count mismatch.")

    for cv_row, ai_row in zip(cv_matrix, ai_matrix):
        if len(cv_row) != len(ai_row):
            raise ValueError("Column count mismatch.")

        # Check seat and aisle positions.
        for cv_value, ai_value in zip(cv_row, ai_row):
            if (cv_value == 0) != (ai_value == 0):
                raise ValueError("Seat layout mismatch.")

    # Retrieve Gemini metadata.
    ai_metadata = ai_result.get("seatsMetadata", {})

    fused_metadata = {}
    corrected_seats = 0

    # Use OpenCV as the source of seat availability.
    for r, row in enumerate(cv_matrix):
        for c, value in enumerate(row):

            if value == 0:
                continue

            key = f"{r},{c}"
            metadata = ai_metadata.get(key, {}).copy()

            # Count corrected seat classifications.
            if value != ai_matrix[r][c]:
                corrected_seats += 1

            # Synchronize metadata with the OpenCV matrix.
            metadata["status"] = (
                "available" if value == 1 else "occupied"
            )

            # Do not invent missing metadata.
            metadata.setdefault("id", None)
            metadata.setdefault("price", None)

            # Discard prices for unavailable or reclassified seats.
            if value == 2 or value != ai_matrix[r][c]:
                metadata["price"] = None

            fused_metadata[key] = metadata

    print(
        f"Fusion completed: {corrected_seats} seat classifications corrected.",
        flush=True
    )

    # Return the fused seat map.
    return {
        "rows": opencv_result["rows"],
        "cols": opencv_result["cols"],
        "matrix": cv_matrix,
        "seatsMetadata": fused_metadata
    }

def build_opencv_result(opencv_result):

    matrix = opencv_result["matrix"]
    metadata = {}

    # Build metadata without inventing seat identifiers or prices.
    for r, row in enumerate(matrix):
        for c, value in enumerate(row):

            if value == 0:
                continue

            metadata[f"{r},{c}"] = {
                "id": "",
                "price": None,
                "status": "available" if value == 1 else "occupied"
            }

    return {
        "rows": opencv_result["rows"],
        "cols": opencv_result["cols"],
        "matrix": matrix,
        "seatsMetadata": metadata
    }