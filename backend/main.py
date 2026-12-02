# ============================================================
# Serveur FastAPI : point d'entrée appelé par l'extension
# Responsable : Personne 2
# ============================================================

import base64
import cv2
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from schemas import SeatmapPayload, SeatmapResponse
from vision import analyze_seatmap_with_vision
from seat_detection import detect_seatmap, get_opencv_config
from seatmap_fusion import fuse_seatmaps, build_opencv_result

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
            layout = payload.dynamic_layout
            return {
                "status": "success",
                "source": "dom",
                "rows": layout.get("rows", 0),
                "cols": layout.get("cols", 0),
                "matrix": layout.get("matrix", []),
                "seats_metadata": layout.get("seatsMetadata", {})
            }

        if payload.image_base64:
            base64_data = payload.image_base64
            if "," in base64_data:
                base64_data = base64_data.split(",")[1]

            image_bytes = base64.b64decode(base64_data)
            domain = payload.domain or ""

            opencv_result = None

            # Run OpenCV when a website-specific configuration is available.
            try:
                if get_opencv_config(domain) is not None:
                    image = cv2.imdecode(
                        np.frombuffer(image_bytes, dtype=np.uint8),
                        cv2.IMREAD_COLOR
                    )

                    opencv_result = detect_seatmap(image, domain)

                    print("OpenCV seat detection completed!", flush=True)
                    print("OpenCV matrix:", flush=True)

                    for row in opencv_result["matrix"]:
                        print(row, flush=True)
                else:
                    print(f"No OpenCV configuration for domain: {domain}", flush=True)

            except Exception as e:
                print(f"OpenCV detection failed: {e}", flush=True)

            # Run Gemini vision analysis.
            try:
                ai_result = analyze_seatmap_with_vision(
                    image_bytes, domain=domain
                )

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
                        print(f"Seat map fusion failed: {e}", flush=True)
                        print("Falling back to Gemini results.", flush=True)

            return {
                "status": "success",
                "source": source,
                "rows": final_result.get("rows", 0),
                "cols": final_result.get("cols", 0),
                "matrix": final_result.get("matrix", []),
                "seats_metadata": final_result.get("seatsMetadata", {})
            }

        raise HTTPException(status_code=400, detail="Aucune donnée DOM ni image valide transmise.")

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erreur du moteur IA/Vision : {str(e)}")

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
