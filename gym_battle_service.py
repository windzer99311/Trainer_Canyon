#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Gym Battle Background Service (gym_battle_service.py)

Wraps Gym_battle.py / gym_battle.py without changing its core battle or
matchmaking logic. Maintains service state in data/gym_state.json and
activity logs in data/gym_activity.log for the Streamlit dashboard and
daily scheduler daemon.
"""

import argparse
import contextlib
import datetime
import io
import json
import os
import sys
import traceback
import zoneinfo

# Reconfigure stdout/stderr for UTF-8 on Windows
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Ensure scripts dir and project root are on sys.path (supporting Windows & Linux)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(SCRIPT_DIR).lower() == "scripts":
    PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
else:
    PROJECT_ROOT = SCRIPT_DIR

if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)
if SCRIPT_DIR in sys.path:
    sys.path.remove(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

# Case-safe import: trainer_canyon uses gym_battle.py, rea-main/scripts uses Gym_battle.py
try:
    import gym_battle as gb
except ImportError:
    import Gym_battle as gb

DATA_DIR = os.path.join(PROJECT_ROOT, "data")
STATE_FILE = os.path.join(DATA_DIR, "gym_state.json")
LOG_FILE = os.path.join(DATA_DIR, "gym_activity.log")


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


def ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def log_activity(msg: str):
    timestamp = format_ist_timestamp()
    formatted = f"[{timestamp}] {msg}"

    try:
        ensure_data_dir()
        with open(LOG_FILE, "a", encoding="utf-8", errors="replace") as f:
            f.write(formatted + "\n")
            f.flush()
    except Exception:
        pass

    try:
        print(formatted, flush=True)
    except Exception:
        try:
            print(formatted.encode("ascii", errors="replace").decode("ascii"), flush=True)
        except Exception:
            pass


def get_current_state() -> dict:
    ensure_data_dir()
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "status": "sleep",
        "service_name": "gym_battle",
        "target_matches": 10,
        "completed_matches": 0,
        "mode": "pipelined",
        "pid": None,
        "start_time": None,
        "updated_time": None,
        "last_run": None,
        "device_login_alert": False,
        "message": "Gym Battle service is idle (sleep)."
    }


def update_state(**kwargs):
    ensure_data_dir()
    state = get_current_state()
    state.update(kwargs)
    state["updated_time"] = format_ist_timestamp()
    temp_file = STATE_FILE + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(temp_file, STATE_FILE)


class TeeStream(io.TextIOBase):
    """Mirrors output from Gym_battle.py to both console and data/gym_activity.log."""

    def __init__(self, console_stream, log_path: str):
        self.console = console_stream
        self.log_path = log_path

    def write(self, s: str) -> int:
        if not s:
            return 0
        try:
            if self.console:
                self.console.write(s)
        except Exception:
            pass
        try:
            ensure_data_dir()
            with open(self.log_path, "a", encoding="utf-8", errors="replace") as f:
                f.write(s)
        except Exception:
            pass
        return len(s)

    def flush(self):
        try:
            if self.console:
                self.console.flush()
        except Exception:
            pass


def run_gym_service(
    matches: int = 10,
    retries: int = 3,
    account: str = "tx263424183",
    password: str = "380746",
    server_id: int = 182,
    timeout: float = 40.0,
    interval: float = 1.0,
    match_duration: float = 60.0,
    battle_port: int = 9861,
    inter_delay: float = 2.0,
    mode: str = "pipelined",
    dry_run: bool = False,
) -> int:
    my_pid = os.getpid()
    log_activity("=" * 65)
    log_activity(f"🥊 GYM BATTLE SERVICE STARTED (PID: {my_pid})")
    log_activity(f"   Mode: {mode} | Target Matches: {matches} | Retries: {retries}")
    log_activity(f"   Account: {account} | Server ID: {server_id}")
    log_activity("=" * 65)

    update_state(
        status="running",
        service_name="gym_battle",
        target_matches=matches,
        completed_matches=0,
        mode=mode,
        pid=my_pid,
        start_time=format_ist_timestamp(),
        device_login_alert=False,
        message=f"Running Gym Battle ({mode} mode, target: {matches} matches)..."
    )

    if dry_run:
        log_activity("[DRY-RUN] Simulated Gym Battle service execution (no network calls).")
        update_state(
            status="sleep",
            pid=None,
            completed_matches=0,
            last_run=format_ist_timestamp(),
            message="Dry-run Gym Battle cycle completed."
        )
        return 0

    completed = 0
    try:
        ensure_data_dir()
        tee_out = TeeStream(sys.stdout, LOG_FILE)
        tee_err = TeeStream(sys.stderr, LOG_FILE)

        with contextlib.redirect_stdout(tee_out), contextlib.redirect_stderr(tee_err):
            if mode == "pipelined":
                completed = gb.run_pipelined_gym_session(
                    account=account,
                    password=password,
                    server_id=server_id,
                    total_matches=matches,
                    max_retries=retries,
                    timeout=timeout,
                    interval=interval,
                    match_duration=match_duration,
                    battle_port=battle_port,
                    inter_delay=inter_delay,
                )
            else:
                gw_token, s_ip, s_port = gb.gateway_login(account, password, server_id)
                if not gw_token:
                    raise RuntimeError("Gateway login failed.")
                bot = gb.GymBattleBot(
                    s_ip,
                    s_port,
                    gw_token,
                    server_id,
                    account=account,
                    password=password,
                    battle_port=battle_port,
                )
                try:
                    bot.login()
                    completed = bot.play_matches(
                        total_matches=matches,
                        max_retries=retries,
                        timeout=timeout,
                        interval=interval,
                        match_duration=match_duration,
                    )
                finally:
                    bot.close()

        summary_msg = f"Completed Gym Battle run: {completed}/{matches} match(es) finished."
        log_activity(f"[+] {summary_msg}")
        update_state(
            status="sleep",
            pid=None,
            completed_matches=completed,
            last_run=format_ist_timestamp(),
            device_login_alert=False,
            message=summary_msg
        )
        return completed

    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"Gym Battle service encountered an error: {e}"
        log_activity(f"[-] {err_msg}")
        log_activity(f"Traceback:\n{tb}")
        update_state(
            status="sleep",
            pid=None,
            completed_matches=completed,
            message=err_msg
        )
        return completed

    finally:
        log_activity("[*] Gym Battle service entered SLEEP mode.")


def main():
    parser = argparse.ArgumentParser(description="Pokemon Remake - Gym Battle Background Service")
    parser.add_argument("--matches", "-n", default=10, type=int, help="Number of valid matches to play (default: 10)")
    parser.add_argument("--retries", "-r", default=3, type=int, help="Max matchmaking queue retries per slot (default: 3)")
    parser.add_argument("--account", "-a", default="tx263424183", help="Account username")
    parser.add_argument("--password", "-p", default="380746", help="Account password")
    parser.add_argument("--server-id", "-s", default=182, type=int, help="Server ID (default: 182)")
    parser.add_argument("--timeout", "-t", default=40.0, type=float, help="Heartbeat polling timeout in seconds (default: 40.0)")
    parser.add_argument("--interval", "-i", default=1.0, type=float, help="Heartbeat interval in seconds (default: 1.0)")
    parser.add_argument("--battle-port", default=9861, type=int, help="Battle room server TCP port (default: 9861)")
    parser.add_argument("--match-duration", default=60.0, type=float, help="Match duration in seconds (default: 60.0)")
    parser.add_argument("--inter-delay", "-d", default=2.0, type=float, help="Inter-match stagger delay in seconds (default: 2.0)")
    parser.add_argument("--mode", choices=["pipelined", "sequential"], default="pipelined", help="Execution mode (default: pipelined)")
    parser.add_argument("--dry-run", action="store_true", help="Simulate run without network calls")
    args = parser.parse_args()

    run_gym_service(
        matches=args.matches,
        retries=args.retries,
        account=args.account,
        password=args.password,
        server_id=args.server_id,
        timeout=args.timeout,
        interval=args.interval,
        match_duration=args.match_duration,
        battle_port=args.battle_port,
        inter_delay=args.inter_delay,
        mode=args.mode,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
