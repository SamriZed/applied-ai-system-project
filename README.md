## Original Project Baseline

This project started from **ai110-module2show-pawpal-starter**. The original goal was to provide a foundational pet-care planner where users could enter owner/pet details, add care tasks with duration and priority, and generate a daily schedule using rule-based logic. Before AI and additional enhancements, it focused on core planning and explanation features rather than intelligent inference, adaptive scheduling from natural-language notes, or persistent account workflows.

## Title and Summary

### PawPal+ Smart Pet Care Planner

PawPal+ is an AI-assisted pet care scheduling app that helps owners organize feeding, walking, and care tasks based on priorities, available time, and real-world constraints like work or busy windows. It matters because it turns overwhelming daily pet responsibilities into a clear, personalized plan that is easier to follow consistently, helping pets receive reliable care even when owners have packed schedules.

## Architecture Overview

PawPal+ is organized into four layers that each play a distinct role in turning user input into a personalized pet care schedule and conversational advice.

**Input Layer** — The owner provides pet details, care tasks (name, duration, priority), busy windows, and free-text notes through the Streamlit UI. A natural-language parser reads phrases like "I wake up at 7 AM" or "done by 8:30" from the notes to set the day's start time and morning deadline automatically.

**Scheduling Engine (`pawpal_system.py`)** — Tasks are sorted by time window (morning → afternoon → evening), then priority, then duration. Free time blocks are calculated by subtracting busy windows from the day. The optimizer fits tasks into those blocks and enforces the owner's daily time cap. A cross-pet conflict detector then checks overlapping assignments across all pets and classifies each conflict as combinable (e.g. joint walks), exclusive (e.g. vet visits), or needs review.

**AI Components** — Two separate AI systems run in parallel:
- *Schedule AI Planner*: calls OpenAI GPT-4o mini (with a local rule-based fallback) to infer the best time window for each task and return scheduling advice.
- *PawPal Chatbot (`pawpal_ai.py`)*: a self-contained retrieval model trained on 65 pet care Q&A pairs. At startup it fits a TF-IDF vectorizer over the training questions. Each user message is vectorized and matched to the closest training question using cosine similarity. The best answer is then personalized with the pet's real name, type, and live schedule context from session state.

**Evaluation** — The schedule view shows a utilization percentage (scheduled minutes ÷ available minutes) as an automated quality metric. High-priority tasks that could not be scheduled trigger a visible warning. The owner serves as the human evaluator, reviewing and adjusting the output. A `pytest` suite in the `tests/` folder covers the core scheduling logic.

```mermaid
flowchart TD
    User(["👤 Owner / User"])

    subgraph INPUT ["INPUT LAYER"]
        A["Pet & Task Data\n(name, duration, priority)"]
        B["Availability\n(busy windows, notes)"]
        C["Chat Message"]
    end

    subgraph SCHEDULE ["⚙️ SCHEDULING ENGINE — pawpal_system.py"]
        D["Task Prioritizer\n(time window → priority → duration)"]
        E["TimeBlock Builder\n(free slots from busy windows)"]
        F["Schedule Optimizer\n(fit tasks into blocks)"]
        G["Cross-Pet Conflict Detector\n(overlap detection)"]
    end

    subgraph AIPLAN ["🧠 SCHEDULE AI PLANNER — app.py"]
        H{"OpenAI key\nset?"}
        I["GPT-4o mini\n(infers time windows)"]
        J["Local Rule-based\nFallback AI"]
        K["Task Hint Applier\n(updates preferred_time_window)"]
    end

    subgraph CHATBOT ["💬 PAWPAL CHATBOT — pawpal_ai.py"]
        L["TF-IDF Vectorizer\n(trained on 65 Q&A pairs)"]
        M["Cosine Similarity\nRetriever"]
        N["Response Personalizer\n(fills pet name · type · live context)"]
    end

    subgraph OUTPUT ["OUTPUT LAYER"]
        O["Daily Schedule\n(task → time slot)"]
        P["Conflict Warnings\n(combine / reschedule / review)"]
        Q["Chat Response"]
    end

    subgraph EVAL ["✅ EVALUATION & TESTING"]
        R["Utilization % Metric\n(scheduled ÷ available time)"]
        S["Human Review\n(owner reads & adjusts)"]
        T["pytest Suite\n(tests/ folder)"]
    end

    DB[("💾 ~/.pawpal/\npawpal_accounts.json")]

    User --> A & B & C
    A --> D & H
    B --> E
    D & E --> F
    F --> G
    G --> O & P
    H -->|yes| I
    H -->|no| J
    I & J --> K
    K --> D
    C --> L --> M --> N --> Q
    O --> R
    O & P --> S
    Q --> User
    S --> User
    A <-->|load / save| DB
    T -. tests .-> F & G
```

