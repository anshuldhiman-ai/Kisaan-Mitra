"""
agent.py — Core agent logic for Kisan Mitra.

Kept separate from the Streamlit UI (app.py) so the "brain" of the app
(system prompt, the weather tool, and the function-calling loop) is easy to
read on its own.

The flow, in plain English:
  1. We send the farmer's question (+ optional photo) to Gemini.
  2. Gemini decides on its own whether it needs weather data. If it does, it
     asks us to run our `get_weather` tool (this is "function calling").
  3. We run the tool, hand the result back to Gemini, and Gemini writes the
     final, weather-aware recommendation.

Nothing about the weather call is hardcoded — the model chooses when (and if)
to call it. That is what makes this an "agent" rather than a fixed script.
"""

import os
import time
from typing import Optional

import httpx
import requests
from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

# Load the project-root .env (one level above /backend) so the API key works no
# matter how the app is launched (uvicorn, python api.py, streamlit, tests...).
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))
load_dotenv()  # also pick up a backend-local .env if one exists

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Fast, multimodal models that support function calling, in preference order.
# flash-lite goes first: it answers in a few seconds, has the largest free-tier
# quota, and is rarely congested. gemini-2.0-flash is second with good quota.
# gemini-2.5-flash is REMOVED due to extremely low free tier quota (20 requests/day)
# which causes frequent 429 errors. The remaining models handle this task well.
MODEL_CANDIDATES = [
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
]

# Sticky preference: once a model works (or the first one starts 503ing), start
# subsequent requests with the model that actually responded, so every user
# after the first doesn't pay the failover cost again.
_preferred_model = MODEL_CANDIDATES[0]  # Always start with highest quota model

# Track models that are currently quota-exhausted to avoid retrying them
_quota_exhausted_models = set()  # Cleared for new API key
_quota_exhausted_reset_time = 0
_quota_cooldown_seconds = 300  # 5 minutes cooldown for quota-exhausted models

SYSTEM_PROMPT = (
    "You are an agricultural advisor for smallholder farmers. Be concise, practical, "
    "and avoid jargon. Give specific next steps. "
    "If a photo is provided, diagnose the issue. Use get_weather for timing-dependent "
    "advice (spraying, watering, harvesting). Combine diagnosis with weather data. "
    "Call get_weather at most ONCE. If it fails, give advice without weather. "
    "Structure answers with short, clear sections."
)


# ---------------------------------------------------------------------------
# The one tool our agent can use: get_weather
# ---------------------------------------------------------------------------

# Shared session so the geocode + forecast calls reuse one TLS connection
# instead of paying a fresh handshake each time (saves several seconds).
_http = requests.Session()
# Configure connection pooling for better performance
_http.mount('https://', requests.adapters.HTTPAdapter(
    pool_connections=10,
    pool_maxsize=10,
    max_retries=0
))

# Cache for weather data to avoid repeated API calls for the same location.
# Cache entries expire after 30 minutes to ensure data stays reasonably fresh.
_weather_cache = {}
_weather_cache_ttl = 30 * 60  # 30 minutes in seconds

# Cache for geocoding results to avoid repeated location lookups
_geocode_cache = {}
_geocode_cache_ttl = 60 * 60  # 1 hour for geocoding (locations don't change often)

