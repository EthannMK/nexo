import csv
import io
import json
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, select

from . import ai, documents
from .ai import AINotConfigured
from .db import get_session, init_db
from .weather import WeatherError, get_weather
from .models import (
    Attachment,
    BulkPromptRequest,
    Category,
    CategoryCreate,
    ChatMessage,
    Priority,
    LocationUpdate,
    Recurrence,
    Setting,
    SettingUpdate,
    Task,
    TaskCreate,
    TaskStatus,
    TaskUpdate,
    urgency_score,
)

BASE_DIR = Path(__file__).parent
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Nexo")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    init_db()


def normalize_category_name(name: str) -> str:
    return name.strip().lower().replace(" ", "_")


def get_or_create_category(name: str, session: Session) -> str:
    normalized = normalize_category_name(name)
    if not normalized:
        raise HTTPException(400, "Category name cannot be empty")
    existing = session.exec(select(Category).where(Category.name == normalized)).first()
    if not existing:
        session.add(Category(name=normalized))
        session.commit()
    return normalized


@app.get("/api/categories")
def list_categories(session: Session = Depends(get_session)) -> List[str]:
    categories = session.exec(select(Category).order_by(Category.created_at)).all()
    return [c.name for c in categories]


@app.post("/api/categories", status_code=201)
def create_category(cat_in: CategoryCreate, session: Session = Depends(get_session)) -> dict:
    name = get_or_create_category(cat_in.name, session)
    return {"name": name}


# --- Settings (tiny key/value store, e.g. city for weather) -----------------
# NOTE: /api/settings/location must be registered before /api/settings/{key}
# below for the same reason the bulk routes had to precede /api/tasks/{task_id}
# — FastAPI matches in registration order, so the generic {key} route would
# otherwise swallow it and return the raw string instead of parsed lat/lon.

@app.get("/api/settings/location")
def get_location(session: Session = Depends(get_session)) -> Optional[dict]:
    setting = session.get(Setting, "location")
    if not setting:
        return None
    return json.loads(setting.value)


@app.put("/api/settings/location")
def put_location(payload: LocationUpdate, session: Session = Depends(get_session)) -> dict:
    value = json.dumps({"lat": payload.lat, "lon": payload.lon})
    setting = session.get(Setting, "location")
    if setting:
        setting.value = value
    else:
        setting = Setting(key="location", value=value)
    session.add(setting)
    session.commit()
    return {"lat": payload.lat, "lon": payload.lon}


@app.get("/api/settings/{key}")
def get_setting(key: str, session: Session = Depends(get_session)) -> dict:
    setting = session.get(Setting, key)
    return {"key": key, "value": setting.value if setting else None}


@app.put("/api/settings/{key}")
def put_setting(key: str, payload: SettingUpdate, session: Session = Depends(get_session)) -> dict:
    setting = session.get(Setting, key)
    if setting:
        setting.value = payload.value
    else:
        setting = Setting(key=key, value=payload.value)
    session.add(setting)
    session.commit()
    return {"key": key, "value": setting.value}