---



## Setup Instructions

Follow these steps to run PawPal+ on your machine.

### Prerequisites
- Python 3.10 or higher
- pip (comes with Python)

### 1. Download the project
Clone or download the repository and open a terminal in the project folder:
```bash
cd ai110-module2show-pawpal-starter
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```
This installs Streamlit and scikit-learn (used by the built-in AI chatbot). No other setup is required for the chatbot — it runs entirely on your machine.

### 3. Run the app
```bash
streamlit run app.py
```
The app will open automatically in your browser at `http://localhost:8501`.

### 4. (Optional) Enable the AI Schedule Planner
The chatbot works out of the box with no API key. If you also want the schedule generation step to use OpenAI GPT-4o mini for smarter time-window suggestions, set your OpenAI API key before running:
```bash
# Windows
set OPENAI_API_KEY=sk-...

# Mac / Linux
export OPENAI_API_KEY=sk-...
```
Without the key the app falls back to a built-in local planner automatically — no errors.

### 5. Using the app
1. Enter an owner name and create an account
2. Add a pet (name and species)
3. Add care tasks with duration and priority
4. Set any busy windows (e.g. work hours)
5. Optionally add a note like *"I wake up at 7 AM and need to finish tasks by 8:30 AM"*
6. Click **Generate schedule** to see the daily plan
7. Use the **PawPal Assistant** sidebar to ask pet care questions at any time

### 6. Run the tests
```bash
pytest tests/
```

---


## Sample Interactions

### Example 1 — Schedule Generation with Busy Window and Morning Deadline

**Input:**
- Owner: Jordan, available time: 90 minutes/day
- Pet: Mochi (dog)
- Tasks: Morning Walk (20 min, High), Breakfast (10 min, High), Playtime (30 min, Medium), Grooming (25 min, Low)
- Busy window: 9:00 AM – 5:00 PM
- AI context note: *"I wake up at 7 AM and need to finish tasks by 8:30 AM."*

**AI Output — Generated Schedule:**
```
07:00 AM – 07:20 AM   Morning Walk       (High priority, morning)
07:20 AM – 07:30 AM   Breakfast          (High priority, morning)
07:30 AM – 08:00 AM   Playtime           (Medium priority, morning)

Unscheduled: Grooming — no available slot within the 90-minute daily cap.
⚠️ Utilization: 60 min / 90 min available (66.7%)
```

**Why it works:** The parser reads the note, sets day start to 7:00 AM and caps the morning free block at 8:30 AM. Tasks are ordered by priority within that window. Grooming is skipped because the daily cap is reached.

---

### Example 2 — Cross-Pet Conflict Detection with Suggestions

**Input:**
- Pet 1: Mochi (dog) — Morning Walk 7:00–7:20 AM
- Pet 2: Luna (cat) — Morning Feeding 7:00–7:10 AM, Grooming 7:10–7:30 AM

**AI Output — Conflict Report:**
```
2 overlap(s) found — 1 can be combined, 1 needs rescheduling.

💡 Do together: 'Morning Walk' (Mochi) and 'Morning Feeding' (Luna)
   overlap at 7:00–7:10 AM — these can be done simultaneously.

⛔ Must reschedule: 'Morning Walk' (Mochi) and 'Grooming' (Luna)
   conflict at 7:10–7:20 AM — this requires your full attention for one pet at a time.
```

