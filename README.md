# 🌱 Kisan Mitra — AI Agricultural Advisor

*"Kisan Mitra" means "Farmer's Friend."*

An AI **agent** that gives smallholder farmers **practical, weather-aware crop
advice** from a plain-text description and/or a photo of a plant or leaf.

Built for the **Kaggle "AI Agents: Intensive Vibe Coding" capstone — Agents for
Good** track.

![Powered by Gemini + Open-Meteo](https://img.shields.io/badge/Gemini-function%20calling-4d7c0f)
![Weather](https://img.shields.io/badge/Open--Meteo-no%20API%20key-65a30d)

---

## What it does

A farmer describes a crop problem in plain language and optionally uploads a
photo of an affected plant/leaf. The agent then:

1. **Diagnoses** the likely issue — using Gemini's multimodal reasoning when a
   photo is provided.
2. **Checks the weather** — the model decides on its own to call a `get_weather`
   tool (Open-Meteo) for the farmer's location: current conditions + a 3-day
   forecast.
3. **Combines both** into one concise, jargon-free recommendation — *what* to do
   and *when*. e.g. *"Spray today — it's dry — but not tomorrow, heavy rain is
   expected which would wash the fungicide off."*

This is a **single agent** using **function calling** (tool use). The weather
lookup is never hardcoded — the model chooses when to call it.

## The problem it solves — *Agents for Good*

Smallholder farmers grow a third of the world's food, yet most have **little or
no access to agronomists** and rarely get **real-time, weather-informed
guidance**. A badly-timed action — spraying right before rain, watering during a
heatwave — can cost an entire harvest. Kisan Mitra puts an always-available,
weather-aware advisor in a farmer's pocket, for free, in plain language.

---

## Architecture

```
 ┌─────────────────┐    multipart POST     ┌──────────────────────┐
 │  React frontend │ ───/api/advise──────▶ │  FastAPI backend     │
 │  (Vite+Tailwind)│ ◀──{ "advice": md }── │  (api.py)            │
 └─────────────────┘                       │        │             │
                                           │        ▼             │
                                           │  agent.get_advice()  │
                                           │   • system prompt    │
                                           │   • function-calling │
                                           │     loop             │
                                           └───┬───────────┬──────┘
                                               │           │
                                    Gemini API │           │ get_weather tool
                                 (multimodal + │           │ (Open-Meteo:
                                 function call)▼           ▼  geocode+forecast)
```

- **LLM:** Google Gemini (`gemini-2.5-flash`) via the `google-genai` SDK
- **Weather tool:** [Open-Meteo](https://open-meteo.com/) — free, **no API key**
- **Backend:** FastAPI (`/api/advise`, `/api/health`)
- **Frontend:** React + Vite + Tailwind v4 (warm/earthy, mobile-first)
- **Fallback UI:** Streamlit (`app.py`) — kept for a zero-frontend demo
- **No** database, auth, memory, or multi-agent orchestration — by design.

### Project structure
```
Kisan Mitra/
├── backend/
│   ├── agent.py          # the agent: system prompt, get_weather tool, FC loop
│   ├── api.py            # thin FastAPI wrapper (also serves the built frontend)
│   └── requirements.txt  # google-genai, fastapi, uvicorn, python-multipart, requests
├── frontend/             # React + Vite + Tailwind app (primary UI)
│   └── src/App.jsx
├── app.py                # optional Streamlit fallback UI (reuses backend/agent.py)
├── Dockerfile            # one image: builds frontend + runs FastAPI (Cloud Run)
└── README.md
```

The function-calling loop in `backend/agent.py` is heavily commented so you can
follow exactly what happens on each round-trip with the model.

---

## Setup

### Prerequisites
- Python 3.10+
- Node 18+ (for the frontend)
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey)

### The one environment variable you need

| Variable         | Required | Purpose                                  |
|------------------|----------|------------------------------------------|
| `GEMINI_API_KEY` | ✅ Yes   | Authenticates the Gemini API call        |
| `ALLOWED_ORIGINS`| optional | Comma-separated CORS origins (defaults are dev-friendly) |

> Open-Meteo needs **no key**. If your key is currently in a `.env` as
> `GOOGLE_API_KEY`, just export it as `GEMINI_API_KEY` (see below).

---

## Run it locally

### ⚡ Quick start (Windows) — just double-click

Batch scripts are included at the project root. They auto-load your
`GEMINI_API_KEY` from the environment or the `.env` file (accepting either
`GEMINI_API_KEY` or `GOOGLE_API_KEY`) and install dependencies on first run.

| Script | What it does |
|--------|--------------|
| **`run-all.bat`** | Starts backend **and** frontend in two windows → open http://localhost:5173 |
| `run-backend.bat` | Backend only (FastAPI on :8080) |
| `run-frontend.bat`| Frontend only (Vite on :5173) |
| `run-streamlit.bat`| The Streamlit fallback UI (:8501) |

Fastest path: double-click **`run-all.bat`**, then open **http://localhost:5173**.

> Prefer the manual commands (or on macOS/Linux)? See below.

### Manual — Backend (FastAPI)
```bash
cd backend
pip install -r requirements.txt

# set your key (PowerShell)
$env:GEMINI_API_KEY = "your-key-here"
# ...or bash:  export GEMINI_API_KEY="your-key-here"

uvicorn api:app --reload --port 8080
```
Backend is now at `http://localhost:8080` (health check: `/api/health`).

### Manual — Frontend (React)
In a **second terminal**:
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. The dev app calls the backend at
`http://localhost:8080` by default (override with `VITE_API_BASE_URL` — see
`frontend/.env.example`).

### Manual — (Optional) Streamlit fallback
A no-frontend demo option that reuses the same agent:
```bash
pip install streamlit
$env:GEMINI_API_KEY = "your-key-here"   # (bash: export GEMINI_API_KEY=...)
streamlit run app.py
```
Opens at `http://localhost:8501`.

---

## 🎬 Demo script (copy-paste these)

Reliable inputs for a live demo — no improvising on stage.

### Example 1 — Text only (weather-driven timing) ⭐ best first demo
- **Location:** `Nagpur`
- **Question:**
  > My tomato plants have white powdery spots on the leaves. I was planning to
  > spray fungicide today. Is that a good idea?

  *Shows:* powdery-mildew diagnosis **+** the agent calling the weather tool and
  telling you whether to spray today or wait, based on the real forecast.

### Example 2 — Text only (irrigation)
- **Location:** `Nairobi`
- **Question:**
  > My maize leaves are curling and the soil looks dry. Should I water heavily
  > today?

  *Shows:* watering advice that factors in upcoming rain.

### Example 3 — With a photo (multimodal diagnosis)
- **Location:** `Pune`
- **Question:** `What is wrong with this leaf and what should I do about it?`
- **Photo:** upload any clear image of a diseased/spotted leaf (a quick web
  search for *"tomato leaf blight"* gives a good demo image).

  *Shows:* a visual diagnosis from the photo **+** weather-aware treatment timing.

> The three example prompts are also built into the frontend as one-tap chips.

---

## ☁️ Deploy to Google Cloud Run

The `Dockerfile` builds **one** image: it compiles the React frontend and runs
the FastAPI backend, which serves both the UI and the `/api` routes. So you get
**one Cloud Run URL** for the whole app.

> **Starter Tier / no billing account:** Cloud Run is usable on Google Cloud's
> free Starter Tier. You do **not** need a local Docker install — `gcloud`
> builds the image for you with Cloud Build from the `Dockerfile`.

### One-time setup
```bash
# install & init the gcloud CLI, then:
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com
```

### Deploy (from the project root — the folder with the Dockerfile)
```bash
gcloud run deploy kisan-mitra \
  --source . \
  --region asia-south1 \
  --allow-unauthenticated \
  --set-env-vars GEMINI_API_KEY=YOUR_GEMINI_KEY
```
- `--source .` → Cloud Build builds the `Dockerfile`; no local Docker needed.
- `--allow-unauthenticated` → public demo URL.
- Pick a `--region` near you (e.g. `asia-south1` Mumbai, `us-central1`).
- Cloud Run injects `$PORT`; the app already binds to it.

When it finishes, gcloud prints a **Service URL** — that's your live app. ✅

### Safer: key as a secret (recommended)
Instead of putting the key in `--set-env-vars`:
```bash
echo -n "YOUR_GEMINI_KEY" | gcloud secrets create gemini-api-key --data-file=-
gcloud run deploy kisan-mitra \
  --source . --region asia-south1 --allow-unauthenticated \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest
```

> ⚠️ **You must set `GEMINI_API_KEY` on the Cloud Run service** (either
> `--set-env-vars` or `--set-secrets`). Without it the agent returns a friendly
> "no API key" message instead of advice.

---

## Notes & limitations
- Prototype for a hackathon — **not** a substitute for a professional agronomist.
- No persistent memory: each question is independent (frontend keeps state only
  for the current session).
- Gracefully handles weather-API or Gemini failures so a live demo won't crash —
  `get_advice()` returns friendly `⚠️ …` strings that the UI simply displays.

---

*⚡ Powered by Gemini + Open-Meteo · Agents for Good capstone prototype.*
