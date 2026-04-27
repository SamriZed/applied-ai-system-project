import json
import logging
import os
import re
import shutil
from datetime import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

import streamlit as st
from pawpal_system import Owner, Pet, Task, Scheduler, Priority, TimeBlock

from pawpal_ai import PawPalAI

@st.cache_resource
def _load_ai() -> PawPalAI:
    return PawPalAI()

# Store data outside OneDrive to avoid sync-lock PermissionErrors.
_DATA_DIR = os.path.join(os.path.expanduser("~"), ".pawpal")
os.makedirs(_DATA_DIR, exist_ok=True)
APP_DATA_FILE = os.path.join(_DATA_DIR, "pawpal_accounts.json")
AI_LOG_FILE = os.path.join(_DATA_DIR, "ai_events.log")

_ai_logger = logging.getLogger("pawpal.ai")
if not _ai_logger.handlers:
    _ai_logger.setLevel(logging.INFO)
    _handler = logging.FileHandler(AI_LOG_FILE, encoding="utf-8")
    _handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    _ai_logger.addHandler(_handler)
    _ai_logger.propagate = False

# One-time migration: copy existing data from the old in-project location.
_OLD_DATA_FILE = os.path.join(os.path.dirname(__file__), "pawpal_accounts.json")
if os.path.exists(_OLD_DATA_FILE) and not os.path.exists(APP_DATA_FILE):
    try:
        shutil.copy2(_OLD_DATA_FILE, APP_DATA_FILE)
    except OSError:
        pass


def _task_to_record(task: Task) -> dict:
    return {
        "name": task.name,
        "duration": task.duration,
        "priority": task.priority.value,
        "category": task.category,
        "is_recurring": task.is_recurring,
        "frequency": task.frequency.value if task.frequency else None,
        "preferred_time_window": task.preferred_time_window,
        "must_follow_task": task.must_follow_task,
        "min_interval_after": task.min_interval_after,
        "is_completed": task.is_completed,
        "completion_date": task.completion_date.isoformat() if task.completion_date else None,
        "due_date": task.due_date.isoformat() if task.due_date else None,
    }


def _record_to_task(record: dict) -> Task:
    return Task(
        name=record["name"],
        duration=int(record["duration"]),
        priority=Priority[record["priority"]],
        category=record.get("category", "general"),
        is_recurring=record.get("is_recurring", False),
        frequency=None,
        preferred_time_window=record.get("preferred_time_window"),
        must_follow_task=record.get("must_follow_task"),
        min_interval_after=record.get("min_interval_after", 0),
        is_completed=record.get("is_completed", False),
    )


def _pet_to_record(pet: Pet) -> dict:
    return {
        "name": pet.name,
        "pet_type": pet.pet_type,
        "age": pet.age,
        "tasks": [_task_to_record(task) for task in pet.get_tasks()],
    }


def _record_to_pet(record: dict) -> Pet:
    pet = Pet(name=record["name"], pet_type=record.get("pet_type", "other"), age=int(record.get("age", 0)))
    for task_record in record.get("tasks", []):
        pet.add_task(_record_to_task(task_record))
    return pet


def load_accounts_db() -> dict:
    if not os.path.exists(APP_DATA_FILE):
        return {"accounts": {}, "active_account": None}

    try:
        with open(APP_DATA_FILE, "r", encoding="utf-8") as file_handle:
            data = json.load(file_handle)
        data.setdefault("accounts", {})
        data.setdefault("active_account", None)
        return data
    except (OSError, json.JSONDecodeError):
        return {"accounts": {}, "active_account": None}


def save_accounts_db(data: dict) -> None:
    temp_path = APP_DATA_FILE + ".tmp"
    try:
        with open(temp_path, "w", encoding="utf-8") as file_handle:
            json.dump(data, file_handle, indent=2)
        os.replace(temp_path, APP_DATA_FILE)
    except PermissionError:
        # OneDrive or Windows file locking can block atomic rename; write directly.
        try:
            os.remove(temp_path)
        except OSError:
            pass
        with open(APP_DATA_FILE, "w", encoding="utf-8") as file_handle:
            json.dump(data, file_handle, indent=2)


def build_account_record(owner: Owner) -> dict:
    return {
        "owner_name": owner.name,
        "available_time_per_day": owner.available_time_per_day,
        "pets": [_pet_to_record(pet) for pet in owner.pets],
        "selected_pet_name": st.session_state.selected_pet_name,
        "busy_windows": [
            [start_time.strftime("%H:%M"), end_time.strftime("%H:%M")]
            for start_time, end_time in st.session_state.busy_windows
        ],
        "ai_notes": st.session_state.get("ai_notes_input", ""),
    }


def save_current_account(account_name: str) -> None:
    if not account_name:
        return

    data = load_accounts_db()
    data["accounts"][account_name] = build_account_record(st.session_state.owner)
    data["active_account"] = account_name
    save_accounts_db(data)