**Why it works:** The conflict detector checks actual task end times (not block boundaries) across all pets. Keyword classification identifies "walk" and "feeding" as combinable activities, while "grooming" is flagged as exclusive.

---

### Example 3 — PawPal Chatbot Q&A

**User asks:** *"How often should I walk my dog?"*

**PawPal Assistant responds:**
> Aim for at least 2 walks a day for Mochi — morning and evening works well for most dogs. Mid-day breaks are a bonus. Puppies need shorter, more frequent outings to reinforce toilet training.

---

**User asks:** *"What tasks are scheduled for today?"*

**PawPal Assistant responds:**
> Aim for at least 2 walks a day for Mochi — morning and evening works well for most dogs. Mid-day breaks are a bonus.

---

## Design Decisions

### 1. Self-contained AI chatbot (TF-IDF) instead of a cloud API
The chatbot uses a TF-IDF cosine similarity model trained on 65 hand-written pet care Q&A pairs rather than calling an external service like OpenAI or Google Gemini.

**Why:** No API key is required, there is no cost per message, and the chatbot works offline. Anyone can clone the repo and run it immediately without any account setup.

**Trade-off:** The chatbot can only answer questions it has training data for. Open-ended or highly specific questions (e.g. rare medical conditions) will return a fallback message. A cloud model would handle those better, but would add friction and cost for every user.

---

### 2. Two separate AI systems for two different jobs
The schedule planner (OpenAI / local fallback) and the chatbot (TF-IDF) are kept completely separate instead of routing everything through one model.

**Why:** Each system is optimized for its task. The schedule planner needs to output structured JSON with time-window hints that feed directly into the optimizer. The chatbot needs to give friendly, conversational prose. Combining them into one call would make both worse and harder to debug.

**Trade-off:** More code to maintain, and the two systems cannot share context with each other directly. The chatbot reads session state to stay aware of the current schedule, but it does not have memory of past scheduling decisions.

---

### 3. Streamlit session state sentinel to prevent rerun overwrites
A `_account_loaded` flag prevents `ensure_session_account()` from reloading data from disk on every Streamlit rerun.

**Why:** Streamlit reruns the entire script on every user interaction. Without the sentinel, typing in a text box would immediately overwrite the field with whatever was last saved to disk, making the UI unusable.

**Trade-off:** Data is only loaded from disk once per browser session. If two browser tabs are open on the same account and one saves changes, the other tab will not see those changes until it is refreshed. For a single-user app this is an acceptable limitation.

---

### 4. Scheduling enforces a hard daily time cap
The `available_time_per_day` setting is a strict cap — tasks beyond it are left unscheduled rather than squeezed in.

**Why:** Showing a utilization over 100% with all tasks crammed in would produce a misleading, unworkable schedule. It is more honest and useful to show exactly what fits and warn about what was left out.

**Trade-off:** Lower-priority tasks may never appear in the schedule if the owner has a short availability window. The owner needs to either remove tasks or increase their available time to fit them.

---

### 5. Data stored in `~/.pawpal/` outside the project folder
Account data is saved to the user's home directory instead of inside the project folder.

**Why:** On Windows with OneDrive, files inside the project folder are continuously synced. OneDrive holds file locks during sync which caused `PermissionError` when the app tried to write. Moving the file outside OneDrive's scope eliminates the conflict entirely.

**Trade-off:** The data file is not visible alongside the source code, which can be confusing. A one-time migration copies any existing data from the old location automatically so no data is lost.

---

### 6. Keyword-based conflict classification instead of ML
Cross-pet task conflicts are classified as combinable, exclusive, or needs review using two hard-coded keyword sets rather than a trained model.

**Why:** The classification is simple and deterministic. "Walk" is always combinable; "vet" is always exclusive. A trained model would be overkill for a rule that can be stated in a sentence, and it would require labeled training data that does not yet exist.

