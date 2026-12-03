#!/usr/bin/env python3
"""
Streamlit Dashboard for Pokemon Remake - Multi-Service Bot
Provides stateless control with persistent background execution for:
  1. Legendary Trail (Mythical Animal Trial)
  2. Elite Battle (Elite Four Auto-Battler - Daily 9:32 PM)
  3. Pokemon League (Matchmaking & Dual-Socket Battle - Daily 9:30 AM – 10:30 AM)
  4. Gym Battle (Dual-Socket Bot - Indefinite Daily 7:00 PM – 7:30 PM except Monday)
  5. Battle Center (Best-Point Dynamic Hunt - Daily 9:50 PM, 3 Matches)
  6. Multi-Service Daily Automation Scheduler
"""

import datetime
import json
import os
import subprocess
import sys
import time
import zoneinfo
import psutil
import streamlit as st

# ==========================================
# TIMEZONE & REGIONAL CONFIGURATION
# ==========================================
def get_local_tz():
    """Returns local timezone (Asia/Kolkata / IST, UTC+05:30) with fallback."""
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


# ==========================================
# CONFIGURATION & DYNAMIC PATHS
# ==========================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(SCRIPT_DIR).lower() == "scripts":
    PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
else:
    PROJECT_ROOT = SCRIPT_DIR

SCRIPTS_PATH = os.path.join(PROJECT_ROOT, "scripts")
for p in [SCRIPTS_PATH, PROJECT_ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

for _sec_key in ("GITHUB_TOKEN", "GITHUB_REPO", "GITHUB_BRANCH", "GITHUB_TASK_PATH"):
    try:
        if not os.environ.get(_sec_key) and _sec_key in st.secrets:
            os.environ[_sec_key] = str(st.secrets[_sec_key])
    except Exception:
        pass

from pokemon_league_task import (
    load_league_task,
    save_league_task,
    update_league_task_settings,
    compute_next_league_trigger,
)

DATA_DIR = os.path.join(PROJECT_ROOT, "data")

SERVICE_CONFIGS = {
    "trail": {
        "title": "Legendary_trail",
        "name": "Legendary Trail",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "legendary_trail_service.py"),
            os.path.join(PROJECT_ROOT, "legendary_trail_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "trail_state.json"),
        "log_file": os.path.join(DATA_DIR, "trail_activity.log"),
        "process_pattern": "legendary_trail_service",
    },
    "elite": {
        "title": "Elite_battle",
        "name": "Elite Battle",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "elite_battle_service.py"),
            os.path.join(PROJECT_ROOT, "elite_battle_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "elite_state.json"),
        "log_file": os.path.join(DATA_DIR, "elite_activity.log"),
        "process_pattern": "elite_battle_service",
    },
    "league": {
        "title": "Pokemon_league",
        "name": "Pokemon League",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "pokemon_league_service.py"),
            os.path.join(PROJECT_ROOT, "pokemon_league_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "league_state.json"),
        "log_file": os.path.join(DATA_DIR, "league_activity.log"),
        "process_pattern": "pokemon_league_service",
    },
    "scheduler_league": {
        "title": "League_Scheduler",
        "name": "Pokemon League Auto-Pilot",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_league_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler_league.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "league",
    },
    "scheduler_elite": {
        "title": "Elite_Scheduler",
        "name": "Elite Battle Scheduler",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_elite_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler_elite.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "elite",
    },
    "mail": {
        "title": "Mail_Claim",
        "name": "Mail Auto-Claimer",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "mail_claim_service.py"),
            os.path.join(PROJECT_ROOT, "mail_claim_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "mail_claim_state.json"),
        "log_file": os.path.join(DATA_DIR, "mail_claim_activity.log"),
        "process_pattern": "mail_claim_service",
    },
    "scheduler_mail": {
        "title": "Mail_Scheduler",
        "name": "Mail Auto-Claimer Scheduler",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_mail_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler_mail.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "mail",
    },
    "gym": {
        "title": "Gym_battle",
        "name": "Gym Battle",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "gym_battle_service.py"),
            os.path.join(PROJECT_ROOT, "gym_battle_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "gym_state.json"),
        "log_file": os.path.join(DATA_DIR, "gym_activity.log"),
        "process_pattern": "gym_battle_service",
    },
    "scheduler_gym": {
        "title": "Gym_Scheduler",
        "name": "Gym Battle Scheduler",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_gym_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler_gym.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "gym",
    },
    "battle_center": {
        "title": "Battle_Center",
        "name": "Battle Center",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "battle_center_service.py"),
            os.path.join(PROJECT_ROOT, "battle_center_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "battle_center_state.json"),
        "log_file": os.path.join(DATA_DIR, "battle_center_activity.log"),
        "process_pattern": "battle_center_service",
    },
    "scheduler_battle_center": {
        "title": "BattleCenter_Scheduler",
        "name": "Battle Center Best-Point Scheduler",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_battle_center_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler_battle_center.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "battle_center",
    },
    "victory_road": {
        "title": "Victory_Road",
        "name": "Victory Road",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "victory_road_service.py"),
            os.path.join(PROJECT_ROOT, "victory_road_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "victory_road_state.json"),
        "log_file": os.path.join(DATA_DIR, "victory_road_activity.log"),
        "process_pattern": "victory_road_service",
    },
    "scheduler_victory_road": {
        "title": "VictoryRoad_Scheduler",
        "name": "Victory Road Daily Scheduler",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_victory_road_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler_victory_road.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "victory_road",
    },
    "scheduler": {
        "title": "Daily_Scheduler",
        "name": "Daily Schedulers",
        "script_candidates": [
            os.path.join(PROJECT_ROOT, "scripts", "scheduler_service.py"),
            os.path.join(PROJECT_ROOT, "scheduler_service.py"),
        ],
        "state_file": os.path.join(DATA_DIR, "scheduler_state.json"),
        "log_file": os.path.join(DATA_DIR, "scheduler.log"),
        "process_pattern": "scheduler_service",
        "service_arg": "all",
    },
}

LAYER_OPTIONS = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
ELITE_BATTLE_OPTIONS = [1, 2, 3, 4]
LEAGUE_MATCH_OPTIONS = [5, 10, 15, 20]
GYM_MATCH_OPTIONS = [5, 10, 15, 20]
BATTLE_CENTER_MATCH_OPTIONS = [1, 2, 3]
BATTLE_CENTER_HUNT_OPTIONS = [1, 2, 3, 4, 5, 6, 8, 10]

st.set_page_config(
    page_title="REA Bot Services",
    page_icon="⚡",
    layout="centered"
)


# ==========================================
# STATE & PROCESS MANAGEMENT
# ==========================================
def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def resolve_script_path(service_key: str) -> str:
    cfg = SERVICE_CONFIGS[service_key]
    for candidate in cfg["script_candidates"]:
        if os.path.exists(candidate):
            return candidate
    return cfg["script_candidates"][0]


def is_service_alive(pid: int, pattern: str, required_arg: str | None = None) -> bool:
    if not pid:
        return False
    try:
        p = psutil.Process(pid)
        if not p.is_running():
            return False
        cmd = " ".join(p.cmdline()).lower()
        if "python" in p.name().lower() and pattern.lower() in cmd:
            if required_arg and required_arg.lower() not in cmd:
                return False
            return True
        return False
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False


def load_service_state(service_key: str) -> dict:
    ensure_data_dir()
    cfg = SERVICE_CONFIGS[service_key]
    state_file = cfg["state_file"]
    if os.path.exists(state_file):
        try:
            with open(state_file, "r", encoding="utf-8") as f:
                state = json.load(f)
                pid = state.get("pid")
                if state.get("status") == "running" and pid:
                    # Verify if the process is actually running our service
                    req_arg = cfg.get("service_arg")
                    if not is_service_alive(pid, cfg["process_pattern"], req_arg):
                        state["status"] = "sleep"
                        state["pid"] = None
                        save_service_state(service_key, state)
                return state
        except Exception:
            pass

    default_state = {
        "status": "sleep",
        "service_name": service_key,
        "pid": None,
        "start_time": None,
        "updated_time": None,
        "device_login_alert": False,
        "message": "Service is idle (sleep)."
    }
    if service_key == "trail":
        default_state.update({"from_layer": 10, "to_layer": 100, "current_layer": None})
    elif service_key == "elite":
        default_state.update({"target_battles": 3, "cleared_battles": 0, "current_trainer": None})
    elif service_key == "league":
        default_state.update({"target_matches": 10, "completed_matches": 0, "queue_attempts": 0, "cutoff_time": "10:30"})
    elif service_key == "scheduler_league":
        next_dt = compute_next_run("09:30")
        default_state.update({
            "service": "league",
            "name": "Pokemon League Daily Auto-Pilot",
            "from_time": "09:30",
            "to_time": "10:30",
            "target_matches": 10,
            "next_run": format_ist_timestamp(next_dt),
            "last_run": None,
            "message": "League Auto-Pilot is idle (sleep)."
        })
    elif service_key == "scheduler_elite":
        next_dt = compute_next_run("21:32")
        default_state.update({
            "service": "elite",
            "name": "Elite Battle Daily Scheduler",
            "trigger_time": "21:32",
            "target_battles": 3,
            "next_run": format_ist_timestamp(next_dt),
            "last_run": None,
            "message": "Elite Battle scheduler is idle (sleep)."
        })
    elif service_key == "mail":
        default_state.update({
            "service_name": "mail_claim",
            "last_claim_time": None,
            "last_result": None,
            "message": "Mail claim service is idle (sleep)."
        })
    elif service_key == "scheduler_mail":
        next_dt = compute_next_run("21:45")
        default_state.update({
            "service": "mail",
            "name": "Mail Auto-Claimer",
            "trigger_time": "21:45",
            "next_run": format_ist_timestamp(next_dt),
            "last_run": None,
            "message": "Mail Auto-Claimer is idle (sleep)."
        })
    elif service_key == "gym":
        default_state.update({
            "service_name": "gym_battle",
            "target_matches": "Unlimited",
            "completed_matches": 0,
            "cutoff_time": "19:30",
            "mode": "pipelined",
            "last_run": None,
            "message": "Gym Battle service is idle (sleep)."
        })
    elif service_key == "scheduler_gym":
        skip_days = ["Monday"]
        next_dt = compute_next_run("19:00", parse_skip_weekdays(skip_days))
        default_state.update({
            "service": "gym",
            "name": "Gym Battle Daily Scheduler",
            "from_time": "19:00",
            "to_time": "19:30",
            "skip_days": skip_days,
            "next_run": format_ist_timestamp(next_dt),
            "last_run": None,
            "message": "Gym Battle scheduler is idle (sleep)."
        })
    elif service_key == "battle_center":
        default_state.update({
            "service_name": "battle_center",
            "target_matches": 3,
            "completed_matches": 0,
            "hunt_minutes": 6,
            "phase": "idle",
            "current_match": 0,
            "current_max_points": 0,
            "refresh_count": 0,
            "hunt_remaining_sec": 0,
            "cooldown_remaining_sec": 0,
            "last_opponents": [],
            "matches_log": [],
            "last_run": None,
            "message": "Battle Center service is idle (sleep)."
        })
    elif service_key == "scheduler_battle_center":
        next_dt = compute_next_run("21:50")
        default_state.update({
            "service": "battle_center",
            "name": "Battle Center Best-Point Scheduler",
            "trigger_time": "21:50",
            "target_matches": 3,
            "hunt_minutes": 6,
            "next_run": format_ist_timestamp(next_dt),
            "last_run": None,
            "message": "Battle Center scheduler is idle (sleep)."
        })
    elif service_key == "scheduler":
        default_state.update({"schedules": {}})
    return default_state


def save_service_state(service_key: str, state: dict):
    ensure_data_dir()
    state["updated_time"] = format_ist_timestamp()
    state_file = SERVICE_CONFIGS[service_key]["state_file"]
    temp_file = state_file + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(temp_file, state_file)


def read_service_logs(service_key: str, max_lines: int = 35) -> str:
    log_file = SERVICE_CONFIGS[service_key]["log_file"]
    if not os.path.exists(log_file):
        return "No activity logged yet."
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
            return "".join(lines[-max_lines:])
    except Exception as e:
        return f"Error reading logs: {e}"


def find_running_scheduler_pid(service_arg: str) -> int | None:
    """Finds an existing live scheduler_service process for the given service argument."""
    try:
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            name = (proc.info.get("name") or "").lower()
            cmdline = " ".join(proc.info.get("cmdline") or []).lower()
            if "python" in name and "scheduler_service" in cmdline:
                if f"--service {service_arg.lower()}" in cmdline or f"--service={service_arg.lower()}" in cmdline:
                    return proc.info["pid"]
    except Exception:
        pass
    return None


def start_scheduler_process(scheduler_key: str) -> dict:
    """Starts the given daily scheduler daemon if not already running and clears user_stopped."""
    ensure_data_dir()
    cfg = SERVICE_CONFIGS[scheduler_key]
    service_arg = cfg.get("service_arg", "")
    state = load_service_state(scheduler_key)

    existing_pid = find_running_scheduler_pid(service_arg)
    if existing_pid:
        state["status"] = "running"
        state["pid"] = existing_pid
        state["user_stopped"] = False
        save_service_state(scheduler_key, state)
        return state

    sub_env = os.environ.copy()
    sub_env["PYTHONIOENCODING"] = "utf-8"
    sub_env["PYTHONUTF8"] = "1"
    sub_env["PYTHONUNBUFFERED"] = "1"

    log_file = cfg["log_file"]
    log_handle = open(log_file, "a", encoding="utf-8", errors="replace")
    creation_flags = (
        subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        if sys.platform == "win32" else 0
    )

    script_path = resolve_script_path(scheduler_key)
    if scheduler_key == "scheduler_league":
        task = load_league_task()
        m_w = task.get("morning_window", {})
        a_w = task.get("afternoon_window", {})
        cmd = [
            sys.executable, script_path,
            "--service", "league",
            "--from-time", str(m_w.get("from", state.get("from_time", "09:30"))),
            "--to-time", str(m_w.get("to", state.get("to_time", "10:30"))),
            "--afternoon-from", str(a_w.get("from", state.get("afternoon_from", "16:30"))),
            "--afternoon-to", str(a_w.get("to", state.get("afternoon_to", "17:30"))),
            "--matches", str(task.get("daily_target", state.get("target_matches", 10))),
        ]
        msg = f"League Auto-Pilot running: Daily {m_w.get('from', '09:30')} -> {m_w.get('to', '10:30')} (Fallback: {a_w.get('from', '16:30')} -> {a_w.get('to', '17:30')} IST)."
    elif scheduler_key == "scheduler_elite":
        t_val = state.get("trigger_time", "21:32")
        b_val = state.get("target_battles", 3)
        cmd = [sys.executable, script_path, "--service", "elite", "--time", str(t_val), "--battles", str(b_val)]
        msg = f"Elite Battle scheduler running: Daily {t_val} IST."
    elif scheduler_key == "scheduler_mail":
        t_val = state.get("trigger_time", "21:45")
        cmd = [sys.executable, script_path, "--service", "mail", "--mail-time", str(t_val)]
        msg = f"Mail Auto-Claimer running: Daily {t_val} IST."
    elif scheduler_key == "scheduler_battle_center":
        t_val = state.get("trigger_time", "21:50")
        m_val = state.get("target_matches", 3)
        h_val = state.get("hunt_minutes", 6)
        cmd = [
            sys.executable, script_path,
            "--service", "battle_center",
            "--bc-time", str(t_val),
            "--bc-matches", str(m_val),
            "--bc-hunt-minutes", str(h_val),
        ]
        msg = f"Battle Center scheduler running: Daily {t_val} IST ({m_val} matches, {h_val}-min hunt)."
    elif scheduler_key == "scheduler_victory_road":
        t_val = state.get("trigger_time", "22:00")
        cmd = [
            sys.executable, script_path,
            "--service", "victory_road",
            "--vr-time", str(t_val),
        ]
        msg = f"Victory Road scheduler running: Daily {t_val} IST (Clear + Reset + Claim)."
    else:
        f_val = state.get("from_time") or state.get("trigger_time", "19:00")
        t_val = state.get("to_time", "19:30")
        cmd = [sys.executable, script_path, "--service", "gym", "--gym-from", str(f_val), "--gym-to", str(t_val)]
        state["skip_days"] = state.get("skip_days", ["Monday"])
        msg = f"Gym Battle scheduler running: Indefinite {f_val}–{t_val} IST (Except Monday)."

    proc = subprocess.Popen(
        cmd,
        stdout=log_handle,
        stderr=log_handle,
        stdin=subprocess.DEVNULL,
        creationflags=creation_flags,
        env=sub_env
    )
    log_handle.close()

    state["status"] = "running"
    state["pid"] = proc.pid
    state["start_time"] = format_ist_timestamp()
    state["user_stopped"] = False
    state["message"] = msg
    save_service_state(scheduler_key, state)
    return state


def stop_scheduler_process(scheduler_key: str, reason: str = "stopped manually by user.") -> dict:
    """Stops a daily scheduler daemon and marks user_stopped=True so it stays paused until restarted."""
    state = load_service_state(scheduler_key)
    pid = state.get("pid") or find_running_scheduler_pid(SERVICE_CONFIGS[scheduler_key].get("service_arg", ""))
    if pid:
        stop_service_process(pid)
    state["status"] = "sleep"
    state["pid"] = None
    state["user_stopped"] = True
    state["message"] = f"{state.get('name', scheduler_key)} {reason}"
    save_service_state(scheduler_key, state)
    return state


def ensure_default_schedulers_active():
    """
    Ensures all daily schedulers are active by default on startup or Streamlit Cloud wake-up,
    unless the user explicitly stopped a scheduler (`user_stopped=True`).
    """
    if os.environ.get("REA_SKIP_AUTOSTART") == "1":
        return
    for skey in ("scheduler_league", "scheduler_elite", "scheduler_mail", "scheduler_gym", "scheduler_battle_center", "scheduler_victory_road"):
        st_data = load_service_state(skey)
        if st_data.get("status") != "running" and not st_data.get("user_stopped", False):
            try:
                start_scheduler_process(skey)
            except Exception:
                pass


def stop_service_process(pid: int):
    try:
        p = psutil.Process(pid)
        for child in p.children(recursive=True):
            child.terminate()
        p.terminate()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass


WEEKDAY_NAME_TO_INT = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def parse_skip_weekdays(skip_days: list[str] | None) -> set[int]:
    if not skip_days:
        return set()
    return {
        WEEKDAY_NAME_TO_INT[str(d).strip().lower()]
        for d in skip_days
        if str(d).strip().lower() in WEEKDAY_NAME_TO_INT
    }


def is_valid_hhmm(time_str: str) -> bool:
    parts = time_str.strip().split(":")
    if len(parts) != 2 or not (parts[0].isdigit() and parts[1].isdigit()):
        return False
    h, m = int(parts[0]), int(parts[1])
    return 0 <= h <= 23 and 0 <= m <= 59


def compute_next_run(target_time_str: str, skip_weekdays: set[int] | None = None) -> datetime.datetime:
    parts = target_time_str.strip().split(":")
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 else 0

    now = get_now_ist()
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)

    if now >= target:
        target += datetime.timedelta(days=1)

    if skip_weekdays and len(skip_weekdays) < 7:
        while target.weekday() in skip_weekdays:
            target += datetime.timedelta(days=1)

    return target