def load_account(account_name: str) -> None:
    data = load_accounts_db()
    record = data.get("accounts", {}).get(account_name)
    if not record:
        st.session_state.owner = Owner(name=account_name, available_time_per_day=480)
        st.session_state.pet = None
        st.session_state.selected_pet_name = None
        st.session_state.busy_windows = []
        st.session_state.ai_notes_input = ""
        st.session_state.current_account_name = account_name
        return

    owner = Owner(name=record.get("owner_name", account_name), available_time_per_day=record.get("available_time_per_day", 480))
    for pet_record in record.get("pets", []):
        owner.add_pet(_record_to_pet(pet_record))

    st.session_state.owner = owner
    st.session_state.selected_pet_name = record.get("selected_pet_name")
    st.session_state.pet = next((pet for pet in owner.pets if pet.name == st.session_state.selected_pet_name), owner.pets[0] if owner.pets else None)
    st.session_state.busy_windows = [
        (_parse_time_phrase(start_text), _parse_time_phrase(end_text))
        for start_text, end_text in record.get("busy_windows", [])
        if _parse_time_phrase(start_text) and _parse_time_phrase(end_text)
    ]
    st.session_state.ai_notes_input = record.get("ai_notes", "")
    st.session_state.current_account_name = account_name


def get_account_names() -> list:
    data = load_accounts_db()
    return sorted(data.get("accounts", {}).keys())


def ensure_session_account() -> None:
    # Guard: only load from disk once per browser session. The default session-state
    # blocks above set `owner` etc. before this runs, so we can't use `owner` as the
    # sentinel — we need our own flag. Without this guard, every Streamlit rerun would
    # call load_account() and overwrite whatever the user just typed in a widget.
    if st.session_state.get("_account_loaded"):
        return

    data = load_accounts_db()
    active_account = data.get("active_account")
    if "current_account_name" not in st.session_state:
        st.session_state.current_account_name = active_account or "Jordan"

    if st.session_state.current_account_name in data.get("accounts", {}):
        load_account(st.session_state.current_account_name)
    elif active_account and active_account in data.get("accounts", {}):
        load_account(active_account)
    else:
        if "owner" not in st.session_state:
            st.session_state.owner = Owner(name=st.session_state.current_account_name, available_time_per_day=480)
        if "pet" not in st.session_state:
            st.session_state.pet = None
        if "selected_pet_name" not in st.session_state:
            st.session_state.selected_pet_name = None
        if "busy_windows" not in st.session_state:
            st.session_state.busy_windows = []
        if "ai_notes_input" not in st.session_state:
            st.session_state.ai_notes_input = ""

    st.session_state._account_loaded = True


def create_or_switch_account(account_name: str) -> None:
    if not account_name.strip():
        return

    save_current_account(st.session_state.get("current_account_name", account_name))
    load_account(account_name.strip())
    save_current_account(account_name.strip())


_COMBINABLE_KEYWORDS = {
    "walk", "walks", "walking", "stroll", "run", "jog", "hike",
    "play", "playtime", "playing", "exercise", "outdoor", "park",
    "feed", "feeding", "meal", "breakfast", "lunch", "dinner", "food", "water", "treat",
    "brush", "brushing", "groom", "grooming",
    "cuddle", "cuddles", "nap", "rest", "relax",
}

_EXCLUSIVE_KEYWORDS = {
    "vet", "veterinarian", "appointment", "checkup", "check-up",
    "bath", "bathe", "bathing", "shower", "wash",
    "nail", "clip", "clipping", "trim", "trimming",
    "medication", "medicine", "pill", "meds", "injection", "vaccine",
    "training", "train", "lesson", "class", "surgery",
}


def _classify_overlap(name1: str, name2: str) -> str:
    """Return 'combine', 'exclusive', or 'review' for a pair of overlapping task names."""
    def _kind(name: str) -> str:
        lower = name.lower()
        if any(kw in lower for kw in _EXCLUSIVE_KEYWORDS):
            return "exclusive"
        if any(kw in lower for kw in _COMBINABLE_KEYWORDS):
            return "combinable"
        return "unknown"

    k1, k2 = _kind(name1), _kind(name2)
    if k1 == "exclusive" or k2 == "exclusive":
        return "exclusive"
    if k1 == "combinable" and k2 == "combinable":
        return "combine"
    return "review"


def _save_account_if_ready() -> None:
    current_account_name = st.session_state.get("current_account_name")
    if current_account_name:
        save_current_account(current_account_name)

st.set_page_config(page_title="PawPal+", page_icon="🐾", layout="centered")

# Initialize session state
if "owner" not in st.session_state:
    st.session_state.owner = Owner(name="Jordan", available_time_per_day=480)

if "pet" not in st.session_state:
    st.session_state.pet = None

if "tasks" not in st.session_state:
    st.session_state.tasks = []

if "selected_pet_name" not in st.session_state:
    st.session_state.selected_pet_name = None

if "busy_windows" not in st.session_state:
    st.session_state.busy_windows = []

if "current_account_name" not in st.session_state:
    st.session_state.current_account_name = "Jordan"

if "ai_notes_input" not in st.session_state:
    st.session_state.ai_notes_input = ""

if "chat_messages" not in st.session_state:
    st.session_state.chat_messages = []