**Trade-off:** The keyword lists must be manually updated when new task types are added. Unusual task names that do not contain any known keywords fall into the "needs review" bucket, which is a safe but less informative default.

---


## Testing Summary

### What Worked
- The scheduling engine correctly places tasks in the right time windows and respects busy windows, the morning deadline from notes, and the daily time cap. High-priority tasks are always scheduled first and a clear warning appears when any are left out.
- The cross-pet conflict detector reliably identifies overlapping tasks and the keyword classifier correctly separates combinable activities (walks, feeding) from exclusive ones (vet visits, baths) in all tested cases.
- The TF-IDF chatbot responds accurately to common pet care questions and correctly appends live profile context when the user asks about their schedule or tasks.
- The session state sentinel fixed a persistent bug where Streamlit reruns were overwriting user input on every keystroke. Once identified, the fix was clean and reliable.
- The `pytest` suite passes consistently and catches regressions in the core scheduling logic.

### What Didn't Work (and How It Was Fixed)
- **Morning tasks were being scheduled after 5 PM.** This had multiple root causes found over several iterations: tasks were not sorted by time window before priority, a regex pattern accidentally matched the default placeholder text, and the session state was being reloaded on every rerun. Each root cause required a separate fix.
- **Utilization exceeded 100%.** The daily time cap was only used for display warnings but not enforced during scheduling. Fixed by passing it as a hard limit into the optimizer.
- **PermissionError on Windows with OneDrive.** OneDrive held file locks during sync that blocked both atomic file replacement and direct writes. Fixed by moving the data file to `~/.pawpal/` outside the OneDrive folder.
- **Chatbot responses appeared below the chat input box.** Streamlit rendered the inline response after the input widget in the DOM. Fixed by saving the reply to session state and calling `st.rerun()` so the history loop renders everything above the input on the next pass.

### What I Learned
Building this project showed that AI is a genuinely powerful tool that can make development much faster and more capable than working alone. At the same time, getting it to work at the level you actually need requires real effort — the chatbot had to be trained with the right data, the prompts had to be carefully written, and many bugs required multiple rounds of debugging before the behavior was correct. It can be tiring to get everything just right, but the end result is worth it. The biggest lesson was that AI does not replace careful thinking about the problem — it amplifies whatever understanding you bring to it.

---

## Reflection

Building PawPal+ taught me that AI is not a shortcut — it is a tool that works best when you understand the problem you are solving first. The hardest bugs were not about writing code but about thinking clearly: figuring out why morning tasks appeared at 5 PM took more reasoning than the fix itself did. I also learned that small decisions, like where to save a file or when to reload data, can break an entire feature in ways that are not obvious until you trace through the full flow. Most importantly, working with AI showed me that the more precise and specific you are about what you want, the better the results you get — from the system and from the tools you use to build it.

---

## AI Reliability and Validation

PawPal+ includes multiple reliability checks so the AI can be evaluated, not just trusted by appearance.

- Automated tests: `pytest tests/` validates core scheduling functions, time-block fitting, recurrence behavior, and conflict detection.
- Automated tests: `pytest tests/` validates core scheduling functions, time-block fitting, recurrence behavior, and conflict detection. A dedicated AI reliability check is in `assets/test_ai_reliability.py` and can be run with `python -m pytest assets/test_ai_reliability.py -v`.
- Confidence scoring: each AI task hint includes a `confidence_score` between `0.00` and `1.00`, and the UI reports an average confidence for the generated plan.
- Logging and error handling: AI planning events and failures are written to `~/.pawpal/ai_events.log`, and OpenAI failures automatically fall back to a local planner so schedule generation still works.

---

