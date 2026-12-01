#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Gym Battle Background Service (gym_battle_service.py)

Wraps Gym_battle.py / gym_battle.py without changing its core battle or
matchmaking logic:
  - Fixed-match mode: runs N matches via Gym_battle.py directly.
  - Indefinite window mode (--cutoff HH:MM): runs unlimited pipelined/sequential
    matches continuously until the IST cutoff time (e.g. 19:00 -> 19:30),
    then waits for any active battle threads to finish cleanly.

Maintains service state in data/gym_state.json and logs in data/gym_activity.log.
"""

import argparse
import contextlib
import datetime
import io
import json
import os
import sys
import time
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

# Ensure scripts dir is prioritized over root forwarder stubs (Windows & Linux)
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


def compute_cutoff_datetime(cutoff_str: str) -> datetime.datetime:
    """Computes the cutoff datetime in IST for HH:MM."""
    parts = cutoff_str.strip().split(":")
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 else 0
    now = get_now_ist()
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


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
        "target_matches": "Unlimited",
        "completed_matches": 0,
        "cutoff_time": "19:30",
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


def _run_indefinite_until_cutoff(
    cutoff_dt: datetime.datetime,
    cutoff_str: str,
    account: str,
    password: str,
    server_id: int,
    max_retries: int,
    timeout: float,
    interval: float,
    match_duration: float,
    battle_port: int,
    inter_delay: float,
    mode: str,
) -> int:
    """
    Runs Gym Battle indefinitely using the exact Gym_battle.py login/matchmaking/battle
    functions until current IST time reaches `cutoff_dt`.
    """
    active_battle_threads = []
    completed_encounters = 0
    slot_idx = 0

    print("\n" + "=" * 65)
    print(f" 🥊 GYM BATTLE INDEFINITE SESSION (Mode: {mode} | Cutoff: {cutoff_str} IST)")
    print("=" * 65)

    while get_now_ist() < cutoff_dt:
        slot_idx += 1
        current_match_num = completed_encounters + 1
        print("\n" + "#" * 65)
        print(f" ⚔️ STARTING GYM MATCH #{current_match_num} (SLOT #{slot_idx} | UNTIL {cutoff_str} IST)")
        print("#" * 65)

        gw_token, s_ip, s_port = gb.gateway_login(account, password, server_id)
        if not gw_token:
            print(f"[!] Gateway login failed for Match #{current_match_num}.")
            time.sleep(2.0)
            continue

        bot = gb.GymBattleBot(
            s_ip,
            s_port,
            gw_token,
            server_id,
            account=account,
            password=password,
            battle_port=battle_port,
            worker_id=current_match_num,
        )
        try:
            bot.login()
        except Exception as e:
            print(f"[!] World login error for Match #{current_match_num}: {e}")
            bot.close()
            time.sleep(2.0)
            continue

        matched = False
        battle_thread = None
        async_flag = (mode == "pipelined")

        for attempt in range(1, max_retries + 1):
            if get_now_ist() >= cutoff_dt:
                break
            curr_str = time.strftime("%H:%M:%S")
            print(f"\n[{curr_str}] [M{current_match_num}] [🔍] Match #{current_match_num} -> Queue Attempt {attempt}/{max_retries}...")
            is_first = (attempt == 1)
            res = bot.run_single_match(
                is_first_init=is_first,
                timeout=timeout,
                interval=interval,
                match_duration=match_duration,
                async_battle=async_flag,
            )
            if async_flag:
                matched, battle_thread = res
            else:
                matched = bool(res)
                battle_thread = None

            if matched:
                break
            if attempt < max_retries and get_now_ist() < cutoff_dt:
                time.sleep(2.0)

        if matched:
            completed_encounters += 1
            if battle_thread:
                active_battle_threads.append(battle_thread)
            update_state(
                completed_matches=completed_encounters,
                message=f"Indefinite Gym run: {completed_encounters} match(es) started (until {cutoff_str} IST)..."
            )
            if get_now_ist() < cutoff_dt:
                time.sleep(inter_delay)
        else:
            bot.close()
            if get_now_ist() < cutoff_dt:
                time.sleep(2.0)

    print("\n" + "=" * 65)
    print(f" ⏱️ CUTOFF REACHED ({cutoff_str} IST) — {completed_encounters} GYM MATCH(ES) DISPATCHED")
    print("=" * 65)

    for t in active_battle_threads:
        if t.is_alive():
            t.join()

    return completed_encounters


def run_gym_service(
    matches: int | None = 10,
    cutoff_time_str: str | None = None,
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
    indefinite_mode = bool(cutoff_time_str)
    target_label = f"Unlimited (until {cutoff_time_str} IST)" if indefinite_mode else str(matches)

    log_activity("=" * 65)
    log_activity(f"🥊 GYM BATTLE SERVICE STARTED (PID: {my_pid})")
    log_activity(f"   Mode: {mode} | Target: {target_label} | Retries: {retries}")
    log_activity(f"   Account: {account} | Server ID: {server_id}")
    log_activity("=" * 65)

    update_state(
        status="running",
        service_name="gym_battle",
        target_matches="Unlimited" if indefinite_mode else matches,
        completed_matches=0,
        cutoff_time=cutoff_time_str,
        mode=mode,
        pid=my_pid,
        start_time=format_ist_timestamp(),
        device_login_alert=False,
        message=f"Running Gym Battle ({mode}, target: {target_label})..."
    )

    if dry_run:
        log_activity(f"[DRY-RUN] Simulated Gym Battle service ({target_label}, no network calls).")
        update_state(
            status="sleep",
            pid=None,
            completed_matches=0,
            last_run=format_ist_timestamp(),
            message=f"Dry-run Gym Battle cycle completed ({target_label})."
        )
        return 0

    completed = 0
    try:
        ensure_data_dir()
        tee_out = TeeStream(sys.stdout, LOG_FILE)
        tee_err = TeeStream(sys.stderr, LOG_FILE)

        with contextlib.redirect_stdout(tee_out), contextlib.redirect_stderr(tee_err):
            if indefinite_mode:
                cutoff_dt = compute_cutoff_datetime(cutoff_time_str)
                completed = _run_indefinite_until_cutoff(
                    cutoff_dt=cutoff_dt,
                    cutoff_str=cutoff_time_str,
                    account=account,
                    password=password,
                    server_id=server_id,
                    max_retries=retries,
                    timeout=timeout,
                    interval=interval,
                    match_duration=match_duration,
                    battle_port=battle_port,
                    inter_delay=inter_delay,
                    mode=mode,
                )
            elif mode == "pipelined":
                completed = gb.run_pipelined_gym_session(
                    account=account,
                    password=password,
                    server_id=server_id,
                    total_matches=matches or 10,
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
                        total_matches=matches or 10,
                        max_retries=retries,
                        timeout=timeout,
                        interval=interval,
                        match_duration=match_duration,
                    )
                finally:
                    bot.close()

        summary_msg = (
            f"Completed Gym Battle window (until {cutoff_time_str} IST): {completed} match(es) played."
            if indefinite_mode
            else f"Completed Gym Battle run: {completed}/{matches} match(es) finished."
        )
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
    parser.add_argument("--matches", "-n", default=10, type=int, help="Number of valid matches (ignored when --cutoff is set)")
    parser.add_argument("--cutoff", default=None, help="Cutoff time in 24-hr HH:MM IST for indefinite window mode (e.g. 19:30)")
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
        cutoff_time_str=args.cutoff,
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
