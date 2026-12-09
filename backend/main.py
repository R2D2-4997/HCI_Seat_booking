# ============================================================
# Serveur FastAPI : point d'entrée appelé par l'extension
# Responsable : Personne 2
# ============================================================

import base64
import time
from pathlib import Path
import cv2
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from schemas import SeatmapPayload, SeatmapResponse
from vision import analyze_seatmap_with_vision
from seat_detection import detect_seatmap
from seatmap_fusion import fuse_seatmaps, build_opencv_result, normalize_seatmap

LAST_REQUEST_IMAGE = Path(__file__).with_name("diagnostics") / "output" / "last_request.png"

app = FastAPI(title="TactileSeat Backend AI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def read_root():
    return {"status": "ok", "message": "TactileSeat AI Engine Running"}

@app.post("/process-seatmap", response_model=SeatmapResponse)
async def process_seatmap(payload: SeatmapPayload):
    try:
        if payload.dynamic_layout and payload.dynamic_layout.get("rows", 0) > 0:
            # Same safety as the image path: the Dot Pad needs a rectangular matrix.
            layout = normalize_seatmap(payload.dynamic_layout)
            return {
                "status": "success",
                "source": "dom",
                "rows": layout["rows"],
                "cols": layout["cols"],
                "matrix": layout["matrix"],
                "seats_metadata": layout["seatsMetadata"]
            }

        if payload.image_base64:
            base64_data = payload.image_base64
            if "," in base64_data:
                base64_data = base64_data.split(",")[1]

            image_bytes = base64.b64decode(base64_data)
            domain = payload.domain or ""

            # Keep the last screenshot locally for diagnostics/diagnose_seatmap.py
            # (diagnostics/output is ignored by Git: screenshots may hold personal data).
            try:
                LAST_REQUEST_IMAGE.parent.mkdir(exist_ok=True)
                LAST_REQUEST_IMAGE.write_bytes(image_bytes)
            except OSError as e:
                print(f"Could not save the last screenshot: {e}", flush=True)

            opencv_result = None
            started = time.perf_counter()

            # Run OpenCV on every website: the detection is generic, a
            # website configuration only refines the seat classification.
            try:
                image = cv2.imdecode(
                    np.frombuffer(image_bytes, dtype=np.uint8),
                    cv2.IMREAD_COLOR
                )
                print(f"Screenshot received: {image.shape[1]}x{image.shape[0]} px, domain: {domain}", flush=True)

                opencv_result = detect_seatmap(image, domain)

                print(f"OpenCV seat detection completed in {time.perf_counter() - started:.2f} s", flush=True)
                print("OpenCV matrix:", flush=True)

                for row in opencv_result["matrix"]:
                    print(row, flush=True)

            except Exception as e:
                print(f"OpenCV detection failed: {e}", flush=True)

            # Run Gemini vision analysis.
            gemini_started = time.perf_counter()
            try:
                ai_result = analyze_seatmap_with_vision(
                    image_bytes, domain=domain
                )
                print(f"Gemini analysis completed in {time.perf_counter() - gemini_started:.2f} s", flush=True)

            except Exception as e:
                print(f"Gemini analysis failed: {e}", flush=True)

                if opencv_result is None:
                    raise

                print("Falling back to OpenCV results.", flush=True)

                final_result = build_opencv_result(opencv_result)
                source = "opencv_only"

            else:
                final_result = ai_result
                source = "vision_ai"

                # Combine OpenCV detection with Gemini metadata.
                if opencv_result is not None:
                    try:
                        final_result = fuse_seatmaps(opencv_result, ai_result)
                        source = "hybrid_vision"

                    except Exception as e:
                        # The two analyses disagree on the structure: Gemini
                        # sees the whole page and is kept (tested on
                        # Transavia, where OpenCV found a wrong grid).
                        print(f"Seat map fusion failed: {e}", flush=True)
                        print("Falling back to Gemini results.", flush=True)

            # Always send a rectangular matrix: the Dot Pad rejects rows of
            # different lengths.
            final_result = normalize_seatmap(final_result)
            print(
                f"Result: {source}, {final_result['rows']}x{final_result['cols']}, "
                f"total {time.perf_counter() - started:.2f} s",
                flush=True
            )

            return {
                "status": "success",
                "source": source,
                "rows": final_result["rows"],
                "cols": final_result["cols"],
                "matrix": final_result["matrix"],
                "seats_metadata": final_result["seatsMetadata"]
            }

        raise HTTPException(status_code=400, detail="Aucune donnée DOM ni image valide transmise.")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur du moteur IA/Vision : {str(e)}")

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
