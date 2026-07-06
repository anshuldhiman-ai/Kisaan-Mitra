"""
api.py — Thin FastAPI wrapper around the Kisan Mitra agent.

This exposes agent.py's get_advice() over HTTP so any frontend (our React app,
curl, mobile, etc.) can use the agent. It intentionally contains NO agent logic
of its own — the system prompt, the weather tool, and the function-calling loop
all live in agent.py and are reused as-is.

Endpoints:
    POST /api/advise             -> run the agent, return { "advice": "<markdown>" }
    GET  /api/pincode/{pincode}  -> resolve an Indian PIN code to villages/towns
    GET  /api/health             -> { "status": "ok" }   (for Cloud Run health checks)
"""

import os
import re
import time
from typing import Optional

import requests
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Reuse the agent exactly as-is. Do not reimplement its logic here.
from agent import get_advice

app = FastAPI(
    title="Kisaan Mitra API",
    description="Your crop's problem. Today's weather. One clear answer.",
    version="1.0.0",
)

# --- CORS -------------------------------------------------------------------
# Allow the frontend to call this API from the browser. In development the Vite
# dev server runs on http://localhost:5173. Override / extend via the
# ALLOWED_ORIGINS env var (comma-separated) when deploying — e.g. set it to your
# deployed frontend URL. "*" is included by default to keep the hackathon demo
# frictionless; tighten this for production.
_default_origins = "http://localhost:5173,http://localhost:4173,http://localhost:3000,*"
ALLOWED_ORIGINS = [
    o.strip()
    for o in os.getenv("ALLOWED_ORIGINS", _default_origins).split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,  # we don't use cookies/auth; keep it simple
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Health check -----------------------------------------------------------
@app.get("/api/health")
def health() -> dict:
    """Simple liveness probe for Cloud Run / load balancers."""
    return {"status": "ok"}


# --- PIN code lookup ---------------------------------------------------------
# Resolves an Indian postal PIN code to its villages/towns (post offices) using
# the free India Post API. The frontend uses this so a farmer can pick their
# exact village instead of typing a place name the geocoder might not know.
# PIN->places mappings never change in practice, so a simple in-memory cache
# makes repeat lookups instant.
_pincode_cache = {}


@app.get("/api/pincode/{pincode}")
def pincode_lookup(pincode: str) -> JSONResponse:
    """Return { success, places: [{name, block, district, state, pincode}] }."""
    if not re.fullmatch(r"[1-9][0-9]{5}", pincode):
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "error": "Please enter a valid 6-digit Indian PIN code.",
                "places": [],
            },
        )

    if pincode in _pincode_cache:
        return JSONResponse(content=_pincode_cache[pincode])

    try:
        # The India Post API drops connections without a browser-like UA.
        resp = requests.get(
            f"https://api.postalpincode.in/pincode/{pincode}",
            headers={"User-Agent": "Mozilla/5.0 (KisanMitra/1.0)"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.exceptions.RequestException, ValueError):
        return JSONResponse(
            status_code=502,
            content={
                "success": False,
                "error": (
                    "The PIN code service is unreachable right now. "
                    "Please try again, or choose your area from the list instead."
                ),
                "places": [],
            },
        )

    entry = data[0] if isinstance(data, list) and data else {}
    offices = entry.get("PostOffice") or []
    if entry.get("Status") != "Success" or not offices:
        return JSONResponse(
            status_code=404,
            content={
                "success": False,
                "error": f"No places found for PIN code {pincode}. Please check it.",
                "places": [],
            },
        )

    seen = set()
    places = []
    for po in offices:
        name = (po.get("Name") or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        places.append(
            {
                "name": name,
                "block": (po.get("Block") or "").strip(),
                "district": (po.get("District") or "").strip(),
                "state": (po.get("State") or "").strip(),
                "pincode": pincode,
            }
        )

    payload = {"success": True, "places": places}
    _pincode_cache[pincode] = payload
    return JSONResponse(content=payload)


# --- Main endpoint ----------------------------------------------------------
@app.post("/api/advise")
async def advise(
    location: str = Form(...),
    question: str = Form(""),
    image: Optional[UploadFile] = File(None),
) -> JSONResponse:
    """
    Run the agent and return its advice as markdown text.

    Accepts multipart/form-data:
        - location (required): city name, used for the weather lookup
        - question (optional): the farmer's plain-text description
        - image    (optional): a jpg/jpeg/png photo of the plant/leaf

    Returns JSON: { "advice": "<full markdown text from get_advice>", "response_time_seconds": <float> }

    Note: get_advice() already returns friendly "⚠️ ..." strings on failure
    instead of raising, so the frontend can just display whatever comes back.
    """
    # Track response time
    start_time = time.time()
    
    # Basic validation mirroring the Streamlit UI: need a question OR an image,
    # and a location is always required.
    if not question and image is None:
        return JSONResponse(
            status_code=400,
            content={"advice": "Please describe the problem or upload a photo (or both)."},
        )
    if not location:
        return JSONResponse(
            status_code=400,
            content={"advice": "Please enter your location so I can check the weather."},
        )

    # Read the uploaded image into bytes + mime type, exactly like app.py does
    # with Streamlit's uploaded_image.getvalue() / uploaded_image.type.
    image_bytes = None
    image_mime = "image/jpeg"
    if image is not None:
        image_bytes = await image.read()
        image_mime = image.content_type or "image/jpeg"

    # Call the agent. api_key is left to agent.py's own os.getenv("GEMINI_API_KEY").
    advice_text = get_advice(
        question=question,
        location=location,
        image_bytes=image_bytes,
        image_mime_type=image_mime,
    )

    # Calculate response time
    response_time = time.time() - start_time

    return JSONResponse(content={
        "advice": advice_text,
        "response_time_seconds": round(response_time, 2)
    })


# --- Optionally serve the built React frontend ------------------------------
# In the Docker image we copy frontend/dist -> ./static. If that folder exists,
# we serve it at "/" so ONE container (and one Cloud Run URL) serves both the UI
# and the API. In local dev this folder doesn't exist, so we skip it and you run
# the Vite dev server separately — the /api/* routes above still work either way.
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
if os.path.isdir(_STATIC_DIR):
    from fastapi.staticfiles import StaticFiles

    # html=True makes it serve index.html at "/" and fall back to it for routes.
    app.mount("/", StaticFiles(directory=_STATIC_DIR, html=True), name="static")


# --- Local dev entrypoint ---------------------------------------------------
# Allows `python api.py` in addition to `uvicorn api:app`. Cloud Run sets $PORT.
if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8080"))
    uvicorn.run("api:app", host="0.0.0.0", port=port, reload=False)