def iso_utc(dt: Optional[datetime]) -> Optional[str]:
    """SQLite drops tzinfo on round-trip; re-attach UTC before serializing so
    the browser doesn't reinterpret the wall-clock value in local time."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def serialize(task: Task) -> dict:
    data = task.model_dump(mode="json")
    data["due_date"] = iso_utc(task.due_date)
    data["created_at"] = iso_utc(task.created_at)
    data["synced_at"] = iso_utc(task.synced_at)
    data["ai_summary_updated_at"] = iso_utc(task.ai_summary_updated_at)
    data["completed_at"] = iso_utc(task.completed_at)
    data["urgency"] = round(urgency_score(task.due_date, task.priority), 2)
    return data


@app.get("/api/tasks")
def list_tasks(
    status: Optional[str] = None,
    type: Optional[str] = None,
    session: Session = Depends(get_session),
) -> List[dict]:
    query = select(Task)
    if status:
        query = query.where(Task.status == status)
    if type:
        query = query.where(Task.type == type)
    tasks = session.exec(query).all()
    result = [serialize(t) for t in tasks]
    result.sort(key=lambda t: t["urgency"], reverse=True)
    return result


def next_due_date(due_date: datetime, recurrence: Recurrence) -> datetime:
    if recurrence == Recurrence.weekly:
        return due_date + timedelta(days=7)
    if recurrence == Recurrence.weekdays:
        nxt = due_date + timedelta(days=1)
        while nxt.weekday() >= 5:  # Saturday=5, Sunday=6
            nxt += timedelta(days=1)
        return nxt
    return due_date + timedelta(days=1)  # daily


@app.post("/api/tasks", status_code=201)
def create_task(task_in: TaskCreate, session: Session = Depends(get_session)) -> dict:
    task = Task.model_validate(task_in)
    task.type = get_or_create_category(task.type, session)
    if task.recurrence and not task.routine_key:
        task.routine_key = uuid.uuid4().hex
    session.add(task)
    session.commit()
    session.refresh(task)
    return serialize(task)


# --- Bulk creation -----------------------------------------------------------
# NOTE: these must be registered before /api/tasks/{task_id} below — FastAPI
# matches routes in registration order, so a {task_id}: int route defined
# first would otherwise swallow GET /api/tasks/bulk-template etc. and fail
# trying to parse "bulk-template" as an int.

BULK_TEMPLATE_CSV = (
    "title,type,due_date,priority,notes\n"
    "Submit prototype,hackathon,2026-08-07T18:00:00,high,Zip file only\n"
    "Team standup,meeting,2026-08-01T09:00:00,medium,\n"
)


def build_task_from_row(data: Dict[str, Any], session: Session) -> tuple[Optional[Task], Optional[str]]:
    """Validates one bulk-creation row (from CSV, JSON, or AI extraction) and
    stages a Task. Never commits — the caller batches the commit."""
    title = str(data.get("title") or "").strip()
    if not title:
        return None, "missing title"

    due_raw = str(data.get("due_date") or "").strip()
    if not due_raw:
        return None, f"'{title}': missing due_date"
    try:
        due_date = datetime.fromisoformat(due_raw)
    except ValueError:
        return None, f"'{title}': unparsable due_date '{due_raw}' (use ISO 8601, e.g. 2026-08-07T18:00:00)"

    try:
        priority = Priority(str(data.get("priority") or "medium").strip().lower())
    except ValueError:
        priority = Priority.medium

    type_name = get_or_create_category(str(data.get("type") or "other").strip() or "other", session)
    notes = (str(data.get("notes")).strip() if data.get("notes") else None) or None

    task = Task(title=title, type=type_name, due_date=due_date, priority=priority, notes=notes)
    session.add(task)
    return task, None


def process_bulk_rows(rows: List[Dict[str, Any]], session: Session) -> dict:
    created: List[Task] = []
    errors: List[dict] = []
    for i, row in enumerate(rows, start=1):
        task, err = build_task_from_row(row, session)
        if err:
            errors.append({"row": i, "reason": err})
        else:
            created.append(task)
    session.commit()
    for t in created:
        session.refresh(t)
    return {
        "created_count": len(created),
        "error_count": len(errors),
        "created": [serialize(t) for t in created],
        "errors": errors,
    }


@app.get("/api/tasks/bulk-template")
def bulk_template():
    return Response(
        content=BULK_TEMPLATE_CSV,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=nexo_bulk_template.csv"},
    )


@app.get("/api/tasks/review-queue")
def review_queue(session: Session = Depends(get_session)) -> List[dict]:
    tasks = session.exec(select(Task).where(Task.status == TaskStatus.review)).all()
    return [serialize(t) for t in tasks]


@app.post("/api/tasks/bulk", status_code=201)
def bulk_create_tasks(rows: List[Dict[str, Any]], session: Session = Depends(get_session)) -> dict:
    if not rows:
        raise HTTPException(400, "No rows provided")
    return process_bulk_rows(rows, session)


@app.post("/api/tasks/bulk-csv", status_code=201)
async def bulk_create_from_csv(file: UploadFile, session: Session = Depends(get_session)) -> dict:
    raw = (await file.read()).decode("utf-8-sig", errors="ignore")
    rows = list(csv.DictReader(io.StringIO(raw)))
    if not rows:
        raise HTTPException(400, "CSV file has no data rows")
    return process_bulk_rows(rows, session)


@app.post("/api/tasks/bulk-from-prompt", status_code=201)
def bulk_create_from_prompt(payload: BulkPromptRequest, session: Session = Depends(get_session)) -> dict:
    if not payload.prompt.strip():
        raise HTTPException(400, "Prompt is empty")
    categories = session.exec(select(Category.name)).all()
    local_now = payload.local_now or datetime.now(timezone.utc).isoformat()

    try:
        raw = ai.extract_tasks(payload.prompt, list(categories), local_now)
    except AINotConfigured as e:
        raise HTTPException(503, str(e))

    try:
        items = json.loads(raw)
        if not isinstance(items, list):
            raise ValueError("model did not return a JSON array")
    except (json.JSONDecodeError, ValueError) as e:
        raise HTTPException(502, f"AI response couldn't be parsed into tasks: {e}")

    if not items:
        raise HTTPException(400, "AI didn't find any tasks in that description")

    return process_bulk_rows(items, session)


@app.get("/api/tasks/{task_id}")
def get_task(task_id: int, session: Session = Depends(get_session)) -> dict:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return serialize(task)


@app.put("/api/tasks/{task_id}")
def update_task(task_id: int, task_in: TaskUpdate, session: Session = Depends(get_session)) -> dict:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    updates = task_in.model_dump(exclude_unset=True)
    if "type" in updates:
        updates["type"] = get_or_create_category(updates["type"], session)

    was_done = task.status == TaskStatus.done
    for field, value in updates.items():
        setattr(task, field, value)

    if task.status == TaskStatus.done and not was_done:
        task.completed_at = datetime.now(timezone.utc)
        if task.recurrence:
            if not task.routine_key:
                task.routine_key = uuid.uuid4().hex
            session.add(Task(
                title=task.title,
                type=task.type,
                due_date=next_due_date(task.due_date, task.recurrence),
                priority=task.priority,
                notes=task.notes,
                folder_path=task.folder_path,
                recurrence=task.recurrence,
                routine_key=task.routine_key,
            ))

    session.add(task)
    session.commit()
    session.refresh(task)
    return serialize(task)


@app.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, session: Session = Depends(get_session)):
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    attachments = session.exec(select(Attachment).where(Attachment.task_id == task_id)).all()
    for a in attachments:
        session.delete(a)
    session.delete(task)
    session.commit()
    task_dir = UPLOADS_DIR / str(task_id)
    if task_dir.exists():
        shutil.rmtree(task_dir, ignore_errors=True)


# --- Attachments -----------------------------------------------------------

def serialize_attachment(a: Attachment) -> dict:
    return {
        "id": a.id,
        "task_id": a.task_id,
        "filename": a.filename,
        "content_type": a.content_type,
        "size": a.size,
        "uploaded_at": iso_utc(a.uploaded_at),
    }


@app.get("/api/tasks/{task_id}/attachments")
def list_attachments(task_id: int, session: Session = Depends(get_session)) -> List[dict]:
    attachments = session.exec(select(Attachment).where(Attachment.task_id == task_id)).all()
    return [serialize_attachment(a) for a in attachments]


@app.post("/api/tasks/{task_id}/attachments", status_code=201)
async def upload_attachment(
    task_id: int, file: UploadFile, session: Session = Depends(get_session)
) -> dict:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    task_dir = UPLOADS_DIR / str(task_id)
    task_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "upload").name
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    stored_path = task_dir / stored_name

    content = await file.read()
    stored_path.write_bytes(content)

    attachment = Attachment(
        task_id=task_id,
        filename=safe_name,
        stored_path=str(stored_path),
        content_type=file.content_type,
        size=len(content),
    )
    session.add(attachment)
    session.commit()
    session.refresh(attachment)
    return serialize_attachment(attachment)


@app.get("/api/attachments/{attachment_id}/download")
def download_attachment(attachment_id: int, session: Session = Depends(get_session)):
    attachment = session.get(Attachment, attachment_id)
    if not attachment or not Path(attachment.stored_path).exists():
        raise HTTPException(404, "Attachment not found")
    return FileResponse(
        attachment.stored_path,
        filename=attachment.filename,
        media_type=attachment.content_type or "application/octet-stream",
    )


@app.delete("/api/attachments/{attachment_id}", status_code=204)
def delete_attachment(attachment_id: int, session: Session = Depends(get_session)):
    attachment = session.get(Attachment, attachment_id)
    if not attachment:
        raise HTTPException(404, "Attachment not found")
    Path(attachment.stored_path).unlink(missing_ok=True)
    session.delete(attachment)
    session.commit()


# --- Routines / habit tracking ------------------------------------------------

@app.get("/api/routines")
def list_routines(session: Session = Depends(get_session)) -> List[dict]:
    tasks = session.exec(
        select(Task).where(Task.routine_key.is_not(None)).order_by(Task.due_date)
    ).all()

    groups: Dict[str, List[Task]] = {}
    for t in tasks:
        groups.setdefault(t.routine_key, []).append(t)

    result = []
    for key, items in groups.items():
        chronological = sorted(items, key=lambda t: t.due_date)

        current_streak = 0
        for t in reversed(chronological):
            if t.status == TaskStatus.pending:
                continue  # the still-open occurrence doesn't break the streak
            if t.status == TaskStatus.done:
                current_streak += 1
            else:
                break

        longest_streak = 0
        run = 0
        for t in chronological:
            if t.status == TaskStatus.done:
                run += 1
                longest_streak = max(longest_streak, run)
            elif t.status != TaskStatus.pending:
                run = 0

        done_count = sum(1 for t in chronological if t.status == TaskStatus.done)
        total = len(chronological)
        latest = chronological[-1]
        next_pending = next((t for t in reversed(chronological) if t.status == TaskStatus.pending), None)

        result.append({
            "routine_key": key,
            "title": latest.title,
            "type": latest.type,
            "recurrence": latest.recurrence,
            "current_streak": current_streak,
            "longest_streak": longest_streak,
            "completion_rate": round(done_count / total, 2) if total else 0.0,
            "total_occurrences": total,
            "next_due": iso_utc(next_pending.due_date) if next_pending else None,
            "next_task_id": next_pending.id if next_pending else None,
        })

    result.sort(key=lambda r: r["current_streak"], reverse=True)
    return result


# --- Dashboard stats ---------------------------------------------------------

@app.get("/api/stats")
def get_stats(session: Session = Depends(get_session)) -> dict:
    tasks = session.exec(select(Task).where(Task.status == TaskStatus.pending)).all()
    now = datetime.now(timezone.utc)

    overdue = 0
    due_today = 0
    by_type: dict = {}
    by_priority: dict = {p.value: 0 for p in Priority}

    for t in tasks:
        due = t.due_date if t.due_date.tzinfo else t.due_date.replace(tzinfo=timezone.utc)
        if due < now:
            overdue += 1
        elif (due - now).total_seconds() <= 86400:
            due_today += 1
        by_type[t.type] = by_type.get(t.type, 0) + 1
        by_priority[t.priority.value] += 1

    completed = session.exec(select(Task).where(Task.status == TaskStatus.done)).all()

    return {
        "total_pending": len(tasks),
        "overdue": overdue,
        "due_within_24h": due_today,
        "completed": len(completed),
        "by_type": by_type,
        "by_priority": by_priority,
    }


# --- Today briefing (weather + tasks + routines) ------------------------------

@app.get("/api/today")
def today_briefing(session: Session = Depends(get_session)) -> dict:
    now = datetime.now(timezone.utc)
    window_end = now + timedelta(hours=24)

    tasks = session.exec(select(Task).where(Task.status == TaskStatus.pending)).all()
    overdue, due_soon = [], []
    for t in tasks:
        due = t.due_date if t.due_date.tzinfo else t.due_date.replace(tzinfo=timezone.utc)
        if due < now:
            overdue.append(t)
        elif due <= window_end:
            due_soon.append(t)

    routines = list_routines(session)
    routines_today = [
        r for r in routines
        if r["next_due"] and datetime.fromisoformat(r["next_due"]) <= window_end
    ]

    location_setting = session.get(Setting, "location")
    weather, weather_error = None, None
    if location_setting and location_setting.value:
        try:
            loc = json.loads(location_setting.value)
            weather = get_weather(loc["lat"], loc["lon"])
            weather["location"] = "Your location"
        except (WeatherError, ValueError, KeyError) as e:
            weather_error = f"Couldn't fetch weather for your location: {e}"

    context_lines = []
    if weather:
        context_lines.append(
            f"Weather in {weather['location']}: {weather['condition']}, {weather['temp_c']}C "
            f"(high {weather['high_c']}C / low {weather['low_c']}C), "
            f"{weather['precip_chance']}% chance of precipitation."
        )
    if overdue:
        context_lines.append("Overdue: " + "; ".join(f"{t.title} ({t.priority.value})" for t in overdue))
    if due_soon:
        context_lines.append(
            "Due in next 24h: " + "; ".join(f"{t.title} ({t.priority.value}) at {iso_utc(t.due_date)}" for t in due_soon)
        )
    if routines_today:
        context_lines.append(
            "Routines due today: " + "; ".join(f"{r['title']} ({r['current_streak']}-day streak)" for r in routines_today)
        )
    context = "\n".join(context_lines) or "Nothing due soon, no weather configured."

    if ai.is_configured():
        try:
            recommendation = ai.daily_recommendation(context)
        except AINotConfigured as e:
            recommendation = str(e)
    else:
        parts = []
        if overdue:
            parts.append(f"You have {len(overdue)} overdue task(s) — clear those first.")
        if due_soon:
            parts.append(f"{len(due_soon)} task(s) due in the next 24 hours.")
        if routines_today:
            parts.append(
                f"{len(routines_today)} routine(s) waiting, including "
                f"{routines_today[0]['title']} ({routines_today[0]['current_streak']}-day streak)."
            )
        if weather:
            parts.append(f"Weather: {weather['condition']}, {round(weather['temp_c'])}C.")
        if not parts:
            parts.append("Nothing urgent right now — good day to get ahead on something.")
        recommendation = " ".join(parts)

    return {
        "recommendation": recommendation,
        "ai_generated": ai.is_configured(),
        "overdue": [serialize(t) for t in overdue],
        "due_soon": [serialize(t) for t in due_soon],
        "routines_today": routines_today,
        "weather": weather,
        "weather_error": weather_error,
    }


# --- Calendar sync (reserved) ------------------------------------------------
# Real sync needs Google Calendar / Microsoft Graph OAuth credentials, which
# only the user can create. Once wired up, imported events should land with
# status="review" (see TaskStatus) so nothing is auto-committed unreviewed.

@app.get("/api/calendar/status")
def calendar_status() -> dict:
    return {
        "enabled": False,
        "message": (
            "Calendar sync isn't connected yet. It needs a Google Calendar "
            "and/or Microsoft Graph OAuth app (client ID/secret) from your "
            "own Google Cloud / Azure account before it can pull events."
        ),
    }


# --- AI ----------------------------------------------------------------------

@app.get("/api/ai/status")
def ai_status() -> dict:
    if ai.is_configured():
        return {"enabled": True}
    return {
        "enabled": False,
        "message": (
            "Vertex AI isn't connected yet. Set GOOGLE_CLOUD_PROJECT "
            "(and optionally GOOGLE_CLOUD_LOCATION) and run "
            "`gcloud auth application-default login`, then restart the server."
        ),
    }


@app.post("/api/ai/chat")
def ai_chat(payload: ChatMessage, session: Session = Depends(get_session)) -> dict:
    stats = get_stats(session)
    tasks = session.exec(select(Task).where(Task.status == TaskStatus.pending)).all()
    task_lines = "\n".join(
        f"- {t.title} [{t.type}, {t.priority.value}] due {iso_utc(t.due_date)}"
        for t in tasks
    )
    context = f"Stats: {stats}\n\nTasks:\n{task_lines}"
    try:
        reply = ai.chat(payload.message, context)
    except AINotConfigured as e:
        raise HTTPException(503, str(e))
    return {"reply": reply}


@app.post("/api/tasks/{task_id}/ai-summary")
def generate_ai_summary(task_id: int, session: Session = Depends(get_session)) -> dict:
    task = session.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    paths = []
    attachments = session.exec(select(Attachment).where(Attachment.task_id == task_id)).all()
    paths.extend(Path(a.stored_path) for a in attachments)
    if task.folder_path:
        paths.extend(documents.list_folder_files(task.folder_path))

    if not paths:
        raise HTTPException(400, "No attachments or folder files to summarize")

    text = documents.collect_text(paths)
    if not text.strip():
        raise HTTPException(400, "Could not extract any readable text from the attached files")

    try:
        summary = ai.summarize_text(task.title, text)
    except AINotConfigured as e:
        raise HTTPException(503, str(e))

    task.ai_summary = summary
    task.ai_summary_updated_at = datetime.now(timezone.utc)
    session.add(task)
    session.commit()
    return {"summary": summary}


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "templates" / "index.html")