def _geocode(location: str) -> Optional[dict]:
    """
    Resolve a location string to the best-matching place from Open-Meteo's
    geocoder (backed by GeoNames).

    Built for Indian-style locations like "Village, District, State, India":
    we try each comma-separated part from most specific (village) to broadest
    (state), and prefer matches inside India whenever the string mentions
    India. So even when a small village isn't in the geocoding database, we
    still fall back to its district or state and return a nearby forecast
    instead of failing outright.
    
    Results are cached for 1 hour to avoid repeated geocoding API calls.
    """
    # Check cache first
    cache_key = location.lower().strip()
    current_time = time.time()
    if cache_key in _geocode_cache:
        cached_data, cached_time = _geocode_cache[cache_key]
        if current_time - cached_time < _geocode_cache_ttl:
            return cached_data
    
    raw_parts = [p.strip() for p in location.split(",") if p.strip()]
    prefer_india = any(p.lower() in ("india", "bharat") for p in raw_parts)
    parts = [p for p in raw_parts if p.lower() not in ("india", "bharat")]
    if not parts:
        return None

    fallback = None        # best match anywhere, if nothing matches in India
    india_fallback = None  # best India match whose state we couldn't confirm
    for name in parts:
        try:
            resp = _http.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": name, "count": 5, "language": "en", "format": "json"},
                timeout=2,
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
        except requests.exceptions.RequestException:
            continue

        if not results:
            continue
        if fallback is None:
            fallback = results[0]
        if not prefer_india:
            return results[0]

        indian = [r for r in results if r.get("country_code") == "IN"]
        if not indian:
            continue
        # Many Indian villages share a name across states. If the farmer also
        # gave a district/state, prefer the hit whose admin areas match it —
        # otherwise "Pipariya, Madhya Pradesh" can resolve into Chhattisgarh.
        other_parts = {p.lower() for p in parts if p is not name}
        for r in indian:
            admins = {
                (r.get("admin1") or "").lower(),
                (r.get("admin2") or "").lower(),
            }
            if admins & other_parts:
                result = r
                _geocode_cache[cache_key] = (result, current_time)
                return result
        if india_fallback is None:
            india_fallback = indian[0]

    result = india_fallback or fallback
    if result:
        _geocode_cache[cache_key] = (result, current_time)
    return result


def get_weather(location: str) -> dict:
    """
    Look up current + 3-day weather for a place using the free Open-Meteo API.

    No API key is required. We first geocode the place name into latitude /
    longitude (with India-aware fallbacks — see _geocode), then fetch the
    forecast.

    Returns a dict with current temp, humidity, and a simple 3-day precipitation
    outlook. On any failure it returns an {"error": ...} dict instead of raising
    so the demo never crashes — the model can still respond without weather.
    
    Results are cached for 30 minutes to significantly reduce response time
    for repeated queries of the same location.
    """
    # Check cache first
    cache_key = location.lower().strip()
    current_time = time.time()
    if cache_key in _weather_cache:
        cached_data, cached_time = _weather_cache[cache_key]
        if current_time - cached_time < _weather_cache_ttl:
            return cached_data
    
    try:
        # --- Step 1: turn the place name into coordinates (geocoding) ---
        place = _geocode(location)
        if not place:
            return {
                "error": (
                    f"Could not find '{location}' on the weather map. "
                    "Answer without weather data."
                )
            }

        lat, lon = place["latitude"], place["longitude"]
        resolved_name = ", ".join(
            filter(None, [place.get("name"), place.get("admin1"), place.get("country")])
        )

        # --- Step 2: fetch current conditions + 3-day forecast ---
        weather_resp = _http.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,precipitation",
                "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,temperature_2m_min",
                "forecast_days": 3,
                "timezone": "auto",
            },
            timeout=3,
        )
        weather_resp.raise_for_status()
        w = weather_resp.json()

        current = w.get("current", {})
        daily = w.get("daily", {})

        # Build a clean, model-friendly 3-day forecast list.
        forecast = []
        dates = daily.get("time", [])
        for i in range(len(dates)):
            forecast.append(
                {
                    "date": dates[i],
                    "precipitation_mm": daily.get("precipitation_sum", [None] * len(dates))[i],
                    "rain_chance_percent": daily.get("precipitation_probability_max", [None] * len(dates))[i],
                    "temp_max_c": daily.get("temperature_2m_max", [None] * len(dates))[i],
                    "temp_min_c": daily.get("temperature_2m_min", [None] * len(dates))[i],
                }
            )

        result = {
            "location": resolved_name,
            "current_temp_c": current.get("temperature_2m"),
            "current_humidity_percent": current.get("relative_humidity_2m"),
            "current_precipitation_mm": current.get("precipitation"),
            "forecast_next_3_days": forecast,
        }
        
        # Store in cache
        _weather_cache[cache_key] = (result, current_time)
        
        return result

    except requests.exceptions.RequestException as e:
        # Network / API problem — degrade gracefully.
        return {"error": f"Weather service unavailable: {e}"}
    except Exception as e:  # noqa: BLE001 - last-resort guard for the demo
        return {"error": f"Unexpected error while fetching weather: {e}"}


