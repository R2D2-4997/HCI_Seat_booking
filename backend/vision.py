# ============================================================
# Analyse d'une capture d'écran du plan de sièges avec Gemini
# Responsable : Personne 2
# ============================================================

import io
import json
import os
import re
import time
from typing import Any, Dict

from PIL import Image
from dotenv import load_dotenv
from pathlib import Path
from google import genai as new_genai
from prompts import SEATMAP_PROMPT
from seat_detection import find_site_config
# Load the Gemini API key from backend/.env.
load_dotenv(Path(__file__).with_name(".env"))

try:
    import google.generativeai as genai
    # Clé API lue dans la variable d'environnement GEMINI_API_KEY
    genai.configure(api_key=os.environ.get("GEMINI_API_KEY", "VOTRE_CLE_API_GEMINI"))
    HAS_GEMINI = True
except ImportError:
    HAS_GEMINI = False

def get_site_context(domain: str) -> str:
    # Find the known legend of this website (any of its national domains).
    site_data = find_site_config(domain)

    if site_data:
        print(f"Legend found for {site_data['name']}", flush=True)

        legend_text = "\n".join(
            f"- {item}" for item in site_data["legend"]
        )

        return (
            f"CONTEXTE SUPPLÉMENTAIRE — {site_data['name'].upper()}\n\n"
            "Pour cette interface de réservation, utilise la légende suivante :\n\n"
            f"{legend_text}\n\n"
            "Utilise cette correspondance pour classifier chaque siège\n"
            "individuellement selon sa couleur réelle.\n\n"
            "Les prix restent dynamiques et doivent être extraits\n"
            "uniquement lorsqu'ils sont explicitement associés à un siège."
        )

    print(f"No legend found for domain: {domain}", flush=True)
    return ""

def analyze_seatmap_with_vision(image_bytes: bytes,domain: str = "") -> Dict[str, Any]:        # Open the screenshot received from the extension.
    image = Image.open(io.BytesIO(image_bytes))

    # Initialize the new Gemini client.
    client = new_genai.Client(
        api_key=os.environ["GEMINI_API_KEY"],
        http_options={
            "timeout": 60000,  # 60 seconds: a high-resolution full seat map takes longer
            "retry_options": {
            "attempts": 1  # Disable automatic retries
            }
        }
    )

    # Build the prompt using the website legend.
    site_context = get_site_context(domain)
    prompt = SEATMAP_PROMPT.replace("{SITE_CONTEXT}", site_context)

    # The full prompt is in prompts.py; printing it buried the useful logs.
    print(f"Gemini prompt ready ({len(prompt)} characters, legend: {'yes' if site_context else 'no'}).", flush=True)

    print("Starting Gemini API request...", flush=True)

    # Analyze the seat map using Gemini. A busy model (503 / 429) is a
    # temporary error: retry twice, a few seconds apart. Other errors are
    # raised at once so that the quota is not wasted.
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=[prompt, image],
                config={
                    "temperature": 0.0,
                    # A full seat map is tall (often 2000-4000 px): at the
                    # default resolution the small × marks on light seats
                    # were lost (Transavia test, rows 7-10).
                    "media_resolution": "MEDIA_RESOLUTION_HIGH"
                }
            )
            break
        except Exception as error:
            busy = any(code in str(error) for code in ("503", "429", "UNAVAILABLE", "RESOURCE_EXHAUSTED"))
            if not busy or attempt == 2:
                raise
            print(f"Gemini busy, retrying in {3 * (attempt + 1)} s...", flush=True)
            time.sleep(3 * (attempt + 1))

    print("Gemini API request completed!", flush=True)

    # Retrieve Gemini's response.
    if not response.text:
        raise ValueError("Gemini returned an empty response.")

    text_response = response.text.strip()

    if text_response.startswith("```"):
        text_response = re.sub(r"^```(?:json)?\n?", "", text_response)
        text_response = re.sub(r"\n?```$", "", text_response)

    return json.loads(text_response)