def infer_time_window(raw_text: str):
    normalized = re.sub(r"[^a-z0-9\s:]", " ", raw_text.lower())
    compact = normalized.replace(" ", "")
    keyword_map = {
        "breakfast": "morning",
        "break fast": "morning",
        "breakfasttime": "morning",
        "morning": "morning",
        "feed": "morning",
        "lunch": "afternoon",
        "noon": "afternoon",
        "midday": "afternoon",
        "afternoon": "afternoon",
        "dinner": "evening",
        "supper": "evening",
        "evening": "evening",
        "night": "evening",
    }

    for keyword, mapped_window in keyword_map.items():
        if keyword.replace(" ", "") in compact:
            return mapped_window

    return None


def _time_to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def _minutes_to_time(total_minutes: int) -> time:
    total_minutes = max(0, min(24 * 60 - 1, total_minutes))
    return time(hour=total_minutes // 60, minute=total_minutes % 60)


def _parse_time_phrase(phrase: str):
    match = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", phrase.strip().lower())
    if not match:
        return None

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)

    if meridiem == "pm" and hour != 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0

    return time(hour=hour % 24, minute=minute)


def extract_day_window_from_notes(notes: str):
    """Return (day_start, morning_end) parsed from notes, either value may be None.
    day_start  — from wake-up language ("wake up at 7")
    morning_end — from deadline language ("complete by 8:30"), used to cap the
                  morning free block so tasks aren't scheduled past that time.
    Day-end is always 9 PM so afternoon free slots are never hidden."""
    normalized_notes = notes.lower()
    start_match = re.search(
        r"(?:wake(?:\s+up)?|i\s+wake\s+up|get\s+up|start|begin).*?(?:at|around|@)?\s*([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)",
        normalized_notes,
    )
    end_match = re.search(
        r"(?:finish|done|complete|wrap\s+up|be\s+done|should\s+finish|need\s+to\s+finish"
        r"|want\s+to\s+finish|tasks?\s+by|done\s+by).*?(?:by|before|until)\s*"
        r"([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)",
        normalized_notes,
    )
    day_start = _parse_time_phrase(start_match.group(1)) if start_match else None
    morning_end = _parse_time_phrase(end_match.group(1)) if end_match else None
    if not day_start and not morning_end:
        return None
    return day_start, morning_end


ensure_session_account()