def format_countdown(next_run_dt: datetime.datetime) -> str:
    now = get_now_ist()
    diff_sec = (next_run_dt - now).total_seconds()
    if diff_sec <= 0:
        return "due now"
    h = int(diff_sec // 3600)
    m = int((diff_sec % 3600) // 60)
    s = int(diff_sec % 60)
    if h > 0:
        return f"{h}h {m}m {s}s"
    return f"{m}m {s}s"


# ==========================================
# SIDEBAR NAVIGATION & REAL-TIME STATUS
# ==========================================
ensure_default_schedulers_active()

trail_state = load_service_state("trail")
elite_state = load_service_state("elite")
league_state = load_service_state("league")
gym_state = load_service_state("gym")
bc_state = load_service_state("battle_center")
vr_state = load_service_state("victory_road")
sched_league_state = load_service_state("scheduler_league")
sched_elite_state = load_service_state("scheduler_elite")
sched_mail_state = load_service_state("scheduler_mail")
sched_gym_state = load_service_state("scheduler_gym")
sched_bc_state = load_service_state("scheduler_battle_center")
sched_vr_state = load_service_state("scheduler_victory_road")

trail_running = (trail_state.get("status") == "running")
elite_running = (elite_state.get("status") == "running")
league_running = (league_state.get("status") == "running")
gym_running = (gym_state.get("status") == "running")
bc_running = (bc_state.get("status") == "running")
vr_running = (vr_state.get("status") == "running")
sched_league_running = (sched_league_state.get("status") == "running")
sched_elite_running = (sched_elite_state.get("status") == "running")
sched_mail_running = (sched_mail_state.get("status") == "running")
sched_gym_running = (sched_gym_state.get("status") == "running")
sched_bc_running = (sched_bc_state.get("status") == "running")
sched_vr_running = (sched_vr_state.get("status") == "running")
scheduler_running = (
    sched_league_running
    or sched_elite_running
    or sched_mail_running
    or sched_gym_running
    or sched_bc_running
    or sched_vr_running
)

st.sidebar.title("⚡ Game Bot Services")
selected_service_name = st.sidebar.radio(
    "Choose Service:",
    ["Legendary Trail", "Elite Battle", "Pokemon League", "Gym Battle", "Battle Center", "Victory Road", "Daily Schedulers"],
    index=6
)

st.sidebar.markdown("---")
st.sidebar.markdown("### Manual Services")
st.sidebar.markdown(f"**Legendary Trail:** {'🟢 running' if trail_running else '⚪ sleep'}")
st.sidebar.markdown(f"**Elite Battle:** {'🟢 running' if elite_running else '⚪ sleep'}")
st.sidebar.markdown(f"**Pokemon League:** {'🟢 running' if league_running else '⚪ sleep'}")
st.sidebar.markdown(f"**Gym Battle:** {'🟢 running' if gym_running else '⚪ sleep'}")
st.sidebar.markdown(f"**Battle Center:** {'🟢 running' if bc_running else '⚪ sleep'}")
st.sidebar.markdown(f"**Victory Road:** {'🟢 running' if vr_running else '⚪ sleep'}")
st.sidebar.markdown("---")
st.sidebar.markdown("### Daily Schedulers")
st.sidebar.markdown(f"**🏆 League Auto-Pilot:** {'🟢 running' if sched_league_running else '⚪ sleep'}")
st.sidebar.markdown(f"**🛡️ Elite Scheduler:** {'🟢 running' if sched_elite_running else '⚪ sleep'}")
st.sidebar.markdown(f"**📬 Mail Auto-Claim:** {'🟢 running' if sched_mail_running else '⚪ sleep'}")
st.sidebar.markdown(f"**🥊 Gym Scheduler:** {'🟢 running' if sched_gym_running else '⚪ sleep'}")
st.sidebar.markdown(f"**🏟️ Battle Center:** {'🟢 running' if sched_bc_running else '⚪ sleep'}")
st.sidebar.markdown(f"**🏔️ Victory Road:** {'🟢 running' if sched_vr_running else '⚪ sleep'}")

now_ist = get_now_ist()
st.sidebar.markdown("---")
st.sidebar.caption(f"🕒 **Current Local Time:**\n{now_ist.strftime('%I:%M:%S %p')} IST (UTC+5:30)")

# Current selected state
if selected_service_name == "Legendary Trail":
    current_service_key = "trail"
elif selected_service_name == "Elite Battle":
    current_service_key = "elite"
elif selected_service_name == "Pokemon League":
    current_service_key = "league"
elif selected_service_name == "Gym Battle":
    current_service_key = "gym"
elif selected_service_name == "Battle Center":
    current_service_key = "battle_center"
elif selected_service_name == "Victory Road":
    current_service_key = "victory_road"
else:
    current_service_key = "scheduler"

current_state = load_service_state(current_service_key)
is_running = (current_state.get("status") == "running")


# ==========================================
# SERVICE UI: 1. LEGENDARY TRAIL
# ==========================================
if current_service_key == "trail":
    st.title("Legendary_trail")

    # Status Display
    if is_running:
        curr_layer = current_state.get("current_layer")
        layer_txt = f" (Floor: Layer {curr_layer})" if curr_layer else ""
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running {layer_txt}
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">PID: {current_state.get('pid')} | Started: {current_state.get('start_time')}</p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">Service is idle and ready.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Device Login Alert Banner
    if current_state.get("device_login_alert"):
        st.error(
            "🚨 **DEVICE LOGIN DETECTED**: You logged into the game from your mobile device! "
            "The service was automatically stopped and put into **sleep** mode to avoid session conflict. "
            "Click **Start Trail** whenever you are ready to resume."
        )

    # From & To Dropdowns
    col_from, col_to = st.columns(2)
    with col_from:
        default_from_idx = LAYER_OPTIONS.index(current_state.get("from_layer", 10)) if current_state.get("from_layer") in LAYER_OPTIONS else 0
        from_selection = st.selectbox("From:", options=LAYER_OPTIONS, index=default_from_idx, disabled=is_running)

    with col_to:
        default_to_idx = LAYER_OPTIONS.index(current_state.get("to_layer", 100)) if current_state.get("to_layer") in LAYER_OPTIONS else len(LAYER_OPTIONS) - 1
        to_selection = st.selectbox("To:", options=LAYER_OPTIONS, index=default_to_idx, disabled=is_running)

    # Start / Stop Buttons
    col_btn1, col_btn2 = st.columns([2, 1])

    with col_btn1:
        if st.button("Start Trail", type="primary", use_container_width=True, disabled=is_running):
            if is_running:
                st.warning("Trail is already running!")
            else:
                ensure_data_dir()
                sub_env = os.environ.copy()
                sub_env["PYTHONIOENCODING"] = "utf-8"
                sub_env["PYTHONUTF8"] = "1"
                sub_env["PYTHONUNBUFFERED"] = "1"

                log_file = SERVICE_CONFIGS["trail"]["log_file"]
                log_handle = open(log_file, "a", encoding="utf-8", errors="replace")

                creation_flags = 0
                if sys.platform == "win32":
                    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

                script_path = resolve_script_path("trail")
                cmd = [
                    sys.executable,
                    script_path,
                    "--from", str(from_selection),
                    "--to", str(to_selection)
                ]

                proc = subprocess.Popen(
                    cmd,
                    stdout=log_handle,
                    stderr=log_handle,
                    stdin=subprocess.DEVNULL,
                    creationflags=creation_flags,
                    env=sub_env
                )
                log_handle.close()

                current_state["status"] = "running"
                current_state["pid"] = proc.pid
                current_state["from_layer"] = from_selection
                current_state["to_layer"] = to_selection
                current_state["current_layer"] = from_selection
                current_state["start_time"] = format_ist_timestamp()
                current_state["device_login_alert"] = False
                current_state["message"] = f"Started trail from {from_selection} to {to_selection}."
                save_service_state("trail", current_state)
                st.rerun()

    with col_btn2:
        if st.button("Stop Trail", type="secondary", use_container_width=True, disabled=not is_running):
            if is_running and current_state.get("pid"):
                stop_service_process(current_state["pid"])
                current_state["status"] = "sleep"
                current_state["pid"] = None
                current_state["message"] = "Service stopped manually by user."
                save_service_state("trail", current_state)
                st.rerun()

    st.markdown("---")
    st.markdown("#### Live Activity Logs")
    st.code(read_service_logs("trail", max_lines=35), language="text")


# ==========================================
# SERVICE UI: 2. ELITE BATTLE
# ==========================================
elif current_service_key == "elite":
    st.title("Elite_battle")

    # Status Display
    if is_running:
        cleared_b = current_state.get("cleared_battles", 0)
        target_b = current_state.get("target_battles", 3)
        curr_t = current_state.get("current_trainer")
        trainer_txt = f" | {curr_t}" if curr_t else ""
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Cleared: {cleared_b}/{target_b}{trainer_txt})
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">PID: {current_state.get('pid')} | Started: {current_state.get('start_time')}</p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">Service is idle and ready.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Device Login Alert Banner
    if current_state.get("device_login_alert"):
        st.error(
            "🚨 **DEVICE LOGIN DETECTED**: You logged into the game from your mobile device! "
            "Elite Battle was automatically stopped and put into **sleep** mode to avoid session conflict. "
            "Click **Start Battle** whenever you are ready to resume."
        )

    # Scheduled 9:32 PM Card
    cur_e_time = sched_elite_state.get("trigger_time", "21:32")
    next_sched_dt = compute_next_run(cur_e_time)
    countdown_str = format_countdown(next_sched_dt)
    sched_status_icon = "🟢 Active" if sched_elite_running else "⚪ Idle"

    st.markdown(
        f"""
        <div style="background-color:#161d2b; border:1px solid #3b82f6; border-radius:8px; padding:14px; margin-bottom:16px;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <h4 style="color:#60a5fa; margin:0 0 4px 0;">⏰ Daily Elite Battle Auto-Scheduler</h4>
                    <p style="color:#bfdbfe; margin:0; font-size:14px;">
                        Fires {sched_elite_state.get('target_battles', 3)} Elite Battles automatically every day at <b>{cur_e_time} IST</b>.
                    </p>
                    <p style="color:#93c5fd; margin:4px 0 0 0; font-size:13px;">
                        Status: <b>{sched_status_icon}</b> | Next Trigger: <b>{next_sched_dt.strftime('%b %d, %I:%M %p')} IST</b> (in {countdown_str})
                    </p>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Battles Selector (Default: 3, choices: 1, 2, 3, 4)
    col_opt1, col_opt2 = st.columns(2)
    with col_opt1:
        target_val = current_state.get("target_battles", 3)
        default_b_idx = ELITE_BATTLE_OPTIONS.index(target_val) if target_val in ELITE_BATTLE_OPTIONS else 2
        battle_selection = st.selectbox(
            "Number of Battles:",
            options=ELITE_BATTLE_OPTIONS,
            index=default_b_idx,
            disabled=is_running
        )

    with col_opt2:
        trainer_choice_map = {
            "Auto (Fallback: 4 -> 3 -> 2 -> 1)": None,
            "Trainer 1: Bruno (Fighting)": 1,
            "Trainer 2: Lance (Dragon)": 2,
            "Trainer 3: Windzer (Extreme)": 3,
            "Trainer 4: Alternate Day Extreme": 4,
        }
        trainer_selection = st.selectbox(
            "Target Challenger:",
            options=list(trainer_choice_map.keys()),
            index=0,
            disabled=is_running
        )

    # Start / Stop Buttons
    col_btn1, col_btn2 = st.columns([2, 1])

    with col_btn1:
        if st.button("Start Battle (Manual)", type="primary", use_container_width=True, disabled=is_running):
            if is_running:
                st.warning("Elite Battle is already running!")
            else:
                ensure_data_dir()
                sub_env = os.environ.copy()
                sub_env["PYTHONIOENCODING"] = "utf-8"
                sub_env["PYTHONUTF8"] = "1"
                sub_env["PYTHONUNBUFFERED"] = "1"

                log_file = SERVICE_CONFIGS["elite"]["log_file"]
                log_handle = open(log_file, "a", encoding="utf-8", errors="replace")

                creation_flags = 0
                if sys.platform == "win32":
                    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

                script_path = resolve_script_path("elite")
                cmd = [
                    sys.executable,
                    script_path,
                    "--battles", str(battle_selection)
                ]
                selected_trainer_id = trainer_choice_map.get(trainer_selection)
                if selected_trainer_id is not None:
                    cmd.extend(["--trainer", str(selected_trainer_id)])

                proc = subprocess.Popen(
                    cmd,
                    stdout=log_handle,
                    stderr=log_handle,
                    stdin=subprocess.DEVNULL,
                    creationflags=creation_flags,
                    env=sub_env
                )
                log_handle.close()

                current_state["status"] = "running"
                current_state["pid"] = proc.pid
                current_state["target_battles"] = battle_selection
                current_state["cleared_battles"] = 0
                current_state["start_time"] = format_ist_timestamp()
                current_state["device_login_alert"] = False
                current_state["message"] = f"Started Elite Battle ({battle_selection} battles)..."
                save_service_state("elite", current_state)
                st.rerun()

    with col_btn2:
        if st.button("Stop Battle", type="secondary", use_container_width=True, disabled=not is_running):
            if is_running and current_state.get("pid"):
                stop_service_process(current_state["pid"])
                current_state["status"] = "sleep"
                current_state["pid"] = None
                current_state["message"] = "Service stopped manually by user."
                save_service_state("elite", current_state)
                st.rerun()

    st.markdown("---")
    st.markdown("#### Live Activity Logs")
    st.code(read_service_logs("elite", max_lines=35), language="text")


# ==========================================
# SERVICE UI: 3. POKEMON LEAGUE
# ==========================================
elif current_service_key == "league":
    st.title("Pokemon_league")

    # Status Display
    if is_running:
        cleared_m = current_state.get("completed_matches", 0)
        target_m = current_state.get("target_matches", 10)
        q_attempts = current_state.get("queue_attempts", 0)
        cutoff_val = current_state.get("cutoff_time", "10:30")
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Matches: {cleared_m}/{target_m} | Queues: {q_attempts})
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">PID: {current_state.get('pid')} | Started: {current_state.get('start_time')} | Cutoff: {cutoff_val} IST</p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">Pokemon League service is idle and ready.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Device Login Alert Banner
    if current_state.get("device_login_alert"):
        st.error(
            "🚨 **DEVICE LOGIN DETECTED**: You logged into the game from your mobile device! "
            "Pokemon League was automatically stopped and put into **sleep** mode to avoid session conflict. "
            "Click **Start League Run** whenever you are ready to resume."
        )

    # Load daily progress directly from pokemon_league_task.json (persists across sleep/wake)
    league_task = load_league_task()
    lt_target = int(league_task.get("daily_target", 10))
    lt_completed = int(league_task.get("completed_today", 0))
    lt_remaining = int(league_task.get("remaining_today", max(0, lt_target - lt_completed)))

    st.markdown(f"#### 🎯 Today's League Progress (Saved in `pokemon_league_task.json`): {lt_completed} / {lt_target}")
    st.progress(min(1.0, max(0.0, lt_completed / lt_target if lt_target > 0 else 1.0)))
    col_lt1, col_lt2, col_lt3 = st.columns(3)
    with col_lt1:
        st.metric("Daily Target", f"{lt_target} matches")
    with col_lt2:
        st.metric("Completed Today", f"{lt_completed} matches")
    with col_lt3:
        st.metric("Remaining Today", f"{lt_remaining} matches")

    if lt_remaining == 0:
        st.success(f"🎉 Daily League goal ({lt_target}/{lt_target}) is already completed for {league_task.get('date')}!")

    # Daily Schedule Information Banner
    next_league_dt, nxt_win_name, nxt_needed = compute_next_league_trigger(league_task)
    league_countdown = format_countdown(next_league_dt)
    sched_status_icon = "🟢 Active" if sched_league_running else "⚪ Idle"

    st.markdown(
        f"""
        <div style="background-color:#161d2b; border:1px solid #10b981; border-radius:8px; padding:14px; margin-bottom:16px;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <h4 style="color:#34d399; margin:0 0 4px 0;">⏰ Daily Auto-Schedule: Morning & Afternoon Fallback</h4>
                    <p style="color:#d1fae5; margin:0; font-size:14px;">
                        Plays remaining daily matches automatically. Every player encounter updates <b>pokemon_league_task.json</b> immediately.
                    </p>
                    <p style="color:#a7f3d0; margin:4px 0 0 0; font-size:13px;">
                        League Auto-Pilot: <b>{sched_status_icon}</b> | Next Trigger: <b>{next_league_dt.strftime('%b %d, %I:%M %p')} IST</b> ({nxt_win_name}, {nxt_needed} needed in {league_countdown})
                    </p>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    # Parameters (default target uses remaining_today from JSON when > 0)
    col_l1, col_l2 = st.columns(2)
    with col_l1:
        dynamic_match_options = sorted(set(LEAGUE_MATCH_OPTIONS + ([lt_remaining] if lt_remaining > 0 else [])))
        desired_default = lt_remaining if lt_remaining > 0 else lt_target
        default_m_idx = dynamic_match_options.index(desired_default) if desired_default in dynamic_match_options else 0
        matches_selection = st.selectbox(
            "Target Successful Matches:",
            options=dynamic_match_options,
            index=default_m_idx,
            disabled=is_running,
            help="Defaults to remaining matches left today from pokemon_league_task.json"
        )

    with col_l2:
        cutoff_selection = st.text_input(
            "Cutoff Time (24-Hour IST):",
            value=current_state.get("cutoff_time", "10:30"),
            disabled=is_running,
            help="Session stops if current time reaches or exceeds this cutoff."
        )

    # Start / Stop Buttons
    col_btn1, col_btn2 = st.columns([2, 1])

    with col_btn1:
        if st.button("Start League Run (Manual)", type="primary", use_container_width=True, disabled=is_running):
            if is_running:
                st.warning("Pokemon League is already running!")
            else:
                ensure_data_dir()
                sub_env = os.environ.copy()
                sub_env["PYTHONIOENCODING"] = "utf-8"
                sub_env["PYTHONUTF8"] = "1"
                sub_env["PYTHONUNBUFFERED"] = "1"

                log_file = SERVICE_CONFIGS["league"]["log_file"]
                log_handle = open(log_file, "a", encoding="utf-8", errors="replace")

                creation_flags = 0
                if sys.platform == "win32":
                    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

                script_path = resolve_script_path("league")
                cmd = [
                    sys.executable,
                    script_path,
                    "--matches", str(matches_selection),
                    "--cutoff", str(cutoff_selection).strip(),
                    "--window", "manual"
                ]

                proc = subprocess.Popen(
                    cmd,
                    stdout=log_handle,
                    stderr=log_handle,
                    stdin=subprocess.DEVNULL,
                    creationflags=creation_flags,
                    env=sub_env
                )
                log_handle.close()

                current_state["status"] = "running"
                current_state["pid"] = proc.pid
                current_state["target_matches"] = matches_selection
                current_state["completed_matches"] = 0
                current_state["queue_attempts"] = 0
                current_state["cutoff_time"] = cutoff_selection
                current_state["start_time"] = format_ist_timestamp()
                current_state["device_login_alert"] = False
                current_state["message"] = f"Started League run (Target: {matches_selection} matches, Cutoff: {cutoff_selection} IST)..."
                save_service_state("league", current_state)
                st.rerun()

    with col_btn2:
        if st.button("Stop League Run", type="secondary", use_container_width=True, disabled=not is_running):
            if is_running and current_state.get("pid"):
                stop_service_process(current_state["pid"])
                current_state["status"] = "sleep"
                current_state["pid"] = None
                current_state["message"] = "Pokemon League stopped manually by user."
                save_service_state("league", current_state)
                st.rerun()

    st.markdown("---")
    st.markdown("#### Live Activity Logs")
    st.code(read_service_logs("league", max_lines=35), language="text")


# ==========================================
# SERVICE UI: 4. GYM BATTLE
# ==========================================
elif current_service_key == "gym":
    st.title("Gym_battle")

    if is_running:
        cur_m = current_state.get("completed_matches", 0)
        tgt_m = current_state.get("target_matches", "Unlimited")
        cutoff_lbl = f" | Cutoff: {current_state.get('cutoff_time')} IST" if current_state.get("cutoff_time") else ""
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running ({cur_m} match(es) started | Target: {tgt_m}{cutoff_lbl})
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">PID: {current_state.get('pid')} | Started: {current_state.get('start_time')}</p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">Gym Battle service is idle and ready.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    cur_g_from = sched_gym_state.get("from_time") or sched_gym_state.get("trigger_time", "19:00")
    cur_g_to = sched_gym_state.get("to_time", "19:30")
    cur_g_skip = sched_gym_state.get("skip_days", ["Monday"])
    next_gym_dt = compute_next_run(cur_g_from, parse_skip_weekdays(cur_g_skip))
    gym_countdown = format_countdown(next_gym_dt)
    gym_sched_icon = "🟢 Active" if sched_gym_running else "⚪ Idle"

    st.markdown(
        f"""
        <div style="background-color:#161d2b; border:1px solid #f59e0b; border-radius:8px; padding:14px; margin-bottom:16px;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <h4 style="color:#fbbf24; margin:0 0 4px 0;">⏰ Daily Gym Battle Auto-Scheduler (Indefinite, Except Monday)</h4>
                    <p style="color:#fde68a; margin:0; font-size:14px;">
                        Runs <b>indefinite Gym battles</b> continuously from <b>{cur_g_from} to {cur_g_to} IST</b> — automatically skipping <b>{', '.join(cur_g_skip) if cur_g_skip else 'None'}</b>.
                    </p>
                    <p style="color:#fcd34d; margin:4px 0 0 0; font-size:13px;">
                        Gym Scheduler: <b>{gym_sched_icon}</b> | Next Trigger: <b>{next_gym_dt.strftime('%a, %b %d at %I:%M %p')} IST</b> (in {gym_countdown})
                    </p>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    col_g1, col_g2, col_g3 = st.columns(3)
    with col_g1:
        gym_run_type = st.selectbox(
            "Run Type:",
            options=["Indefinite (Until Cutoff)", "Fixed Matches"],
            index=0,
            disabled=is_running,
            key="manual_gym_run_type"
        )
    with col_g2:
        if gym_run_type == "Indefinite (Until Cutoff)":
            gym_cutoff_sel = st.text_input(
                "Cutoff Time (IST):",
                value=cur_g_to,
                disabled=is_running,
                key="manual_gym_cutoff",
                help="24-hr IST cutoff time (e.g. 19:30)"
            )
            gym_matches_sel = 10
        else:
            cur_gym_matches = current_state.get("target_matches", 10)
            g_idx = GYM_MATCH_OPTIONS.index(cur_gym_matches) if cur_gym_matches in GYM_MATCH_OPTIONS else 1
            gym_matches_sel = st.selectbox(
                "Target Matches:",
                options=GYM_MATCH_OPTIONS,
                index=g_idx,
                disabled=is_running,
                key="manual_gym_matches"
            )
            gym_cutoff_sel = None
    with col_g3:
        gym_mode_sel = st.selectbox(
            "Execution Mode:",
            options=["pipelined", "sequential"],
            index=0,
            disabled=is_running,
            key="manual_gym_mode",
            help="Uses exact Gym_battle.py logic (pipelined default)"
        )

    st.markdown("---")
    col_gbtn1, col_gbtn2 = st.columns([2, 1])

    with col_gbtn1:
        if st.button("Start Gym Run", type="primary", use_container_width=True, disabled=is_running):
            if gym_run_type == "Indefinite (Until Cutoff)" and not is_valid_hhmm(gym_cutoff_sel or ""):
                st.error("Please enter a valid 24-hour cutoff time (HH:MM, e.g. 19:30).")
            else:
                ensure_data_dir()
                sub_env = os.environ.copy()
                sub_env["PYTHONIOENCODING"] = "utf-8"
                sub_env["PYTHONUTF8"] = "1"
                sub_env["PYTHONUNBUFFERED"] = "1"

                log_file = SERVICE_CONFIGS["gym"]["log_file"]
                log_handle = open(log_file, "a", encoding="utf-8", errors="replace")

                creation_flags = 0
                if sys.platform == "win32":
                    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

                script_path = resolve_script_path("gym")
                if gym_run_type == "Indefinite (Until Cutoff)":
                    hh, mm = gym_cutoff_sel.strip().split(":")
                    clean_cut = f"{int(hh):02d}:{int(mm):02d}"
                    cmd = [sys.executable, script_path, "--cutoff", clean_cut, "--mode", gym_mode_sel]
                    target_val = "Unlimited"
                    cut_val = clean_cut
                    msg_val = f"Started indefinite Gym Battle ({gym_mode_sel}, until {clean_cut} IST)..."
                else:
                    cmd = [sys.executable, script_path, "--matches", str(gym_matches_sel), "--mode", gym_mode_sel]
                    target_val = gym_matches_sel
                    cut_val = None
                    msg_val = f"Started Gym Battle run ({gym_mode_sel}, {gym_matches_sel} matches)..."

                proc = subprocess.Popen(
                    cmd,
                    stdout=log_handle,
                    stderr=log_handle,
                    stdin=subprocess.DEVNULL,
                    creationflags=creation_flags,
                    env=sub_env
                )
                log_handle.close()

                current_state["status"] = "running"
                current_state["pid"] = proc.pid
                current_state["target_matches"] = target_val
                current_state["completed_matches"] = 0
                current_state["cutoff_time"] = cut_val
                current_state["mode"] = gym_mode_sel
                current_state["start_time"] = format_ist_timestamp()
                current_state["device_login_alert"] = False
                current_state["message"] = msg_val
                save_service_state("gym", current_state)
                st.rerun()

    with col_gbtn2:
        if st.button("Stop Gym Run", type="secondary", use_container_width=True, disabled=not is_running):
            if is_running and current_state.get("pid"):
                stop_service_process(current_state["pid"])
                current_state["status"] = "sleep"
                current_state["pid"] = None
                current_state["message"] = "Gym Battle stopped manually by user."
                save_service_state("gym", current_state)
                st.rerun()

    st.markdown("---")
    st.markdown("#### Live Activity Logs")
    st.code(read_service_logs("gym", max_lines=35), language="text")


# ==========================================
# SERVICE UI: 5. BATTLE CENTER
# ==========================================
elif current_service_key == "battle_center":
    st.title("Battle_Center")

    bc_phase = current_state.get("phase", "idle")
    bc_completed = current_state.get("completed_matches", 0)
    bc_target = current_state.get("target_matches", 3)
    bc_cur_match = current_state.get("current_match", 0)
    bc_max_pts = current_state.get("current_max_points", 0)
    bc_refreshes = current_state.get("refresh_count", 0)
    bc_hunt_rem = current_state.get("hunt_remaining_sec", 0)

    if is_running:
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Match {bc_cur_match}/{bc_target} | Phase: {bc_phase} | Max Seen: +{bc_max_pts} pts)
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">
                    PID: {current_state.get('pid')} | Refreshes: {bc_refreshes} | Hunt Remaining: {bc_hunt_rem}s | Completed: {bc_completed}/{bc_target}
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">Battle Center Best-Point service is idle and ready.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    if current_state.get("device_login_alert"):
        st.error(
            "🚨 **DEVICE LOGIN DETECTED**: You logged into the game from your mobile device! "
            "Battle Center was automatically stopped and put into **sleep** mode to avoid session conflict."
        )

    cur_bc_time = sched_bc_state.get("trigger_time", "21:50")
    cur_bc_matches = sched_bc_state.get("target_matches", 3)
    cur_bc_hunt = sched_bc_state.get("hunt_minutes", 6)
    next_bc_dt = compute_next_run(cur_bc_time)
    bc_countdown = format_countdown(next_bc_dt)
    bc_sched_icon = "🟢 Active" if sched_bc_running else "⚪ Idle"

    st.markdown(
        f"""
        <div style="background-color:#161d2b; border:1px solid #a855f7; border-radius:8px; padding:14px; margin-bottom:16px;">
            <div style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <h4 style="color:#c084fc; margin:0 0 4px 0;">⏰ Daily Battle Center Best-Point Auto-Scheduler</h4>
                    <p style="color:#e9d5ff; margin:0; font-size:14px;">
                        Fires daily at <b>{cur_bc_time} IST</b> ({cur_bc_matches} best-point matches | {cur_bc_hunt}-min max-point hunt &amp; 5-min cooldown per match).
                    </p>
                    <p style="color:#d8b4fe; margin:4px 0 0 0; font-size:13px;">
                        Battle Center Scheduler: <b>{bc_sched_icon}</b> | Next Trigger: <b>{next_bc_dt.strftime('%b %d, %I:%M %p')} IST</b> (in {bc_countdown})
                    </p>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    col_bm1, col_bm2, col_bm3 = st.columns(3)
    with col_bm1:
        st.metric("Completed Matches", f"{bc_completed} / {bc_target}")
    with col_bm2:
        st.metric("Current Max Seen", f"+{bc_max_pts} pts" if bc_max_pts else "—")
    with col_bm3:
        st.metric("Refreshes Done", f"{bc_refreshes}")

    last_opps = current_state.get("last_opponents", [])
    if last_opps:
        with st.expander("🔎 Latest Refreshed Rivals (Cmd 1602)", expanded=is_running):
            for opp in last_opps:
                st.markdown(
                    f"- **Slot [{opp.get('slot')}]** `{opp.get('name')}` — Lv.{opp.get('level')} | "
                    f"Power `{opp.get('power', 0):,}` | **+{opp.get('points')} Points**"
                )

    matches_log = current_state.get("matches_log", [])
    if matches_log:
        with st.expander("🏆 Completed Matches Log (Last Run)", expanded=True):
            for entry in matches_log:
                st.markdown(
                    f"- **Match #{entry.get('match')}**: vs `{entry.get('name')}` (Slot {entry.get('slot')}, "
                    f"Lv.{entry.get('level')}, Power `{entry.get('power', 0):,}`) -> **+{entry.get('points')} pts** "
                    f"(Max hunted: +{entry.get('max_seen')} pts, {entry.get('refreshes')} refreshes) at `{entry.get('time')}`"
                )

    st.markdown("#### Manual Run Settings")
    col_bc1, col_bc2 = st.columns(2)
    with col_bc1:
        cur_m_sel = current_state.get("target_matches", 3)
        m_idx = BATTLE_CENTER_MATCH_OPTIONS.index(cur_m_sel) if cur_m_sel in BATTLE_CENTER_MATCH_OPTIONS else 2
        bc_matches_sel = st.selectbox(
            "Target Matches:",
            options=BATTLE_CENTER_MATCH_OPTIONS,
            index=m_idx,
            disabled=is_running,
            key="manual_bc_matches"
        )
    with col_bc2:
        cur_h_sel = int(current_state.get("hunt_minutes", 6))
        h_idx = BATTLE_CENTER_HUNT_OPTIONS.index(cur_h_sel) if cur_h_sel in BATTLE_CENTER_HUNT_OPTIONS else 5
        bc_hunt_sel = st.selectbox(
            "Max-Point Hunt Window (Minutes):",
            options=BATTLE_CENTER_HUNT_OPTIONS,
            index=h_idx,
            disabled=is_running,
            key="manual_bc_hunt",
            help="Scouts highest +points for this duration (covers 5-min Challenge CD), then snipes >= max seen."
        )

    st.markdown("---")
    col_bbtn1, col_bbtn2 = st.columns([2, 1])

    with col_bbtn1:
        if st.button("Start Battle Center Run", type="primary", use_container_width=True, disabled=is_running):
            ensure_data_dir()
            sub_env = os.environ.copy()
            sub_env["PYTHONIOENCODING"] = "utf-8"
            sub_env["PYTHONUTF8"] = "1"
            sub_env["PYTHONUNBUFFERED"] = "1"

            log_file = SERVICE_CONFIGS["battle_center"]["log_file"]
            log_handle = open(log_file, "a", encoding="utf-8", errors="replace")

            creation_flags = 0
            if sys.platform == "win32":
                creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

            script_path = resolve_script_path("battle_center")
            cmd = [
                sys.executable,
                script_path,
                "--matches", str(bc_matches_sel),
                "--hunt-minutes", str(bc_hunt_sel),
            ]
            proc = subprocess.Popen(
                cmd,
                stdout=log_handle,
                stderr=log_handle,
                stdin=subprocess.DEVNULL,
                creationflags=creation_flags,
                env=sub_env
            )
            log_handle.close()

            current_state["status"] = "running"
            current_state["pid"] = proc.pid
            current_state["target_matches"] = bc_matches_sel
            current_state["completed_matches"] = 0
            current_state["hunt_minutes"] = bc_hunt_sel
            current_state["phase"] = "starting"
            current_state["current_match"] = 1
            current_state["current_max_points"] = 0
            current_state["refresh_count"] = 0
            current_state["matches_log"] = []
            current_state["start_time"] = format_ist_timestamp()
            current_state["device_login_alert"] = False
            current_state["message"] = f"Started Battle Center Best-Point run ({bc_matches_sel} matches, {bc_hunt_sel}-min hunt)..."
            save_service_state("battle_center", current_state)
            st.rerun()

    with col_bbtn2:
        if st.button("Stop Battle Center", type="secondary", use_container_width=True, disabled=not is_running):
            if is_running and current_state.get("pid"):
                stop_service_process(current_state["pid"])
                current_state["status"] = "sleep"
                current_state["phase"] = "idle"
                current_state["pid"] = None
                current_state["message"] = "Battle Center stopped manually by user."
                save_service_state("battle_center", current_state)
                st.rerun()

    st.markdown("---")
    st.markdown("#### Live Activity Logs")
    st.code(read_service_logs("battle_center", max_lines=35), language="text")


# ==========================================
# SERVICE UI: 5b. VICTORY ROAD
# ==========================================
elif current_service_key == "victory_road":
    st.title("Victory_Road")
    st.caption("Checks undefeated stages -> clears & claims chests; if all 15 cleared -> resets once, clears all 15, and claims all chests.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Status", "🟢 running" if is_running else "⚪ sleep")
    c2.metric("Current Stage", f"{current_state.get('current_stage', 0)} / 15")
    c3.metric("Stages Cleared", str(current_state.get("stages_cleared", 0)))
    c4.metric("Chests Claimed", str(current_state.get("chests_claimed", 0)))

    st.info(f"**Message:** {current_state.get('message', 'Idle')}")
    st.caption(f"Last Run: {current_state.get('last_run') or 'None recorded yet'}")

    col_vbtn1, col_vbtn2 = st.columns(2)
    with col_vbtn1:
        if st.button("Start Victory Road", type="primary", use_container_width=True, disabled=is_running):
            ensure_data_dir()
            sub_env = os.environ.copy()
            sub_env["PYTHONIOENCODING"] = "utf-8"
            sub_env["PYTHONUTF8"] = "1"
            sub_env["PYTHONUNBUFFERED"] = "1"

            log_file = SERVICE_CONFIGS["victory_road"]["log_file"]
            log_handle = open(log_file, "a", encoding="utf-8", errors="replace")

            creation_flags = 0
            if sys.platform == "win32":
                creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

            script_path = resolve_script_path("victory_road")
            proc = subprocess.Popen(
                [sys.executable, script_path],
                stdout=log_handle,
                stderr=log_handle,
                stdin=subprocess.DEVNULL,
                creationflags=creation_flags,
                env=sub_env,
            )
            log_handle.close()

            current_state["status"] = "running"
            current_state["pid"] = proc.pid
            current_state["phase"] = "starting"
            current_state["start_time"] = format_ist_timestamp()
            current_state["message"] = "Started Victory Road automation..."
            save_service_state("victory_road", current_state)
            st.rerun()

    with col_vbtn2:
        if st.button("Stop Victory Road", type="secondary", use_container_width=True, disabled=not is_running):
            if is_running and current_state.get("pid"):
                stop_service_process(current_state["pid"])
                current_state["status"] = "sleep"
                current_state["phase"] = "idle"
                current_state["pid"] = None
                current_state["message"] = "Victory Road stopped manually by user."
                save_service_state("victory_road", current_state)
                st.rerun()

    st.markdown("---")
    st.markdown("#### Live Activity Logs")
    st.code(read_service_logs("victory_road", max_lines=35), language="text")


# ==========================================
# SERVICE UI: 6. DAILY SCHEDULERS
# ==========================================
else:
    st.title("Daily_Schedulers")

    sched_league_state = load_service_state("scheduler_league")
    sched_elite_state = load_service_state("scheduler_elite")
    sched_mail_state = load_service_state("scheduler_mail")
    sched_gym_state = load_service_state("scheduler_gym")
    sched_bc_state = load_service_state("scheduler_battle_center")
    sched_vr_state = load_service_state("scheduler_victory_road")
    sched_league_running = (sched_league_state.get("status") == "running")
    sched_elite_running = (sched_elite_state.get("status") == "running")
    sched_mail_running = (sched_mail_state.get("status") == "running")
    sched_gym_running = (sched_gym_state.get("status") == "running")
    sched_bc_running = (sched_bc_state.get("status") == "running")
    sched_vr_running = (sched_vr_state.get("status") == "running")

    # Load daily league task data
    league_task = load_league_task()
    l_target = league_task.get("daily_target", 10)
    l_completed = league_task.get("completed_today", 0)
    l_remaining = league_task.get("remaining_today", 10)
    l_is_complete = (l_remaining == 0)

    # Compute next upcoming league run
    nxt_l_dt, nxt_l_win, nxt_l_needed = compute_next_league_trigger(league_task)
    countdown_l = format_countdown(nxt_l_dt)

    next_e_dt = compute_next_run(sched_elite_state.get("trigger_time", "21:32"))
    countdown_e = format_countdown(next_e_dt)

    # -------------------------------------------------------------
    # SECTION 1: POKEMON LEAGUE DAILY AUTO-PILOT & TASK TRACKER
    # -------------------------------------------------------------
    st.markdown("## 🏆 Pokemon League Daily Auto-Pilot")

    # Status Banner
    if sched_league_running:
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (League Auto-Pilot Active)
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">
                    PID: {sched_league_state.get('pid')} | Next Run: {nxt_l_dt.strftime('%b %d, %I:%M %p')} IST ({nxt_l_win} window in {countdown_l})
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep (League Auto-Pilot Idle)
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">The Pokemon League daily scheduler is idle. Configure schedule below and click Start.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Daily Goal Progress Card
    progress_val = min(1.0, max(0.0, l_completed / l_target if l_target > 0 else 1.0))
    st.markdown(f"#### 🎯 Today's Task Progress: {l_completed} / {l_target} Matches")
    st.progress(progress_val)

    col_st1, col_st2, col_st3 = st.columns(3)
    with col_st1:
        st.metric("Daily Target", f"{l_target} matches")
    with col_st2:
        st.metric("Completed Today", f"{l_completed} matches")
    with col_st3:
        st.metric("Remaining Today", f"{l_remaining} matches")

    if l_is_complete:
        st.success(f"🎉 **Daily Goal Achieved!** All {l_target} matches have been successfully cleared for today ({league_task.get('date')}).")
    else:
        st.info(f"⚡ **In Progress:** Need {l_remaining} more matches today. Auto-Pilot will use the afternoon fallback if not finished in the morning.")

    # Dual-Window Schedule Breakdown
    st.markdown("#### Schedule Windows & Daily Settings")

    m_win_data = league_task.get("morning_window", {})
    a_win_data = league_task.get("afternoon_window", {})

    col_w1, col_w2 = st.columns(2)
    with col_w1:
        st.markdown("**🌅 Primary Morning Window**")
        col_m_from, col_m_to = st.columns(2)
        with col_m_from:
            cur_mf = m_win_data.get("from", "09:30")
            mf_input = st.text_input("Start (IST):", value=cur_mf, disabled=sched_league_running, key="mf_in", help="Morning start time (24-hr)")
        with col_m_to:
            cur_mt = m_win_data.get("to", "10:30")
            mt_input = st.text_input("Cutoff (IST):", value=cur_mt, disabled=sched_league_running, key="mt_in", help="Morning cutoff time (24-hr)")

        m_status = m_win_data.get("status", "pending")
        m_cleared = m_win_data.get("matches_cleared", 0)
        st.caption(f"Status: **{m_status.upper()}** ({m_cleared} matches cleared this morning)")

    with col_w2:
        st.markdown("**🌇 Afternoon Fallback Window**")
        col_a_from, col_a_to = st.columns(2)
        with col_a_from:
            cur_af = a_win_data.get("from", "16:30")
            af_input = st.text_input("Start (IST):", value=cur_af, disabled=sched_league_running, key="af_in", help="Afternoon fallback start (24-hr)")
        with col_a_to:
            cur_at = a_win_data.get("to", "17:30")
            at_input = st.text_input("Cutoff (IST):", value=cur_at, disabled=sched_league_running, key="at_in", help="Afternoon fallback cutoff (24-hr)")

        a_status = a_win_data.get("status", "pending")
        a_cleared = a_win_data.get("matches_cleared", 0)
        st.caption(f"Status: **{a_status.upper()}** ({a_cleared} matches cleared in afternoon)")

    col_target_sel, col_save_btn = st.columns([1.5, 2])
    with col_target_sel:
        target_idx = LEAGUE_MATCH_OPTIONS.index(l_target) if l_target in LEAGUE_MATCH_OPTIONS else 1
        new_target_choice = st.selectbox(
            "Daily Match Target:",
            options=LEAGUE_MATCH_OPTIONS,
            index=target_idx,
            disabled=sched_league_running,
            key="league_target_choice"
        )

    with col_save_btn:
        st.write("")
        st.write("")
        if st.button("💾 Save League Schedule Settings", use_container_width=True, disabled=sched_league_running):
            if ":" in mf_input and ":" in mt_input and ":" in af_input and ":" in at_input:
                updated_task = update_league_task_settings(
                    morning_from=mf_input,
                    morning_to=mt_input,
                    afternoon_from=af_input,
                    afternoon_to=at_input,
                    daily_target=new_target_choice
                )
                sched_league_state["from_time"] = mf_input.strip()
                sched_league_state["to_time"] = mt_input.strip()
                sched_league_state["afternoon_from"] = af_input.strip()
                sched_league_state["afternoon_to"] = at_input.strip()
                sched_league_state["target_matches"] = new_target_choice
                nxt_d, _, _ = compute_next_league_trigger(updated_task)
                sched_league_state["next_run"] = format_ist_timestamp(nxt_d)
                save_service_state("scheduler_league", sched_league_state)
                st.success("Schedule settings and Pokemon League task configuration saved!")
                st.rerun()
            else:
                st.error("Please enter valid 24-hr times in HH:MM format.")

    st.caption(
        f"📅 **Next Trigger:** {nxt_l_dt.strftime('%b %d, %Y at %I:%M %p')} IST ({nxt_l_win} window in {countdown_l}) | "
        f"**Target for Run:** {nxt_l_needed} matches"
    )

    # Start / Stop League Auto-Pilot
    col_lbtn1, col_lbtn2 = st.columns([2, 1])

    with col_lbtn1:
        if st.button("▶️ Start League Auto-Pilot", type="primary", use_container_width=True, disabled=sched_league_running):
            start_scheduler_process("scheduler_league")
            st.rerun()

    with col_lbtn2:
        if st.button("⏹️ Stop League Auto-Pilot", type="secondary", use_container_width=True, disabled=not sched_league_running):
            stop_scheduler_process("scheduler_league")
            st.rerun()

    # History Expander
    hist = league_task.get("history", [])
    with st.expander("📜 Pokemon League Task History (Past Days)", expanded=False):
        if not hist:
            st.write("No past days recorded yet. Today's progress will archive when tomorrow begins.")
        else:
            for h in hist:
                status_icon = "✅" if h.get("daily_status") == "completed" else "⚠️"
                st.markdown(
                    f"- **{h.get('date')}:** {status_icon} **{h.get('completed_today')}/{h.get('daily_target')}** matches cleared "
                    f"(Morning: {h.get('morning_cleared', 0)}, Afternoon: {h.get('afternoon_cleared', 0)})"
                )

    with st.expander("📄 League Auto-Pilot Logs", expanded=False):
        st.code(read_service_logs("scheduler_league", max_lines=35), language="text")

    st.markdown("---")

    # -------------------------------------------------------------
    # SECTION 2: ELITE BATTLE DAILY SCHEDULER
    # -------------------------------------------------------------
    st.markdown("## 🛡️ Elite Battle Daily Scheduler")

    if sched_elite_running:
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Elite Battle Scheduler Active)
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">
                    PID: {sched_elite_state.get('pid')} | Daily Trigger: {sched_elite_state.get('trigger_time', '21:32')} IST | Battles: {sched_elite_state.get('target_battles', 3)}
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep (Elite Scheduler Idle)
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">The Elite Battle daily scheduler is idle. Configure trigger time below and click Start.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Elite Settings
    st.markdown("#### Schedule Settings (Trigger Time & Battles)")
    col_et, col_eb = st.columns([2, 1.2])

    with col_et:
        cur_etime = sched_elite_state.get("trigger_time", "21:32")
        etime_input = st.text_input(
            "Trigger Time (IST):",
            value=cur_etime,
            disabled=sched_elite_running,
            help="Daily trigger time in 24-hr format (e.g. 21:32)"
        )

    with col_eb:
        cur_ebattles = sched_elite_state.get("target_battles", 3)
        ebattle_idx = ELITE_BATTLE_OPTIONS.index(cur_ebattles) if cur_ebattles in ELITE_BATTLE_OPTIONS else 2
        ebattles_choice = st.selectbox(
            "Target Battles:",
            options=ELITE_BATTLE_OPTIONS,
            index=ebattle_idx,
            disabled=sched_elite_running,
            help="Number of challenger battles"
        )

    # Save Settings Button
    if st.button("💾 Save Elite Schedule Settings", use_container_width=True, disabled=sched_elite_running):
        clean_etime = etime_input.strip()
        if ":" in clean_etime:
            sched_elite_state["trigger_time"] = clean_etime
            sched_elite_state["target_battles"] = ebattles_choice
            nxt = compute_next_run(clean_etime)
            sched_elite_state["next_run"] = format_ist_timestamp(nxt)
            sched_elite_state["message"] = f"Settings saved: Daily {clean_etime} IST (Battles: {ebattles_choice})."
            save_service_state("scheduler_elite", sched_elite_state)
            st.success(f"Elite Battle schedule saved! Daily at {clean_etime} IST (Next run: {sched_elite_state['next_run']})")
            st.rerun()
        else:
            st.error("Please provide a valid time in 24-hour HH:MM format (e.g. 21:32).")

    # Elite Next Run Info Box
    st.caption(
        f"📅 **Next Scheduled Run:** {next_e_dt.strftime('%b %d, %Y at %I:%M %p')} IST (in {countdown_e}) | "
        f"**Last Run:** {sched_elite_state.get('last_run') or 'None recorded yet'}"
    )

    # Start / Stop Elite Scheduler
    col_ebtn1, col_ebtn2 = st.columns([2, 1])

    with col_ebtn1:
        if st.button("▶️ Start Elite Scheduler", type="primary", use_container_width=True, disabled=sched_elite_running):
            start_scheduler_process("scheduler_elite")
            st.rerun()

    with col_ebtn2:
        if st.button("⏹️ Stop Elite Scheduler", type="secondary", use_container_width=True, disabled=not sched_elite_running):
            stop_scheduler_process("scheduler_elite")
            st.rerun()

    with st.expander("📄 Elite Scheduler Logs", expanded=False):
        st.code(read_service_logs("scheduler_elite", max_lines=35), language="text")

    st.markdown("---")

    # -------------------------------------------------------------
    # SECTION 3: MAIL AUTO-CLAIMER DAILY SCHEDULER
    # -------------------------------------------------------------
    st.markdown("## 📬 Mail Auto-Claimer (One-Click Claim All)")

    next_m_dt = compute_next_run(sched_mail_state.get("trigger_time", "21:45"))
    countdown_m = format_countdown(next_m_dt)

    if sched_mail_running:
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Mail Auto-Claimer Active)
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">
                    PID: {sched_mail_state.get('pid')} | Daily Trigger: {sched_mail_state.get('trigger_time', '21:45')} IST
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            """
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep (Mail Auto-Claimer Idle)
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">The Mail Auto-Claimer daily scheduler is idle. Configure trigger time below and click Start.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    # Mail Settings
    st.markdown("#### Schedule Settings (Daily Trigger Time)")
    col_mt, col_msave = st.columns([2, 1.5])
    with col_mt:
        cur_mtime = sched_mail_state.get("trigger_time", "21:45")
        mtime_input = st.text_input(
            "Trigger Time (IST):",
            value=cur_mtime,
            disabled=sched_mail_running,
            key="mtime_input",
            help="Daily time to claim all mailbox rewards in 24-hr format (e.g. 21:45)"
        )
    with col_msave:
        st.write("")
        st.write("")
        if st.button("💾 Save Mail Claim Schedule", use_container_width=True, disabled=sched_mail_running):
            clean_mtime = mtime_input.strip()
            if ":" in clean_mtime:
                sched_mail_state["trigger_time"] = clean_mtime
                nxt = compute_next_run(clean_mtime)
                sched_mail_state["next_run"] = format_ist_timestamp(nxt)
                sched_mail_state["message"] = f"Settings saved: Daily {clean_mtime} IST."
                save_service_state("scheduler_mail", sched_mail_state)
                st.success(f"Mail Claim schedule saved! Daily at {clean_mtime} IST (Next run: {sched_mail_state['next_run']})")
                st.rerun()
            else:
                st.error("Please provide a valid time in 24-hour HH:MM format (e.g. 21:45).")

    st.caption(
        f"📅 **Next Scheduled Run:** {next_m_dt.strftime('%b %d, %Y at %I:%M %p')} IST (in {countdown_m}) | "
        f"**Last Claim:** {sched_mail_state.get('last_run') or 'None recorded yet'}"
    )

    # Start / Stop Mail Scheduler & Manual Trigger
    col_mbtn1, col_mbtn2, col_mbtn3 = st.columns([1.5, 1.5, 2])
    with col_mbtn1:
        if st.button("▶️ Start Mail Scheduler", type="primary", use_container_width=True, disabled=sched_mail_running):
            start_scheduler_process("scheduler_mail")
            st.rerun()

    with col_mbtn2:
        if st.button("⏹️ Stop Mail Scheduler", type="secondary", use_container_width=True, disabled=not sched_mail_running):
            stop_scheduler_process("scheduler_mail")
            st.rerun()

    with col_mbtn3:
        if st.button("⚡ Claim All Mail Now", use_container_width=True):
            ensure_data_dir()
            sub_env = os.environ.copy()
            sub_env["PYTHONIOENCODING"] = "utf-8"
            sub_env["PYTHONUTF8"] = "1"
            sub_env["PYTHONUNBUFFERED"] = "1"
            log_file = SERVICE_CONFIGS["mail"]["log_file"]
            log_handle = open(log_file, "a", encoding="utf-8", errors="replace")
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
            script_path = resolve_script_path("mail")
            cmd = [sys.executable, script_path]
            proc = subprocess.Popen(cmd, stdout=log_handle, stderr=log_handle, stdin=subprocess.DEVNULL, creationflags=creation_flags, env=sub_env)
            log_handle.close()
            st.success("Manual Claim All Mail request triggered!")
            time.sleep(1)
            st.rerun()

    with st.expander("📄 Mail Auto-Claimer Logs", expanded=False):
        st.code(read_service_logs("scheduler_mail", max_lines=35), language="text")

    st.markdown("---")

    # -------------------------------------------------------------
    # SECTION 4: GYM BATTLE DAILY SCHEDULER (INDEFINITE, EXCEPT MONDAY)
    # -------------------------------------------------------------
    st.markdown("## 🥊 Gym Battle Daily Scheduler (Indefinite, Except Monday)")

    cur_g_from = sched_gym_state.get("from_time") or sched_gym_state.get("trigger_time", "19:00")
    cur_g_to = sched_gym_state.get("to_time", "19:30")
    cur_g_skip = sched_gym_state.get("skip_days", ["Monday"])
    next_g_dt = compute_next_run(cur_g_from, parse_skip_weekdays(cur_g_skip))
    countdown_g = format_countdown(next_g_dt)

    if sched_gym_running:
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Gym Battle Scheduler Active)
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">
                    PID: {sched_gym_state.get('pid')} | Window: {cur_g_from} – {cur_g_to} IST (Indefinite) | Except: {', '.join(cur_g_skip) if cur_g_skip else 'None'}
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            f"""
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep (Gym Battle Scheduler Idle)
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">Runs Gym Battle indefinitely from <b>{cur_g_from} to {cur_g_to} IST</b> daily, automatically skipping Monday.</p>
            </div>
            """,
            unsafe_allow_html=True
        )

    st.markdown("#### Schedule Window Settings (Editable Anytime)")
    col_gf, col_gt, col_gsave = st.columns([1.4, 1.4, 1.4])

    with col_gf:
        gfrom_input = st.text_input(
            "From Time (IST):",
            value=cur_g_from,
            key="gfrom_input",
            help="Daily start time in 24-hr format (e.g. 19:00 for 7:00 PM)"
        )

    with col_gt:
        gto_input = st.text_input(
            "To / Cutoff Time (IST):",
            value=cur_g_to,
            key="gto_input",
            help="Daily cutoff time in 24-hr format (e.g. 19:30 for 7:30 PM)"
        )

    with col_gsave:
        st.write("")
        st.write("")
        if st.button("💾 Save Gym Schedule", use_container_width=True):
            clean_gf = gfrom_input.strip()
            clean_gt = gto_input.strip()
            if is_valid_hhmm(clean_gf) and is_valid_hhmm(clean_gt):
                fh, fm = clean_gf.split(":")
                th, tm = clean_gt.split(":")
                clean_gf = f"{int(fh):02d}:{int(fm):02d}"
                clean_gt = f"{int(th):02d}:{int(tm):02d}"
                if (int(fh), int(fm)) >= (int(th), int(tm)):
                    st.error("From Time must be earlier than To / Cutoff Time (e.g. 19:00 to 19:30).")
                else:
                    skip_days = ["Monday"]
                    nxt = compute_next_run(clean_gf, parse_skip_weekdays(skip_days))
                    sched_gym_state["from_time"] = clean_gf
                    sched_gym_state["to_time"] = clean_gt
                    sched_gym_state["skip_days"] = skip_days
                    sched_gym_state["next_run"] = format_ist_timestamp(nxt)
                    sched_gym_state["message"] = (
                        f"Settings saved: Indefinite {clean_gf}–{clean_gt} IST | Except: Monday."
                    )
                    save_service_state("scheduler_gym", sched_gym_state)
                    st.success(
                        f"Gym Battle window saved! Indefinite {clean_gf}–{clean_gt} IST except Monday "
                        f"(Next run: {sched_gym_state['next_run']})"
                    )
                    st.rerun()
            else:
                st.error("Please provide valid 24-hour times in HH:MM format (e.g. 19:00 and 19:30).")

    st.caption(
        f"♾️ **Mode:** Indefinite matches ({cur_g_from} → {cur_g_to} IST) | "
        f"🚫 **Excluded Day:** Monday | "
        f"📅 **Next Run:** {next_g_dt.strftime('%a, %b %d, %Y at %I:%M %p')} IST (in {countdown_g}) | "
        f"**Last Run:** {sched_gym_state.get('last_run') or 'None recorded yet'}"
    )

    col_gbtn1, col_gbtn2, col_gbtn3 = st.columns([1.5, 1.5, 2])
    with col_gbtn1:
        if st.button("▶️ Start Gym Scheduler", type="primary", use_container_width=True, disabled=sched_gym_running):
            start_scheduler_process("scheduler_gym")
            st.rerun()

    with col_gbtn2:
        if st.button("⏹️ Stop Gym Scheduler", type="secondary", use_container_width=True, disabled=not sched_gym_running):
            stop_scheduler_process("scheduler_gym")
            st.rerun()

    with col_gbtn3:
        if st.button("⚡ Run Gym Window Now", use_container_width=True, disabled=gym_running):
            ensure_data_dir()
            sub_env = os.environ.copy()
            sub_env["PYTHONIOENCODING"] = "utf-8"
            sub_env["PYTHONUTF8"] = "1"
            sub_env["PYTHONUNBUFFERED"] = "1"
            log_file = SERVICE_CONFIGS["gym"]["log_file"]
            log_handle = open(log_file, "a", encoding="utf-8", errors="replace")
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
            script_path = resolve_script_path("gym")
            t_val = sched_gym_state.get("to_time", "19:30")
            cmd = [sys.executable, script_path, "--cutoff", str(t_val)]
            proc = subprocess.Popen(cmd, stdout=log_handle, stderr=log_handle, stdin=subprocess.DEVNULL, creationflags=creation_flags, env=sub_env)
            log_handle.close()
            gym_state["status"] = "running"
            gym_state["pid"] = proc.pid
            gym_state["target_matches"] = "Unlimited"
            gym_state["cutoff_time"] = t_val
            gym_state["start_time"] = format_ist_timestamp()
            save_service_state("gym", gym_state)
            st.success(f"Manual indefinite Gym Battle run triggered (until {t_val} IST)!")
            time.sleep(1)
            st.rerun()

    with st.expander("📄 Gym Scheduler Logs", expanded=False):
        st.code(read_service_logs("scheduler_gym", max_lines=35), language="text")

    st.markdown("---")

    # -------------------------------------------------------------
    # SECTION 5: BATTLE CENTER BEST-POINT DAILY SCHEDULER
    # -------------------------------------------------------------
    st.markdown("## 🏟️ Battle Center Best-Point Scheduler (Daily 9:50 PM IST)")

    cur_bc_t = sched_bc_state.get("trigger_time", "21:50")
    cur_bc_m = sched_bc_state.get("target_matches", 3)
    cur_bc_h = int(sched_bc_state.get("hunt_minutes", 6))
    next_bc_dt = compute_next_run(cur_bc_t)
    countdown_bc = format_countdown(next_bc_dt)

    if sched_bc_running:
        st.markdown(
            f"""
            <div style="background-color:#0e2a18; border:2px solid #28a745; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#28a745; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#28a745; border-radius:50%; margin-right:10px;"></span>
                    Status: running (Battle Center Scheduler Active)
                </h3>
                <p style="color:#a5d6a7; margin:5px 0 0 22px; font-size:14px;">
                    PID: {sched_bc_state.get('pid')} | Daily Trigger: {cur_bc_t} IST | Matches: {cur_bc_m} | Hunt Window: {cur_bc_h} min
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )
    else:
        st.markdown(
            f"""
            <div style="background-color:#1c2024; border:1px solid #495057; border-radius:8px; padding:12px; margin-bottom:15px;">
                <h3 style="color:#ced4da; margin:0; display:flex; align-items:center;">
                    <span style="display:inline-block; width:12px; height:12px; background-color:#6c757d; border-radius:50%; margin-right:10px;"></span>
                    Status: sleep (Battle Center Scheduler Idle)
                </h3>
                <p style="color:#adb5bd; margin:5px 0 0 22px; font-size:14px;">
                    Plays {cur_bc_m} best-point Battle Center matches daily at <b>{cur_bc_t} IST</b> ({cur_bc_h}-min hunt + 5-min CD).
                </p>
            </div>
            """,
            unsafe_allow_html=True
        )

    st.markdown("#### Schedule Settings (Daily Trigger Time, Matches & Hunt Window)")
    col_bct, col_bcm, col_bch, col_bcsave = st.columns([1.2, 1.0, 1.0, 1.3])

    with col_bct:
        bctime_input = st.text_input(
            "Trigger Time (IST):",
            value=cur_bc_t,
            key="bctime_input",
            help="Daily start time in 24-hr format (default: 21:50 for 9:50 PM IST)"
        )
    with col_bcm:
        bcm_idx = BATTLE_CENTER_MATCH_OPTIONS.index(cur_bc_m) if cur_bc_m in BATTLE_CENTER_MATCH_OPTIONS else 2
        bcmatches_choice = st.selectbox(
            "Matches:",
            options=BATTLE_CENTER_MATCH_OPTIONS,
            index=bcm_idx,
            key="bcmatches_choice"
        )
    with col_bch:
        bch_idx = BATTLE_CENTER_HUNT_OPTIONS.index(cur_bc_h) if cur_bc_h in BATTLE_CENTER_HUNT_OPTIONS else 5
        bchunt_choice = st.selectbox(
            "Hunt (Min):",
            options=BATTLE_CENTER_HUNT_OPTIONS,
            index=bch_idx,
            key="bchunt_choice"
        )
    with col_bcsave:
        st.write("")
        st.write("")
        if st.button("💾 Save BC Schedule", use_container_width=True):
            clean_bctime = bctime_input.strip()
            if is_valid_hhmm(clean_bctime):
                hh, mm = clean_bctime.split(":")
                clean_bctime = f"{int(hh):02d}:{int(mm):02d}"
                nxt = compute_next_run(clean_bctime)
                sched_bc_state["trigger_time"] = clean_bctime
                sched_bc_state["target_matches"] = bcmatches_choice
                sched_bc_state["hunt_minutes"] = bchunt_choice
                sched_bc_state["next_run"] = format_ist_timestamp(nxt)
                sched_bc_state["message"] = (
                    f"Settings saved: Daily {clean_bctime} IST ({bcmatches_choice} matches, {bchunt_choice}-min hunt)."
                )
                save_service_state("scheduler_battle_center", sched_bc_state)
                st.success(
                    f"Battle Center schedule saved! Daily at {clean_bctime} IST (Next run: {sched_bc_state['next_run']})"
                )
                st.rerun()
            else:
                st.error("Please provide a valid time in 24-hour HH:MM format (e.g. 21:50).")

    st.caption(
        f"📅 **Next Scheduled Run:** {next_bc_dt.strftime('%b %d, %Y at %I:%M %p')} IST (in {countdown_bc}) | "
        f"**Last Run:** {sched_bc_state.get('last_run') or 'None recorded yet'}"
    )

    col_bcbtn1, col_bcbtn2, col_bcbtn3 = st.columns([1.5, 1.5, 2])
    with col_bcbtn1:
        if st.button("▶️ Start BC Scheduler", type="primary", use_container_width=True, disabled=sched_bc_running):
            start_scheduler_process("scheduler_battle_center")
            st.rerun()
    with col_bcbtn2:
        if st.button("⏹️ Stop BC Scheduler", type="secondary", use_container_width=True, disabled=not sched_bc_running):
            stop_scheduler_process("scheduler_battle_center")
            st.rerun()
    with col_bcbtn3:
        if st.button("⚡ Run Battle Center Now", use_container_width=True, disabled=bc_running):
            ensure_data_dir()
            sub_env = os.environ.copy()
            sub_env["PYTHONIOENCODING"] = "utf-8"
            sub_env["PYTHONUTF8"] = "1"
            sub_env["PYTHONUNBUFFERED"] = "1"
            log_file = SERVICE_CONFIGS["battle_center"]["log_file"]
            log_handle = open(log_file, "a", encoding="utf-8", errors="replace")
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
            script_path = resolve_script_path("battle_center")
            cmd = [
                sys.executable,
                script_path,
                "--matches", str(cur_bc_m),
                "--hunt-minutes", str(cur_bc_h),
            ]
            proc = subprocess.Popen(cmd, stdout=log_handle, stderr=log_handle, stdin=subprocess.DEVNULL, creationflags=creation_flags, env=sub_env)
            log_handle.close()
            bc_state["status"] = "running"
            bc_state["pid"] = proc.pid
            bc_state["target_matches"] = cur_bc_m
            bc_state["completed_matches"] = 0
            bc_state["hunt_minutes"] = cur_bc_h
            bc_state["phase"] = "starting"
            bc_state["current_match"] = 1
            bc_state["matches_log"] = []
            bc_state["start_time"] = format_ist_timestamp()
            save_service_state("battle_center", bc_state)
            st.success(f"Manual Battle Center Best-Point run started ({cur_bc_m} matches, {cur_bc_h}-min hunt)!")
            time.sleep(1)
            st.rerun()

    with st.expander("📄 Battle Center Scheduler Logs", expanded=False):
        st.code(read_service_logs("scheduler_battle_center", max_lines=35), language="text")

    st.markdown("---")

    # -------------------------------------------------------------
    # SECTION 5b: VICTORY ROAD SCHEDULER (DAILY 10:00 PM IST)
    # -------------------------------------------------------------
    st.subheader("🏔️ Victory Road Scheduler (Daily 10:00 PM IST)")
    st.caption(
        "Checks for undefeated stages first; if any remain, clears & claims chests. "
        "If all 15 are defeated, resets once, clears all 15, and claims all chests."
    )

    cur_vr_t = sched_vr_state.get("trigger_time", "22:00")
    next_vr_dt = compute_next_run(cur_vr_t)
    countdown_vr = format_countdown(next_vr_dt)

    vr_status_badge = "🟢 RUNNING" if sched_vr_running else "⚪ SLEEP"
    st.markdown(f"**Status:** {vr_status_badge} | **Daily Time:** `{cur_vr_t} IST` | **PID:** `{sched_vr_state.get('pid') or 'None'}`")

    col_vrt, col_vrsave = st.columns([1.5, 1.5])
    with col_vrt:
        vrtime_input = st.text_input(
            "Trigger Time (IST):",
            value=cur_vr_t,
            key="vrtime_input",
            help="Daily start time in 24-hr format (default: 22:00 for 10:00 PM IST)"
        )
    with col_vrsave:
        st.write("")
        st.write("")
        if st.button("💾 Save VR Schedule", use_container_width=True):
            clean_vrtime = vrtime_input.strip()
            if is_valid_hhmm(clean_vrtime):
                hh, mm = clean_vrtime.split(":")
                clean_vrtime = f"{int(hh):02d}:{int(mm):02d}"
                nxt = compute_next_run(clean_vrtime)
                sched_vr_state["trigger_time"] = clean_vrtime
                sched_vr_state["next_run"] = format_ist_timestamp(nxt)
                sched_vr_state["message"] = f"Settings saved: Daily {clean_vrtime} IST."
                save_service_state("scheduler_victory_road", sched_vr_state)
                st.success(f"Victory Road schedule saved! Daily at {clean_vrtime} IST (Next run: {sched_vr_state['next_run']})")
                st.rerun()
            else:
                st.error("Please provide a valid time in 24-hour HH:MM format (e.g. 22:00).")

    st.caption(
        f"📅 **Next Scheduled Run:** {next_vr_dt.strftime('%b %d, %Y at %I:%M %p')} IST (in {countdown_vr}) | "
        f"**Last Run:** {sched_vr_state.get('last_run') or 'None recorded yet'}"
    )

    col_vrbtn1, col_vrbtn2, col_vrbtn3 = st.columns([1.5, 1.5, 2])
    with col_vrbtn1:
        if st.button("▶️ Start VR Scheduler", type="primary", use_container_width=True, disabled=sched_vr_running):
            start_scheduler_process("scheduler_victory_road")
            st.rerun()
    with col_vrbtn2:
        if st.button("⏹️ Stop VR Scheduler", type="secondary", use_container_width=True, disabled=not sched_vr_running):
            stop_scheduler_process("scheduler_victory_road")
            st.rerun()
    with col_vrbtn3:
        if st.button("⚡ Run Victory Road Now", use_container_width=True, disabled=vr_running):
            ensure_data_dir()
            sub_env = os.environ.copy()
            sub_env["PYTHONIOENCODING"] = "utf-8"
            sub_env["PYTHONUTF8"] = "1"
            sub_env["PYTHONUNBUFFERED"] = "1"
            log_file = SERVICE_CONFIGS["victory_road"]["log_file"]
            log_handle = open(log_file, "a", encoding="utf-8", errors="replace")
            creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
            script_path = resolve_script_path("victory_road")
            proc = subprocess.Popen([sys.executable, script_path], stdout=log_handle, stderr=log_handle, stdin=subprocess.DEVNULL, creationflags=creation_flags, env=sub_env)
            log_handle.close()
            vr_state["status"] = "running"
            vr_state["pid"] = proc.pid
            vr_state["phase"] = "starting"
            vr_state["start_time"] = format_ist_timestamp()
            save_service_state("victory_road", vr_state)
            st.success("Manual Victory Road run started!")
            time.sleep(1)
            st.rerun()

    with st.expander("📄 Victory Road Scheduler Logs", expanded=False):
        st.code(read_service_logs("scheduler_victory_road", max_lines=35), language="text")

    st.markdown("---")

    # -------------------------------------------------------------
    # SECTION 6: MASTER CONTROLS
    # -------------------------------------------------------------
    st.markdown("#### Quick Master Controls")
    col_m1, col_m2 = st.columns(2)
    with col_m1:
        all_sched_running = (
            sched_league_running
            and sched_elite_running
            and sched_mail_running
            and sched_gym_running
            and sched_bc_running
            and sched_vr_running
        )
        if st.button("🚀 Start All Schedulers", use_container_width=True, disabled=all_sched_running):
            for skey in ("scheduler_league", "scheduler_elite", "scheduler_mail", "scheduler_gym", "scheduler_battle_center", "scheduler_victory_road"):
                start_scheduler_process(skey)
            st.rerun()

    with col_m2:
        any_sched_running = (
            sched_league_running
            or sched_elite_running
            or sched_mail_running
            or sched_gym_running
            or sched_bc_running
            or sched_vr_running
        )
        if st.button("🛑 Stop All Schedulers", use_container_width=True, disabled=(not any_sched_running)):
            for skey in ("scheduler_league", "scheduler_elite", "scheduler_mail", "scheduler_gym", "scheduler_battle_center", "scheduler_victory_road"):
                stop_scheduler_process(skey, reason="stopped manually via Stop All.")
            st.rerun()


# ==========================================
# AUTO-REFRESH LOOP
# ==========================================
if is_running or sched_league_running or sched_elite_running or sched_mail_running or sched_gym_running or sched_bc_running or sched_vr_running:
    time.sleep(2)
    st.rerun()