# The schema Gemini reads to understand our tool. This is how the model knows
# the tool exists, what it does, and what arguments to send.
WEATHER_TOOL_DECLARATION = types.FunctionDeclaration(
    name="get_weather",
    description=(
        "Get current weather and a 3-day precipitation/temperature forecast for "
        "a location. Use this whenever timing advice (spraying, watering, "
        "harvesting) depends on the weather."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "location": types.Schema(
                type=types.Type.STRING,
                description=(
                    "The farmer's location EXACTLY as they gave it, e.g. "
                    "'Shirpur, Dhule, Maharashtra, India' or 'Nagpur'. Do not "
                    "shorten or rewrite it."
                ),
            ),
        },
        required=["location"],
    ),
)

# Map tool names -> the actual Python function to run. Makes the loop below
# generic: if you add more tools later, just register them here.
AVAILABLE_TOOLS = {
    "get_weather": get_weather,
}


def _generate_with_fallback(client, contents, config):
    """
    Call generate_content, failing over across MODEL_CANDIDATES on overload
    errors (429/500/503/504) instead of retrying one congested model forever.
    Remembers the model that worked so later requests go straight to it.
    
    Also tracks quota-exhausted models and skips them for a cooldown period.
    For 503 errors, retries with exponential backoff before failing over.
    """
    global _preferred_model, _quota_exhausted_models, _quota_exhausted_reset_time
    
    # Reset quota-exhausted tracking after cooldown period
    current_time = time.time()
    if current_time - _quota_exhausted_reset_time > _quota_cooldown_seconds:
        _quota_exhausted_models.clear()
        _quota_exhausted_reset_time = current_time
    
    # Try the sticky preferred model first, then the rest in declared order.
    # Skip models that are currently quota-exhausted.
    order = [_preferred_model] + [m for m in MODEL_CANDIDATES if m != _preferred_model]
    order = [m for m in order if m not in _quota_exhausted_models]
    
    # If all models are quota-exhausted, reset and try anyway (better than failing)
    if not order:
        _quota_exhausted_models.clear()
        order = MODEL_CANDIDATES
    
    last_err = None
    max_retries = 2  # Retry 503 errors up to 2 times per model
    
    for model in order:
        for attempt in range(max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=model, contents=contents, config=config
                )
                _preferred_model = model
                return response
            except genai_errors.APIError as e:
                error_code = getattr(e, "code", None)
                if error_code in (429, 500, 503, 504):
                    # Mark this model as quota-exhausted for 429 errors specifically
                    if error_code == 429:
                        _quota_exhausted_models.add(model)
                        _quota_exhausted_reset_time = current_time
                        last_err = e
                        break  # Don't retry quota errors
                    # For 503 (high demand), retry with backoff
                    if error_code == 503 and attempt < max_retries:
                        backoff = (attempt + 1) * 2  # 2s, 4s backoff
                        time.sleep(backoff)
                        last_err = e
                        continue
                    last_err = e
                    break  # Move to next model
                raise
            except httpx.HTTPError as e:
                # Timeouts / dropped connections — treat like an overloaded model.
                if attempt < max_retries:
                    backoff = (attempt + 1) * 1  # 1s, 2s backoff for network errors
                    time.sleep(backoff)
                    last_err = e
                    continue
                last_err = e
                break
    raise last_err


# ---------------------------------------------------------------------------
# The agent: run the function-calling loop
# ---------------------------------------------------------------------------