## Presentation and Portfolio
![First Video about the Agentic AI] (https://www.loom.com/share/177ab40f2b9c44e0ac49ddd65b876d14)

![Second Video about the Chatbot] (https://www.loom.com/share/3d1d8352cc324f35b6abcf1313886e10)


---

# PawPal+ (Module 2 Project)

You are building **PawPal+**, a Streamlit app that helps a pet owner plan care tasks for their pet.

## 📸 Demo

![alt text](Demo.png)

## Scenario

A busy pet owner needs help staying consistent with pet care. They want an assistant that can:

- Track pet care tasks (walks, feeding, meds, enrichment, grooming, etc.)
- Consider constraints (time available, priority, owner preferences)
- Produce a daily plan and explain why it chose that plan

Your job is to design the system first (UML), then implement the logic in Python, then connect it to the Streamlit UI.

## What you will build

Your final app should:

- Let a user enter basic owner + pet info
- Let a user add/edit tasks (duration + priority at minimum)
- Generate a daily schedule/plan based on constraints and priorities
- Display the plan clearly (and ideally explain the reasoning)
- Include tests for the most important scheduling behaviors

## Getting started

### Setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Suggested workflow

1. Read the scenario carefully and identify requirements and edge cases.
2. Draft a UML diagram (classes, attributes, methods, relationships).
3. Convert UML into Python class stubs (no logic yet).
4. Implement scheduling logic in small increments.
5. Add tests to verify key behaviors.
6. Connect your logic to the Streamlit UI in `app.py`.
7. Refine UML so it matches what you actually built.
\
## Smarter Scheduling

PawPal+ now features a smarter scheduling system that:

- Prioritizes tasks based on urgency, duration, and dependencies
- Assigns each task to the best available timeblock, respecting owner preferences and constraints
- Ensures tasks are scheduled in full (not split across timeblocks), matching real-world pet care needs
- Handles recurring tasks and enforces task order when required
- Provides clear explanations for why tasks are scheduled or left unscheduled

These improvements make daily plans more realistic, efficient, and easier for pet owners to follow.

# Testing PawPal+

To run the test suite and verify system behavior, use the following command:

```bash
python -m pytest
```

**Test Coverage:**
- Task completion and status changes
- Adding and removing tasks for pets
- Owner and pet management
- Time block duration and task fitting
- Task priority logic
- Sorting tasks by time
- Recurring task logic (e.g., daily tasks create new occurrences)
- Conflict detection (e.g., overlapping/duplicate times)

These tests cover both standard and edge-case scenarios to ensure robust scheduling, recurrence handling, and conflict detection.

**Confidence Level:**

⭐⭐⭐⭐☆ (4/5 stars)

Most critical scheduling and recurrence behaviors are tested and pass. The system is reliable for typical use and edge cases, but further real-world testing is recommended for production deployment.

## Features

- Priority-aware scheduling: Sorts tasks by priority level (`HIGH`, `MEDIUM`, `LOW`), with longer tasks preferred first within each priority tier.
- AI-assisted scheduling hints: Uses OpenAI when available to infer better time windows from task names and user busy-time notes, with a deterministic local fallback when no key is configured.
- Dependency-aware ordering: Keeps tasks with `must_follow_task` after their prerequisite whenever possible.
- Time-window matching: Prefers timeblocks that match `morning`, `afternoon`, or `evening` task preferences.
- Greedy timeblock assignment: Assigns each task to the best available block that fits its full duration and tracks unscheduled tasks when capacity is limited.
- Feasibility checks and warnings: Compares total task minutes to available owner minutes and warns when requests exceed available time.
- Multi-pet scheduling support: Builds schedules for all pets for a single owner and reports overall utilization.
- Conflict warnings: Detects missing dependencies, circular dependencies, overloaded time windows, overlap risks, and high-priority overload warnings.
- Recurrence expansion: Expands recurring tasks across multiple days based on frequency (`DAILY`, `WEEKLY`, `BIWEEKLY`, `MONTHLY`, `ONE_TIME`).
- Task completion workflow: Marks tasks complete with timestamps and can create next recurring occurrences.
- Sorting utilities: Includes helpers for sorting by scheduled start time, preferred time window, duration (ascending/descending), and priority + time.
- Task filtering utilities: Supports filtering by status, pet, category, priority, and recurrence.
- Per-pet analytics summary: Reports per-pet totals, active/completed counts, duration totals, and completion percentage.

---
