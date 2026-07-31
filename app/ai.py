import os


class AINotConfigured(Exception):
    """Raised whenever Vertex AI credentials/project aren't set up yet."""


def _project() -> str:
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise AINotConfigured(
            "Vertex AI isn't configured yet. Set GOOGLE_CLOUD_PROJECT (and "
            "GOOGLE_CLOUD_LOCATION, default 'us-central1') and authenticate with "
            "`gcloud auth application-default login`, then restart the server."
        )
    return project


def _model():
    from vertexai.generative_models import GenerativeModel
    import vertexai

    project = _project()
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
    try:
        vertexai.init(project=project, location=location)
        return GenerativeModel("gemini-2.0-flash-001")
    except Exception as e:  # missing ADC, disabled API, bad project, etc.
        raise AINotConfigured(f"Vertex AI call failed: {e}") from e


def is_configured() -> bool:
    return bool(os.environ.get("GOOGLE_CLOUD_PROJECT"))


def chat(message: str, context: str) -> str:
    model = _model()
    prompt = (
        "You are the assistant inside Nexo, a personal deadline tracker. "
        "Answer the user's question about their tasks using only the data below. "
        "Be concise and specific.\n\n"
        f"Current task data:\n{context}\n\nUser question: {message}"
    )
    response = model.generate_content(prompt)
    return response.text


def daily_recommendation(context: str) -> str:
    model = _model()
    prompt = (
        "You are Nexo's morning briefing assistant. Using only the data below "
        "(weather, overdue/due-soon tasks, routines), write a short (3-5 sentence) "
        "recommendation for how to approach today. Be specific and practical — "
        "call out anything overdue first, factor in the weather if relevant "
        "(e.g. suggest indoor time if it's going to rain), and mention routine "
        "streaks worth protecting. No headers, no bullet points, just plain prose.\n\n"
        f"Today's data:\n{context}"
    )
    response = model.generate_content(prompt)
    return response.text


def summarize_text(task_title: str, text: str) -> str:
    model = _model()
    prompt = (
        f"Write a short, useful summary (5-8 sentences max) of the documents below "
        f"for a task called '{task_title}'. Focus on what the person needs to know "
        f"or do. Documents:\n\n{text}"
    )
    response = model.generate_content(prompt)
    return response.text


def extract_tasks(prompt: str, categories: list[str], local_now: str) -> str:
    """Turns a free-form description into a JSON array of task rows matching
    Nexo's bulk-creation schema. Returns raw JSON text (caller parses it)."""
    model = _model()
    categories_str = ", ".join(categories) if categories else "other"
    instructions = f"""You are the task-extraction engine for Nexo, a personal deadline tracker.

Convert the user's plain-language description into a JSON array of task objects.
Output ONLY the JSON array — no markdown, no commentary.

Each object must have exactly these fields:
- "title": short string (required)
- "type": one of the existing categories [{categories_str}], or a new short
  lowercase_with_underscores category if none fit (required)
- "due_date": ISO 8601 datetime INCLUDING a UTC offset or 'Z' (required).
  Resolve relative dates ("tomorrow", "Friday", "next week") against the
  user's current local date/time given below.
- "priority": one of "low", "medium", "high", "critical" (required; default
  to "medium" if the user gave no signal)
- "notes": short string or null (optional)

The user's current local date/time is: {local_now}

Example input:
"Hackathon prototype due Friday 6pm, demo video by Monday 10am, and a team standup tomorrow 9am."

Example output:
[
  {{"title": "Submit prototype", "type": "hackathon", "due_date": "2026-08-07T18:00:00-04:00", "priority": "high", "notes": null}},
  {{"title": "Demo video", "type": "hackathon", "due_date": "2026-08-10T10:00:00-04:00", "priority": "medium", "notes": null}},
  {{"title": "Team standup", "type": "meeting", "due_date": "2026-08-01T09:00:00-04:00", "priority": "medium", "notes": null}}
]

Now extract tasks from this description:
{prompt}
"""
    response = model.generate_content(
        instructions,
        generation_config={"response_mime_type": "application/json"},
    )
    return response.text