def build_free_timeblocks(busy_windows, day_start=None, day_end=None):
    day_start = day_start or time(9, 0)
    day_end = day_end or time(21, 0)
    day_start_minutes = _time_to_minutes(day_start)
    day_end_minutes = _time_to_minutes(day_end)

    clipped_busy_windows = []
    for window_start, window_end in busy_windows:
        start_minutes = max(day_start_minutes, _time_to_minutes(window_start))
        end_minutes = min(day_end_minutes, _time_to_minutes(window_end))
        if end_minutes > start_minutes:
            clipped_busy_windows.append((start_minutes, end_minutes))

    clipped_busy_windows.sort(key=lambda window: window[0])

    merged_busy_windows = []
    for window_start_minutes, window_end_minutes in clipped_busy_windows:
        if not merged_busy_windows or window_start_minutes > merged_busy_windows[-1][1]:
            merged_busy_windows.append([window_start_minutes, window_end_minutes])
        else:
            merged_busy_windows[-1][1] = max(merged_busy_windows[-1][1], window_end_minutes)

    free_blocks = []
    cursor = day_start_minutes
    for window_start_minutes, window_end_minutes in merged_busy_windows:
        if window_start_minutes > cursor:
            free_blocks.append(
                (time(hour=cursor // 60, minute=cursor % 60), time(hour=window_start_minutes // 60, minute=window_start_minutes % 60))
            )
        cursor = max(cursor, window_end_minutes)

    if cursor < day_end_minutes:
        free_blocks.append(
            (time(hour=cursor // 60, minute=cursor % 60), time(hour=day_end_minutes // 60, minute=day_end_minutes % 60))
        )

    return free_blocks


def apply_busy_windows_to_owner(owner):
    parsed = extract_day_window_from_notes(st.session_state.get("ai_notes_input", ""))
    day_start = time(9, 0)
    day_end = time(21, 0)
    extra_busy: list = []

    if parsed:
        day_start_from_notes, morning_end = parsed
        if day_start_from_notes:
            day_start = day_start_from_notes
        if morning_end:
            # Cap the morning free block at morning_end by inserting a busy window
            # from morning_end to the start of the first explicit busy window
            # (or to day_end if there are none). This preserves afternoon free slots.
            if st.session_state.busy_windows:
                earliest_busy_start = min(w[0] for w in st.session_state.busy_windows)
                if morning_end < earliest_busy_start:
                    extra_busy.append((morning_end, earliest_busy_start))
            else:
                extra_busy.append((morning_end, day_end))

    owner.preferred_timeblocks = [
        TimeBlock(start_time=s, end_time=e)
        for s, e in build_free_timeblocks(
            st.session_state.busy_windows + extra_busy,
            day_start=day_start,
            day_end=day_end,
        )
    ]


def _format_busy_windows_for_prompt():
    if not st.session_state.busy_windows:
        return "None"

    return ", ".join(
        f"{start_time.strftime('%I:%M %p')} to {end_time.strftime('%I:%M %p')}"
        for start_time, end_time in st.session_state.busy_windows
    )


def _safe_json_from_text(text: str):
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    return json.loads(text)


def _log_ai_event(event_type: str, payload: dict) -> None:
    try:
        _ai_logger.info("%s | %s", event_type, json.dumps(payload, ensure_ascii=True))
    except (TypeError, ValueError, OSError):
        # Logging should never break scheduling.
        pass


def _normalize_hint_confidence(value) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        numeric = 0.5
    return max(0.0, min(1.0, numeric))


def build_local_ai_plan(tasks, busy_notes):
    task_hints = []
    for task_item in tasks:
        confidence = 0.4
        if task_item.preferred_time_window:
            inferred_window = task_item.preferred_time_window
            reason = "Used existing preferred time set on the task."
            confidence = 0.95
        else:
            inferred_window = infer_time_window(task_item.name)
            reason = f"Local AI inferred '{inferred_window or 'anytime'}' from the task name and context."
            if inferred_window:
                confidence = 0.9

        if not inferred_window:
            lower_name = task_item.name.lower()
            if any(word in lower_name for word in ["feed", "food", "breakfast", "morning"]):
                inferred_window = "morning"
                confidence = 0.75
            elif any(word in lower_name for word in ["walk", "play", "lunch", "midday"]):
                inferred_window = "afternoon"
                confidence = 0.7
            elif any(word in lower_name for word in ["dinner", "evening", "night"]):
                inferred_window = "evening"
                confidence = 0.7

        task_hints.append(
            {
                "task_name": task_item.name,
                "preferred_time_window": inferred_window,
                "reason": reason,
                "confidence_score": round(confidence, 2),
            }
        )

    plan = {
        "schedule_advice": f"Plan around busy windows: {busy_notes}.",
        "task_hints": task_hints,
    }
    _log_ai_event(
        "local_plan_generated",
        {
            "task_count": len(tasks),
            "hint_count": len(task_hints),
            "avg_confidence": round(sum(h["confidence_score"] for h in task_hints) / len(task_hints), 3) if task_hints else None,
        },
    )
    return plan


def get_ai_schedule_plan(owner, pet, tasks, busy_notes, user_notes=""):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return build_local_ai_plan(tasks, busy_notes), "Local fallback (no OPENAI_API_KEY set)"

    prompt = {
        "owner": {
            "name": owner.name,
            "available_time_per_day": owner.available_time_per_day,
        },
        "pet": {
            "name": pet.name,
            "type": pet.pet_type,
        },
        "busy_windows": busy_notes,
        "user_notes": user_notes,
        "tasks": [
            {"name": task.name, "duration": task.duration, "priority": task.priority.value, "preferred_time_window": task.preferred_time_window}
            for task in tasks
        ],
        "instructions": [
            "Return strict JSON only.",
            "For each task, infer the best preferred_time_window when possible.",
            "Use morning/afternoon/evening/anytime.",
            "Give short reasons for each task hint.",
            "Include confidence_score from 0.0 to 1.0 for each task hint.",
            "Include a concise schedule_advice string.",
        ],
    }

    body = json.dumps(
        {
            "model": "gpt-4o-mini",
            "messages": [
                {
                    "role": "system",
                    "content": "You are a pet-care scheduling assistant that returns only valid JSON.",
                },
                {
                    "role": "user",
                    "content": json.dumps(prompt),
                },
            ],
            "temperature": 0.2,
        }
    ).encode("utf-8")

    request = Request(
        "https://api.openai.com/v1/chat/completions",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        plan_payload = _safe_json_from_text(content)
        if not isinstance(plan_payload.get("task_hints"), list) or not plan_payload.get("task_hints"):
            fallback_payload = build_local_ai_plan(tasks, busy_notes)
            if plan_payload.get("schedule_advice"):
                fallback_payload["schedule_advice"] = plan_payload["schedule_advice"]
            plan_payload = fallback_payload
        for hint in plan_payload.get("task_hints", []):
            hint["confidence_score"] = _normalize_hint_confidence(hint.get("confidence_score", 0.8))
        _log_ai_event(
            "openai_plan_generated",
            {
                "owner": owner.name,
                "pet": pet.name,
                "task_count": len(tasks),
                "hint_count": len(plan_payload.get("task_hints", [])),
            },
        )
        return plan_payload, "OpenAI GPT-4o mini"
    except (HTTPError, URLError, KeyError, IndexError, ValueError, json.JSONDecodeError) as err:
        _log_ai_event("openai_plan_failed", {"error": str(err), "task_count": len(tasks)})
        return build_local_ai_plan(tasks, busy_notes), "Local fallback (AI request failed)"


def build_chat_context() -> str:
    lines = []
    owner = st.session_state.get("owner")
    if owner:
        lines.append(f"Owner: {owner.name}, available time per day: {owner.available_time_per_day} minutes")

    pets = owner.pets if owner else []
    if pets:
        for pet in pets:
            tasks = pet.get_tasks()
            task_desc = ", ".join(
                f"{t.name} ({t.duration} min, {t.priority.value}, {t.preferred_time_window or 'anytime'})"
                for t in tasks
            ) or "none"
            lines.append(f"Pet: {pet.name} ({pet.pet_type}) — tasks: {task_desc}")
    else:
        lines.append("No pets added yet.")

    busy = st.session_state.get("busy_windows", [])
    if busy:
        busy_str = ", ".join(
            f"{s.strftime('%I:%M %p')}–{e.strftime('%I:%M %p')}" for s, e in busy
        )
        lines.append(f"Busy windows: {busy_str}")
    else:
        lines.append("Busy windows: none")

    notes = st.session_state.get("ai_notes_input", "").strip()
    if notes and notes != "Example: I wake up at 7:00 AM and need to finish tasks by 8:30 AM.":
        lines.append(f"Owner notes: {notes}")

    return "\n".join(lines)



_SCHEDULE_KEYWORDS = {"schedule", "task", "tasks", "when", "time", "busy", "available", "plan", "today"}


def pawpal_ai_respond(user_message: str, chat_history: list) -> str:
    ai = _load_ai()
    answer, score = ai.respond(user_message)

    # Personalize placeholders with the current pet's info
    pet = st.session_state.get("pet")
    pet_name = pet.name if pet else "your pet"
    pet_type = pet.pet_type if pet else "pet"
    answer = answer.replace("{pet_name}", pet_name).replace("{pet_type}", pet_type)

    # If asking about their specific schedule, append the live context
    words = set(user_message.lower().split())
    if words & _SCHEDULE_KEYWORDS:
        context = build_chat_context()
        answer += f"\n\n**Your current profile:**\n{context}"

    return answer


def get_chatbot_response(user_message: str, chat_history: list) -> str:
    return pawpal_ai_respond(user_message, chat_history)


def apply_ai_hints_to_tasks(tasks, plan_payload):
    hints = {hint.get("task_name"): hint for hint in plan_payload.get("task_hints", [])}
    for task in tasks:
        hint = hints.get(task.name)
        if not hint:
            continue

        inferred_window = hint.get("preferred_time_window")
        if inferred_window in {"morning", "afternoon", "evening"}:
            task.preferred_time_window = inferred_window

st.title("🐾 PawPal+")

st.markdown("### Account")
saved_accounts = get_account_names()
account_options = saved_accounts if saved_accounts else [st.session_state.current_account_name]
selected_account = st.selectbox(
    "Saved accounts",
    options=account_options,
    index=account_options.index(st.session_state.current_account_name) if st.session_state.current_account_name in account_options else 0,
    key="account_selector_input",
)
new_account_name = st.text_input("New account name", value=st.session_state.current_account_name, key="new_account_name_input")
account_create_col, account_load_col = st.columns(2)
with account_create_col:
    if st.button("Create account"):
        create_or_switch_account(new_account_name)
        st.success(f"Created and loaded '{new_account_name}'.")
with account_load_col:
    if st.button("Load account"):
        save_current_account(st.session_state.current_account_name)
        load_account(selected_account)
        st.success(f"Loaded '{selected_account}'.")

st.caption(f"Active account: {st.session_state.current_account_name}")

st.markdown(
    """
### Welcome to PawPal+

Plan your pet's day in minutes.

Add your pet, list care tasks, share your availability, and let PawPal build a cozy routine that fits your real schedule.
"""
)

with st.expander("How PawPal Helps", expanded=False):
    st.markdown(
        """
- Suggests morning/afternoon/evening timing from task names
- Uses your busy windows and notes to avoid blocked times
- Builds a practical schedule and explains why each task was placed there
"""
    )

st.divider()

st.subheader("Quick Demo Inputs (UI only)")

# Owner section
owner_name = st.text_input("Owner name", value=st.session_state.owner.name, key="owner_name_input")
if owner_name != st.session_state.owner.name:
    st.session_state.owner.name = owner_name
    _save_account_if_ready()

# Available time input
available_time = st.number_input(
    "Available time per day (minutes)", 
    value=int(st.session_state.owner.available_time_per_day),
    min_value=30,
    max_value=1440,
    key="available_time_input"
)
if available_time != st.session_state.owner.available_time_per_day:
    st.session_state.owner.available_time_per_day = available_time
    _save_account_if_ready()

# Pet section
st.subheader("Pet Information")

# If pets already exist, let user switch current pet.
if st.session_state.owner.pets:
    pet_names = [p.name for p in st.session_state.owner.pets]

    if st.session_state.selected_pet_name not in pet_names:
        st.session_state.selected_pet_name = pet_names[0]

    selected_name = st.selectbox(
        "Select current pet",
        pet_names,
        index=pet_names.index(st.session_state.selected_pet_name),
        key="pet_selector_input"
    )
    st.session_state.selected_pet_name = selected_name
    st.session_state.pet = next((p for p in st.session_state.owner.pets if p.name == selected_name), None)

col_pet1, col_pet2 = st.columns(2)
with col_pet1:
    pet_name = st.text_input("Pet name", value=st.session_state.pet.name if st.session_state.pet else "Mochi", key="pet_name_input")
with col_pet2:
    current_species = st.session_state.pet.pet_type if st.session_state.pet else "dog"
    species_options = ["dog", "cat", "other"]
    species = st.selectbox("Species", species_options, index=species_options.index(current_species) if current_species in species_options else 0, key="species_input")

btn_col1, btn_col2 = st.columns(2)
with btn_col1:
    if st.button("Create/Update Pet"):
        clean_name = pet_name.strip()
        if not clean_name:
            st.error("❌ Pet name cannot be empty.")
        else:
            existing_pet = next((p for p in st.session_state.owner.pets if p.name == clean_name), None)
            if existing_pet:
                existing_pet.pet_type = species
                st.session_state.pet = existing_pet
                st.session_state.selected_pet_name = existing_pet.name
                st.success(f"✅ Pet '{clean_name}' updated.")
            else:
                new_pet = Pet(name=clean_name, pet_type=species, age=0)
                st.session_state.owner.add_pet(new_pet)
                st.session_state.pet = new_pet
                st.session_state.selected_pet_name = new_pet.name
                st.success(f"✨ Pet '{clean_name}' added to {st.session_state.owner.name}'s care!")
            _save_account_if_ready()

with btn_col2:
    if st.session_state.pet and st.button("Remove current pet", type="secondary"):
        pet_to_remove = st.session_state.pet.name
        st.session_state.owner.remove_pet(pet_to_remove)
        remaining = st.session_state.owner.pets
        st.session_state.pet = remaining[0] if remaining else None
        st.session_state.selected_pet_name = remaining[0].name if remaining else None
        _save_account_if_ready()
        st.success(f"Removed '{pet_to_remove}'.")
        st.rerun()

if st.session_state.pet:
    st.info(f"📍 Current pet: **{st.session_state.pet.name}** ({st.session_state.pet.pet_type})")

if st.session_state.owner.pets:
    st.caption(f"Pets in profile: {', '.join([p.name for p in st.session_state.owner.pets])}")

st.markdown("### Tasks")
st.caption("Add tasks for your pet. These will be scheduled based on priority and duration.")

col1, col2, col3 = st.columns(3)
with col1:
    care_task_name = st.text_input("Task title", value="Morning walk", key="task_title_input")
with col2:
    duration = st.number_input("Duration (minutes)", min_value=1, max_value=240, value=20, key="duration_input")
with col3:
    priority = st.selectbox("Priority", ["low", "medium", "high"], index=2, key="priority_input")

inferred_time_window = infer_time_window(care_task_name)
if inferred_time_window:
    st.caption(f"AI detected a {inferred_time_window} preference from the task name.")

st.markdown("### Availability / Busy Time")
has_busy_time = st.checkbox("I have work or a busy window to block out", value=bool(st.session_state.busy_windows), key="busy_toggle_input")

if has_busy_time:
    busy_col1, busy_col2 = st.columns(2)
    with busy_col1:
        busy_start = st.time_input("Busy starts", value=time(9, 0), key="busy_start_input")
    with busy_col2:
        busy_end = st.time_input("Busy ends", value=time(17, 0), key="busy_end_input")

    if st.button("Add busy window"):
        if busy_end <= busy_start:
            st.error("Busy end time must be after the start time.")
        else:
            st.session_state.busy_windows.append((busy_start, busy_end))
            st.success(f"Added busy window: {busy_start.strftime('%I:%M %p')} - {busy_end.strftime('%I:%M %p')}")
            _save_account_if_ready()

    if st.session_state.busy_windows:
        st.caption("Current busy windows:")
        for index, (busy_start_time, busy_end_time) in enumerate(st.session_state.busy_windows, start=1):
            st.write(f"{index}. {busy_start_time.strftime('%I:%M %p')} - {busy_end_time.strftime('%I:%M %p')}")

        if st.button("Clear busy windows"):
            st.session_state.busy_windows = []
            st.success("Busy windows cleared.")
            _save_account_if_ready()

st.markdown("### AI Context")
ai_notes = st.text_area(
    "Tell the AI anything that should affect the schedule",
    value="Example: I wake up at 7:00 AM and need to finish tasks by 8:30 AM.",
    height=90,
    key="ai_notes_input",
)
_save_account_if_ready()

if st.button("Add task"):
    if not st.session_state.pet:
        st.error("❌ Please create a pet first!")
    else:
        # UI collects data → Create Task object
        priority_enum = Priority.HIGH if priority == "high" else Priority.MEDIUM if priority == "medium" else Priority.LOW
        new_task = Task(
            name=care_task_name,
            duration=int(duration),
            priority=priority_enum,
            category="general",
            preferred_time_window=inferred_time_window
        )
        
        # Call Pet.add_task() - THE KEY METHOD HANDLING TASK DATA
        st.session_state.pet.add_task(new_task)

        st.success(f"✅ Task '{care_task_name}' added to {st.session_state.pet.name}!")
        _save_account_if_ready()


if "editing_task" not in st.session_state:
    st.session_state.editing_task = None

# Use Scheduler to sort and check conflicts
current_pet_tasks = st.session_state.pet.get_tasks() if st.session_state.pet else []
if current_pet_tasks:
    scheduler = Scheduler()
    sorted_tasks = scheduler.sort_by_time(current_pet_tasks)
    conflict_summary = scheduler.get_conflict_summary(current_pet_tasks)
    if conflict_summary and "No conflicts" not in conflict_summary:
        st.warning(conflict_summary)
    else:
        st.success("No scheduling conflicts detected. All tasks are ready to be scheduled!")

    st.markdown(f"### 📝 Task List ({len(sorted_tasks)})")
    for task in sorted_tasks:
        is_editing = st.session_state.editing_task == task.name
        hdr_cols = st.columns([3, 1, 1, 1, 1, 1])
        with hdr_cols[0]:
            st.write(f"**{task.name}**")
        with hdr_cols[1]:
            st.write(f"{task.duration} min")
        with hdr_cols[2]:
            st.write(task.priority.value.title())
        with hdr_cols[3]:
            st.write(task.preferred_time_window.title() if task.preferred_time_window else "—")
        with hdr_cols[4]:
            if st.button("✏️", key=f"edit_btn_{task.name}", help="Edit task"):
                st.session_state.editing_task = None if is_editing else task.name
                st.rerun()
        with hdr_cols[5]:
            if st.button("🗑️", key=f"del_btn_{task.name}", help="Delete task"):
                if st.session_state.editing_task == task.name:
                    st.session_state.editing_task = None
                st.session_state.pet.remove_task(task.name)
                _save_account_if_ready()
                st.rerun()

        if is_editing:
            with st.container(border=True):
                e_col1, e_col2, e_col3 = st.columns(3)
                with e_col1:
                    new_name = st.text_input("Title", value=task.name, key=f"e_name_{task.name}")
                with e_col2:
                    new_dur = st.number_input("Duration (min)", min_value=1, max_value=240, value=task.duration, key=f"e_dur_{task.name}")
                with e_col3:
                    pri_opts = ["low", "medium", "high"]
                    new_pri = st.selectbox("Priority", pri_opts,
                        index=pri_opts.index(task.priority.value.lower()),
                        key=f"e_pri_{task.name}")
                save_col, cancel_col = st.columns(2)
                with save_col:
                    if st.button("Save changes", key=f"save_{task.name}"):
                        task.name = new_name.strip() or task.name
                        task.duration = int(new_dur)
                        task.priority = Priority.HIGH if new_pri == "high" else Priority.MEDIUM if new_pri == "medium" else Priority.LOW
                        task.preferred_time_window = infer_time_window(task.name)
                        st.session_state.editing_task = None
                        _save_account_if_ready()
                        st.rerun()
                with cancel_col:
                    if st.button("Cancel", key=f"cancel_{task.name}"):
                        st.session_state.editing_task = None
                        st.rerun()
else:
    st.info("No tasks yet. Add one above.")

st.divider()

st.subheader("Build Schedule")
st.caption("This button will generate a schedule based on your tasks and constraints.")

if st.button("Generate schedule"):
    if not st.session_state.pet:
        st.error("❌ Please create a pet first!")
    elif not st.session_state.pet.get_tasks():
        st.warning("⚠️ Please add at least one task!")
    else:
        apply_busy_windows_to_owner(st.session_state.owner)

        schedule_ai_plan, ai_provider = get_ai_schedule_plan(
            st.session_state.owner,
            st.session_state.pet,
            st.session_state.pet.get_tasks(),
            _format_busy_windows_for_prompt(),
            ai_notes,
        )
        apply_ai_hints_to_tasks(st.session_state.pet.get_tasks(), schedule_ai_plan)

        # Create scheduler and generate schedule
        scheduler = Scheduler()
        schedule = scheduler.optimize(st.session_state.owner, st.session_state.pet, st.session_state.pet.get_tasks())
        
        st.success("✅ Schedule generated!")

        unscheduled_high = [t for t in schedule.unscheduled_tasks if t.priority == Priority.HIGH]
        if unscheduled_high:
            names = ", ".join(t.name for t in unscheduled_high)
            st.error(f"⚠️ High-priority task(s) could not be scheduled (no matching time slot available): {names}")

        # Display schedule summary
        summary = schedule.get_schedule_summary()
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Available Time", f"{int(summary['total_available_minutes'])} min")
        with col2:
            st.metric("Scheduled Time", f"{int(summary['total_scheduled_minutes'])} min")
        with col3:
            st.metric("Utilization", f"{summary['utilization_percentage']}%")
        with col4:
            st.metric("Tasks Scheduled", f"{summary['scheduled_tasks_count']}/{summary['scheduled_tasks_count'] + summary['unscheduled_tasks_count']}")
        
        # Display detailed explanation
        st.subheader("Schedule Details")
        st.text(schedule.explain_schedule())

        # Cross-pet conflict detection with smart suggestions
        other_pets = [p for p in st.session_state.owner.pets if p.name != st.session_state.pet.name and p.get_tasks()]
        if other_pets:
            pet_schedules = {st.session_state.pet.name: schedule}
            for other_pet in other_pets:
                pet_schedules[other_pet.name] = Scheduler().optimize(
                    st.session_state.owner, other_pet, other_pet.get_tasks()
                )

            overlaps = Scheduler().get_cross_pet_conflicts(pet_schedules)
            st.subheader("Cross-Pet Conflicts")
            if not overlaps:
                st.success("✅ No time conflicts between pets.")
            else:
                fmt = lambda t: t.strftime("%I:%M %p").lstrip("0")
                n_exclusive = sum(1 for ov in overlaps if _classify_overlap(ov["task1"].name, ov["task2"].name) == "exclusive")
                n_combine = sum(1 for ov in overlaps if _classify_overlap(ov["task1"].name, ov["task2"].name) == "combine")
                st.warning(f"{len(overlaps)} overlap(s) found — {n_combine} can be combined, {n_exclusive} need to be done one at a time.")
                for ov in overlaps:
                    kind = _classify_overlap(ov["task1"].name, ov["task2"].name)
                    t1, t2 = ov["task1"].name, ov["task2"].name
                    p1, p2 = ov["pet1"], ov["pet2"]
                    window = f"{fmt(ov['start1'])}–{fmt(ov['end1'])} / {fmt(ov['start2'])}–{fmt(ov['end2'])}"
                    if kind == "combine":
                        st.info(f"💡 **Do together:** '{t1}' ({p1}) and '{t2}' ({p2}) overlap at {window} — these can be done simultaneously.")
                    elif kind == "exclusive":
                        # Use whichever task starts first as the anchor
                        if ov["start1"] <= ov["start2"]:
                            first_pet, first_task = p1, t1
                            second_pet, second_task = p2, t2
                            anchor_start = ov["start1"]
                            first_dur = ov["task1"].duration
                            second_dur = ov["task2"].duration
                        else:
                            first_pet, first_task = p2, t2
                            second_pet, second_task = p1, t1
                            anchor_start = ov["start2"]
                            first_dur = ov["task2"].duration
                            second_dur = ov["task1"].duration
                        gap_end_min = _time_to_minutes(anchor_start) + first_dur + second_dur
                        if gap_end_min <= 21 * 60:
                            mid = fmt(_minutes_to_time(_time_to_minutes(anchor_start) + first_dur))
                            end = fmt(_minutes_to_time(gap_end_min))
                            st.warning(
                                f"⚠️ **Do one at a time:** '{first_task}' ({first_pet}) and '{second_task}' ({second_pet}) "
                                f"can't be done simultaneously — but you have enough time to do them back-to-back. "
                                f"Suggestion: {first_pet} first ({fmt(anchor_start)}–{mid}), then {second_pet} ({mid}–{end})."
                            )
                        else:
                            st.error(f"⛔ **Must reschedule:** '{t1}' ({p1}) and '{t2}' ({p2}) conflict at {window} — this requires your full attention for one pet at a time and there is no room to fit both.")
                    else:
                        st.warning(f"🔍 **Review:** '{t1}' ({p1}) and '{t2}' ({p2}) overlap at {window} — check whether these can be done at the same time.")

        st.subheader("AI Guidance")
        st.caption(f"AI provider: {ai_provider}")
        st.write(schedule_ai_plan.get("schedule_advice", "No AI advice available."))
        if schedule_ai_plan.get("task_hints"):
            confidence_values = [
                _normalize_hint_confidence(hint.get("confidence_score", 0.5))
                for hint in schedule_ai_plan["task_hints"]
            ]
            if confidence_values:
                avg_confidence = sum(confidence_values) / len(confidence_values)
                st.caption(f"Average AI confidence: {avg_confidence:.2f}")
            st.table(
                [
                    {
                        "Task": hint.get("task_name", ""),
                        "Preferred Time": (hint.get("preferred_time_window") or "anytime").title(),
                        "Confidence": f"{_normalize_hint_confidence(hint.get('confidence_score', 0.5)):.2f}",
                        "Reason": hint.get("reason", ""),
                    }
                    for hint in schedule_ai_plan["task_hints"]
                ]
            )
        else:
            st.info("No AI task hints were returned for this run, so confidence scores are unavailable.")

# ── Chatbot sidebar ────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("🐾 PawPal Assistant")

    st.caption("Ask about pet care, scheduling, or anything else!")

    # Render existing chat history
    for msg in st.session_state.chat_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_input = st.chat_input("Ask PawPal a question…")
    if user_input:
        with st.spinner("Thinking…"):
            reply = get_chatbot_response(user_input, st.session_state.chat_messages)
        st.session_state.chat_messages.append({"role": "user", "content": user_input})
        st.session_state.chat_messages.append({"role": "assistant", "content": reply})
        st.rerun()

    if st.session_state.chat_messages:
        if st.button("Clear chat", key="clear_chat_btn"):
            st.session_state.chat_messages = []
            st.rerun()