def get_advice(
    question: str,
    location: str,
    image_bytes: Optional[bytes] = None,
    image_mime_type: str = "image/jpeg",
    api_key: Optional[str] = None,
) -> str:
    """
    Main entry point used by the UI. Returns the agent's final text advice.

    Args:
        question:   The farmer's plain-text description of the problem.
        location:   City name for the weather lookup.
        image_bytes: Optional raw bytes of an uploaded plant/leaf photo.
        image_mime_type: MIME type of that image ("image/jpeg" or "image/png").
        api_key:    Gemini API key. Falls back to the GEMINI_API_KEY env var.

    On any hard failure it returns a friendly error string (never raises) so the
    Streamlit demo keeps running.
    """
    api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        return (
            "⚠️ No Gemini API key found. Please set GEMINI_API_KEY (or "
            "GOOGLE_API_KEY) in the project's .env file or environment."
        )

    if not question and image_bytes is None:
        return "Please describe the problem or upload a photo so I can help."

    try:
        # No SDK retries and a hard 10s cap per request: an overloaded model
        # can hang ~90s before erroring, and the SDK would then retry it with
        # exponential backoff for minutes. We fail over to the next model in
        # MODEL_CANDIDATES instead — that takes seconds.
        # Note: Gemini API requires minimum 10s deadline.
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=10_000,  # milliseconds - minimum allowed by Gemini API
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

        # --- Build the first user turn: text + (optional) image ---
        # Gemini's multimodal input is just a list of "parts". We pass the
        # image straight in alongside the text — no separate vision pipeline.
        user_parts = []

        # A little context so the model knows the farmer's location up front.
        prompt_text = (question or "Please look at this photo of my plant and help.").strip()
        if location:
            prompt_text += f"\n\n(My location is: {location})"
        user_parts.append(types.Part.from_text(text=prompt_text))

        if image_bytes:
            user_parts.append(
                types.Part.from_bytes(data=image_bytes, mime_type=image_mime_type)
            )

        # `contents` is the running conversation. We append to it each turn.
        contents = [types.Content(role="user", parts=user_parts)]

        # Config tells Gemini our system prompt and which tools are on the table.
        # We disable AUTOMATIC function calling so we can run the loop ourselves
        # and clearly see each step (great for learning how agents work).
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(function_declarations=[WEATHER_TOOL_DECLARATION])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            ),
            # gemini-2.5-flash "thinks" by default, which adds 20-40s per call —
            # and this loop makes at least two calls. Farming advice doesn't
            # need deep reasoning, so turn thinking off for fast responses.
            thinking_config=types.ThinkingConfig(thinking_budget=0),
        )

        # --- The function-calling loop ---------------------------------------
        # Each iteration = one round-trip to Gemini. The model can either:
        #   (a) ask us to run a tool  -> we run it, feed the result back, loop
        #   (b) return final text     -> we're done, return it
        # We cap iterations so a misbehaving model can never loop forever.
        MAX_TURNS = 5
        for _ in range(MAX_TURNS):
            response = _generate_with_fallback(client, contents, config)

            candidate = response.candidates[0]

            # Collect any function calls the model wants us to make this turn.
            function_calls = [
                part.function_call
                for part in candidate.content.parts
                if getattr(part, "function_call", None)
            ]

            # (b) No tool requested -> the model gave its final answer.
            if not function_calls:
                return response.text

            # (a) The model asked for tool(s). Add its request to the history...
            contents.append(candidate.content)

            # ...then run each requested tool and collect the results.
            tool_response_parts = []
            for call in function_calls:
                tool_fn = AVAILABLE_TOOLS.get(call.name)
                if tool_fn is None:
                    result = {"error": f"Unknown tool: {call.name}"}
                else:
                    # call.args is a dict of the arguments Gemini chose.
                    result = tool_fn(**dict(call.args))

                # Hand the tool's output back to the model as a function response.
                tool_response_parts.append(
                    types.Part.from_function_response(
                        name=call.name,
                        response={"result": result},
                    )
                )

            # Add the tool results to the conversation and loop again so the
            # model can use them to write its final recommendation.
            contents.append(types.Content(role="user", parts=tool_response_parts))

        # If we somehow exhaust the loop without a final answer, say so cleanly.
        return (
            "I gathered some information but couldn't finalize advice. "
            "Please try rephrasing your question."
        )

    except Exception as e:  # noqa: BLE001 - keep the demo alive no matter what
        error_msg = str(e)
        # Provide more helpful messages for common errors
        if "503" in error_msg or "UNAVAILABLE" in error_msg:
            return (
                "⚠️ The AI service is currently experiencing high demand. "
                "This is temporary - please wait a moment and try again. "
                f"Error: {type(e).__name__}"
            )
        elif "429" in error_msg or "RESOURCE_EXHAUSTED" in error_msg:
            return (
                "⚠️ API quota limit reached. This usually resets daily. "
                "Please try again later or use a different API key. "
                f"Error: {type(e).__name__}"
            )
        return (
            "⚠️ Something went wrong while generating advice "
            f"({type(e).__name__}: {e}).\n\n"
            "Please check your GEMINI_API_KEY and internet connection, then try again."
        )

