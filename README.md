# Nexo

A personal deadline tracker — urgency-first task view, daily routines with streaks,
bulk task creation (CSV or plain-language prompt), and an optional AI layer
(Vertex AI Gemini) for chat, document summaries, and a daily briefing with weather.

Built with FastAPI + SQLite on the backend, vanilla HTML/CSS/JS on the frontend —
no build step, runs locally.

## Setup

```bash
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe run.py
```

Then open http://localhost:8000.

## Optional: AI features (Vertex AI)

Chat, task summaries, bulk-from-prompt, and the daily briefing all require a
Google Cloud project with Vertex AI enabled. Without it, the app runs fully —
those features just show a "not configured" message.

```bash
gcloud auth application-default login
```

Set before starting the server:

- `GOOGLE_CLOUD_PROJECT` — your GCP project ID
- `GOOGLE_CLOUD_LOCATION` — optional, defaults to `us-central1`

## Weather

Uses [Open-Meteo](https://open-meteo.com/) (no API key required). Location is
set via the 📍 button on the Today card, which uses the browser's geolocation.
