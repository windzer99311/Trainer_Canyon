#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Daily Pokemon League Task Tracker (pokemon_league_task.py)

Maintains the daily 10-match completion goal:
  - Primary Morning Window: 09:30 AM – 10:30 AM IST
  - Afternoon Fallback Window: 04:30 PM – 05:30 PM IST (plays remaining matches if morning < 10)
  - Tracks completed, remaining, window details, and historical daily logs.
"""

import base64
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
import zoneinfo

# Ensure workspace and scripts are in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(SCRIPT_DIR).lower() == "scripts":
    PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
else:
    PROJECT_ROOT = SCRIPT_DIR

for p in [SCRIPT_DIR, PROJECT_ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

DATA_DIR = os.path.join(PROJECT_ROOT, "data")
TASK_FILE = os.path.join(DATA_DIR, "pokemon_league_task.json")

DEFAULT_GITHUB_REPO = "windzer99311/Trainer_Canyon"
DEFAULT_GITHUB_BRANCH = "main"
DEFAULT_GITHUB_TASK_PATH = "data/pokemon_league_task.json"
_LAST_GITHUB_SHA: str | None = None


def get_local_tz():
    """Returns Asia/Kolkata (IST, UTC+05:30) with fallback."""
    try:
        return zoneinfo.ZoneInfo("Asia/Kolkata")
    except Exception:
        return datetime.timezone(datetime.timedelta(hours=5, minutes=30), name="IST")


def get_now_ist() -> datetime.datetime:
    return datetime.datetime.now(get_local_tz())


def format_ist_timestamp(dt: datetime.datetime | None = None) -> str:
    if dt is None:
        dt = get_now_ist()
    return dt.strftime("%Y-%m-%d %H:%M:%S IST")


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def _get_github_config() -> tuple[str, str, str, str]:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPO", DEFAULT_GITHUB_REPO).strip() or DEFAULT_GITHUB_REPO
    branch = os.environ.get("GITHUB_BRANCH", DEFAULT_GITHUB_BRANCH).strip() or DEFAULT_GITHUB_BRANCH
    path = os.environ.get("GITHUB_TASK_PATH", DEFAULT_GITHUB_TASK_PATH).strip() or DEFAULT_GITHUB_TASK_PATH
    return token, repo, branch, path


def _github_fetch_task() -> tuple[dict | None, str | None]:
    """Fetches (task_dict, sha) from GitHub Contents API if GITHUB_TOKEN is configured."""
    global _LAST_GITHUB_SHA
    token, repo, branch, path = _get_github_config()
    if not token:
        return None, None
    url = f"https://api.github.com/repos/{repo}/contents/{path}?ref={branch}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "TrainerCanyonBot",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        sha = payload.get("sha")
        _LAST_GITHUB_SHA = sha
        raw_b64 = payload.get("content", "")
        if not raw_b64.strip():
            return None, sha
        decoded = base64.b64decode(raw_b64).decode("utf-8").strip()
        if not decoded:
            return None, sha
        data = json.loads(decoded)
        return (data if isinstance(data, dict) and data else None), sha
    except urllib.error.HTTPError as e:
        if e.code == 404:
            _LAST_GITHUB_SHA = None
        return None, None
    except Exception:
        return None, None


def _github_push_task(task: dict) -> bool:
    """Commits updated pokemon_league_task.json to GitHub via Contents API."""
    global _LAST_GITHUB_SHA
    token, repo, branch, path = _get_github_config()
    if not token:
        return False

    content_b64 = base64.b64encode((json.dumps(task, indent=2) + "\n").encode("utf-8")).decode("ascii")
    url = f"https://api.github.com/repos/{repo}/contents/{path}"
    commit_msg = (
        f"chore: update pokemon_league_task "
        f"({task.get('date', '')}: {task.get('completed_today', 0)}/{task.get('daily_target', 10)})"
    )

    for attempt in range(2):
        if _LAST_GITHUB_SHA is None or attempt > 0:
            _, latest_sha = _github_fetch_task()
            if latest_sha is not None:
                _LAST_GITHUB_SHA = latest_sha

        body: dict[str, object] = {
            "message": commit_msg,
            "content": content_b64,
            "branch": branch,
        }
        if _LAST_GITHUB_SHA:
            body["sha"] = _LAST_GITHUB_SHA

        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "User-Agent": "TrainerCanyonBot",
            },
            method="PUT",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                _LAST_GITHUB_SHA = res.get("content", {}).get("sha", _LAST_GITHUB_SHA)
            return True
        except urllib.error.HTTPError as e:
            if e.code in (409, 422) and attempt == 0:
                _LAST_GITHUB_SHA = None
                continue
            return False
        except Exception:
            return False
    return False


def get_default_task_for_today(today_str: str | None = None) -> dict:
    if not today_str:
        today_str = get_now_ist().strftime("%Y-%m-%d")

    return {
        "date": today_str,
        "daily_target": 10,
        "completed_today": 0,
        "remaining_today": 10,
        "daily_status": "in_progress",  # "in_progress" | "completed"
        "updated_time": format_ist_timestamp(),
        "morning_window": {
            "from": "09:30",
            "to": "10:30",
            "status": "pending",  # "pending" | "running" | "finished" | "not_needed"
            "matches_cleared": 0,
            "last_run": None
        },
        "afternoon_window": {
            "from": "16:30",
            "to": "17:30",
            "status": "pending",  # "pending" | "running" | "finished" | "not_needed"
            "matches_cleared": 0,
            "last_run": None
        },
        "manual_cleared": 0,
        "history": []
    }


def load_league_task() -> dict:
    """Loads the daily task. If day has rolled over, archives previous day and resets."""
    ensure_data_dir()
    today_str = get_now_ist().strftime("%Y-%m-%d")

    task = None
    if os.path.exists(TASK_FILE):
        try:
            with open(TASK_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict) and loaded.get("date"):
                task = loaded
        except Exception:
            task = None

    if not task:
        gh_task, _ = _github_fetch_task()
        if gh_task and gh_task.get("date"):
            task = gh_task
            _write_local_task(task)
        else:
            task = get_default_task_for_today(today_str)
            save_league_task(task)
            return task

    # Check for day rollover
    recorded_date = task.get("date")
    if recorded_date != today_str:
        # Archive yesterday's outcome to history
        history = task.get("history", [])
        archive_entry = {
            "date": recorded_date,
            "daily_target": task.get("daily_target", 10),
            "completed_today": task.get("completed_today", 0),
            "remaining_today": task.get("remaining_today", 0),
            "daily_status": task.get("daily_status", "in_progress"),
            "morning_cleared": task.get("morning_window", {}).get("matches_cleared", 0),
            "afternoon_cleared": task.get("afternoon_window", {}).get("matches_cleared", 0),
            "closed_at": format_ist_timestamp()
        }
        history.insert(0, archive_entry)
        history = history[:30]  # Keep last 30 days

        # Preserve configured window times
        m_from = task.get("morning_window", {}).get("from", "09:30")
        m_to = task.get("morning_window", {}).get("to", "10:30")
        a_from = task.get("afternoon_window", {}).get("from", "16:30")
        a_to = task.get("afternoon_window", {}).get("to", "17:30")
        target = task.get("daily_target", 10)

        task = get_default_task_for_today(today_str)
        task["daily_target"] = target
        task["remaining_today"] = target
        task["morning_window"]["from"] = m_from
        task["morning_window"]["to"] = m_to
        task["afternoon_window"]["from"] = a_from
        task["afternoon_window"]["to"] = a_to
        task["history"] = history
        save_league_task(task)

    return task


def _write_local_task(task: dict):
    ensure_data_dir()
    temp_file = TASK_FILE + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(task, f, indent=2)
    os.replace(temp_file, TASK_FILE)


def save_league_task(task: dict):
    task["updated_time"] = format_ist_timestamp()
    _write_local_task(task)
    _github_push_task(task)


def record_matches_cleared(
    matches_cleared_in_session: int,
    window_name: str | None = None,
    mark_window_finished: bool = True,
) -> dict:
    """
    Records matches cleared (can be called with 1 immediately per player encounter)
    and recalculates completed_today / remaining_today in pokemon_league_task.json.
    """
    task = load_league_task()
    now_ts = format_ist_timestamp()

    # Update overall day counters
    completed = task.get("completed_today", 0) + matches_cleared_in_session
    target = task.get("daily_target", 10)
    task["completed_today"] = completed
    task["remaining_today"] = max(0, target - completed)

    if window_name == "morning":
        m_win = task.setdefault("morning_window", {})
        m_win["matches_cleared"] = m_win.get("matches_cleared", 0) + matches_cleared_in_session
        m_win["last_run"] = now_ts
        m_win["status"] = "finished" if (mark_window_finished or task["remaining_today"] == 0) else "running"
    elif window_name == "afternoon":
        a_win = task.setdefault("afternoon_window", {})
        a_win["matches_cleared"] = a_win.get("matches_cleared", 0) + matches_cleared_in_session
        a_win["last_run"] = now_ts
        a_win["status"] = "finished" if (mark_window_finished or task["remaining_today"] == 0) else "running"
    elif window_name == "manual":
        task["manual_cleared"] = task.get("manual_cleared", 0) + matches_cleared_in_session

    if task["remaining_today"] == 0:
        task["daily_status"] = "completed"
        # If target reached in morning or manually before afternoon, afternoon window is not needed
        if window_name == "morning" or task.get("afternoon_window", {}).get("status") == "pending":
            task.setdefault("afternoon_window", {})["status"] = "not_needed"
    else:
        task["daily_status"] = "in_progress"

    save_league_task(task)
    return task


def finalize_league_window(window_name: str | None = None) -> dict:
    """Marks a scheduled window finished at cutoff/exit without altering match counts."""
    task = load_league_task()
    if window_name == "morning":
        m_win = task.setdefault("morning_window", {})
        m_win["status"] = "finished"
        m_win["last_run"] = format_ist_timestamp()
        if task.get("remaining_today", 0) == 0:
            task.setdefault("afternoon_window", {})["status"] = "not_needed"
    elif window_name == "afternoon":
        a_win = task.setdefault("afternoon_window", {})
        a_win["status"] = "finished"
        a_win["last_run"] = format_ist_timestamp()
    save_league_task(task)
    return task


def update_league_task_settings(
    morning_from: str = "09:30",
    morning_to: str = "10:30",
    afternoon_from: str = "16:30",
    afternoon_to: str = "17:30",
    daily_target: int = 10
) -> dict:
    """Updates time windows and daily match target."""
    task = load_league_task()
    task["daily_target"] = daily_target
    task.setdefault("morning_window", {})["from"] = morning_from.strip()
    task["morning_window"]["to"] = morning_to.strip()
    task.setdefault("afternoon_window", {})["from"] = afternoon_from.strip()
    task["afternoon_window"]["to"] = afternoon_to.strip()

    completed = task.get("completed_today", 0)
    task["remaining_today"] = max(0, daily_target - completed)
    task["daily_status"] = "completed" if task["remaining_today"] == 0 else "in_progress"

    save_league_task(task)
    return task


def compute_next_league_trigger(task: dict | None = None) -> tuple[datetime.datetime, str, int]:
    """
    Computes the upcoming trigger datetime in IST, which window it belongs to, and needed matches.
    Returns: (next_dt, window_name, matches_needed)
    """
    if task is None:
        task = load_league_task()

    now = get_now_ist()
    target = task.get("daily_target", 10)
    completed = task.get("completed_today", 0)
    remaining = max(0, target - completed)

    m_from_str = task.get("morning_window", {}).get("from", "09:30")
    m_to_str = task.get("morning_window", {}).get("to", "10:30")
    a_from_str = task.get("afternoon_window", {}).get("from", "16:30")
    a_to_str = task.get("afternoon_window", {}).get("to", "17:30")

    def parse_time_today(t_str: str) -> datetime.datetime:
        parts = t_str.strip().split(":")
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
        return now.replace(hour=h, minute=m, second=0, microsecond=0)

    m_from_dt = parse_time_today(m_from_str)
    m_to_dt = parse_time_today(m_to_str)
    a_from_dt = parse_time_today(a_from_str)
    a_to_dt = parse_time_today(a_to_str)

    # Case 1: Today's goal already completed -> Next run is tomorrow morning
    if remaining == 0:
        next_dt = m_from_dt + datetime.timedelta(days=1)
        return (next_dt, "morning", target)

    # Case 2: Currently inside Morning window [m_from, m_to)
    if m_from_dt <= now < m_to_dt:
        return (now, "morning", remaining)

    # Case 3: Before Morning window today
    if now < m_from_dt:
        return (m_from_dt, "morning", remaining)

    # Case 4: Currently inside Afternoon window [a_from, a_to)
    if a_from_dt <= now < a_to_dt:
        return (now, "afternoon", remaining)

    # Case 5: Between Morning and Afternoon windows
    if m_to_dt <= now < a_from_dt:
        return (a_from_dt, "afternoon", remaining)

    # Case 6: Past Afternoon window today -> Tomorrow morning
    next_dt = m_from_dt + datetime.timedelta(days=1)
    return (next_dt, "morning", target)


if __name__ == "__main__":
    t = load_league_task()
    print("Loaded Pokemon League Task:")
    print(json.dumps(t, indent=2))
    nxt_dt, win, needed = compute_next_league_trigger(t)
    print(f"\nNext trigger: {nxt_dt} ({win} window, {needed} matches needed)")
