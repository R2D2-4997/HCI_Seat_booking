# ============================================================
# Analyse d'une capture d'écran du plan de sièges avec Gemini
# Responsable : Personne 2
# ============================================================

import io
import json
import os
import re
from typing import Any, Dict

from PIL import Image
from dotenv import load_dotenv
from pathlib import Path
from google import genai as new_genai
from prompts import SEATMAP_PROMPT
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
    # Load the known website legends.
    legends_path = Path(__file__).with_name("seat_legends.json")

    with legends_path.open("r", encoding="utf-8") as file:
        legends = json.load(file)

    # Normalize the domain.
    domain = domain.lower().strip().rstrip(".")

    # Find a matching website or subdomain.
    for site_domain, site_data in legends.items():
        if domain == site_domain or domain.endswith("." + site_domain):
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

def analyze_seatmap_with_vision(image_bytes: bytes,domain: str = "airfrance.fr") -> Dict[str, Any]:        # Open the screenshot received from the extension.
    image = Image.open(io.BytesIO(image_bytes))

    # Initialize the new Gemini client.
    client = new_genai.Client(
        api_key=os.environ["GEMINI_API_KEY"],
        http_options={
            "timeout": 30000,  # 30 seconds
            "retry_options": {
            "attempts": 1  # Disable automatic retries
            }
        }
    )

    # Build the prompt using the website legend.
    site_context = get_site_context(domain)
    prompt = SEATMAP_PROMPT.replace("{SITE_CONTEXT}", site_context)

    print(prompt, flush=True)

    print("Starting Gemini API request...", flush=True)

    # Analyze the seat map using Gemini.
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[SEATMAP_PROMPT, image],
        config={
            "temperature": 0.0
        }
    )

    print("Gemini API request completed!", flush=True)

    # Retrieve Gemini's response.
    if not response.text:
        raise ValueError("Gemini returned an empty response.")

    text_response = response.text.strip()

    if text_response.startswith("```"):
        text_response = re.sub(r"^```(?:json)?\n?", "", text_response)
        text_response = re.sub(r"\n?```$", "", text_response)

    return json.loads(text_response)
