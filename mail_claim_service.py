#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Mail Auto-Claimer Service (mail_claim_service.py)

Fully Reverse-Engineered:
  - Cmd 5101 (0x13ed): Query Mailbox & Pending Mail Messages
  - Cmd 5105 (0x13f1): One-Click Claim All Mail Attachments / Rewards (Empty Payload)
"""

import argparse
import datetime
import json
import os
import struct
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

# Ensure workspace and scripts are in sys.path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(SCRIPT_DIR).lower() == "scripts":
    PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
else:
    PROJECT_ROOT = SCRIPT_DIR

for p in [SCRIPT_DIR, PROJECT_ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

from login_account import GameSession, gateway_login, xor_crypt

DATA_DIR = os.path.join(PROJECT_ROOT, "data")
STATE_FILE = os.path.join(DATA_DIR, "mail_claim_state.json")
LOG_FILE = os.path.join(DATA_DIR, "mail_claim_activity.log")

# Protocol Commands
CMD_MAILBOX = 5101         # 0x13ed - Query Mailbox
CMD_CLAIM_ALL_MAIL = 5105  # 0x13f1 - One-Click Claim All Mail Attachments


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

    # 1. Write to log file
    try:
        ensure_data_dir()
        with open(LOG_FILE, "a", encoding="utf-8", errors="replace") as f:
            f.write(formatted + "\n")
            f.flush()
    except Exception:
        pass

    # 2. Print to stdout safely
    try:
        print(formatted, flush=True)
    except Exception:
        try:
            safe_msg = formatted.encode("ascii", errors="replace").decode("ascii")
            print(safe_msg, flush=True)
        except Exception:
            pass


def get_state() -> dict:
    ensure_data_dir()
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "status": "sleep",
        "service_name": "mail_claim",
        "pid": None,
        "start_time": None,
        "updated_time": None,
        "last_claim_time": None,
        "last_result": None,
        "device_login_alert": False,
        "message": "Mail claim service is idle (sleep)."
    }


def update_state(**kwargs):
    ensure_data_dir()
    state = get_state()
    state.update(kwargs)
    state["updated_time"] = format_ist_timestamp()
    temp_file = STATE_FILE + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(temp_file, STATE_FILE)


def query_mailbox(bot: GameSession) -> tuple[int, bytes]:
    """Queries mailbox status (Cmd 5101)."""
    body = bot.token_prefix + struct.pack(">I", CMD_MAILBOX)
    hdr, resp = bot.send_http(body)
    status = resp[4] if len(resp) >= 5 else -1
    return status, resp


def claim_all_mail(bot: GameSession) -> tuple[int, bytes]:
    """Sends One-Click Claim All Mail Attachments (Cmd 5105 with empty payload)."""
    body = bot.token_prefix + struct.pack(">I", CMD_CLAIM_ALL_MAIL)
    hdr, resp = bot.send_http(body)
    status = resp[4] if len(resp) >= 5 else -1
    return status, resp


def run_mail_claim(
    account: str = "tx263424183",
    password: str = "380746",
    server_id: int = 182,
    dry_run: bool = False
) -> bool:
    my_pid = os.getpid()
    log_activity("=" * 65)
    log_activity(f"📬 MAIL AUTO-CLAIMER SERVICE STARTED (PID: {my_pid})")
    log_activity(f"   Account: {account} | Server ID: {server_id}")
    log_activity("=" * 65)

    update_state(
        status="running",
        pid=my_pid,
        start_time=format_ist_timestamp(),
        device_login_alert=False,
        message="Authenticating and claiming pending mail attachments..."
    )

    if dry_run:
        log_activity("[DRY-RUN] Simulated Mail Claim cycle executed successfully.")
        update_state(
            status="sleep",
            pid=None,
            last_claim_time=format_ist_timestamp(),
            last_result="Dry-run simulated claim successful",
            message="Dry-run claim completed."
        )
        return True

    bot = None
    try:
        # Step 1: Gateway login
        log_activity("[*] Authenticating with game gateway...")
        token, srv_ip, srv_port = gateway_login(account, password, server_id)
        if not token:
            raise RuntimeError("Gateway authentication failed.")

        # Step 2: World Server connect
        log_activity(f"[*] Connecting to World Server ({srv_ip}:{srv_port})...")
        bot = GameSession(srv_ip, srv_port, token, server_id)
        bot.login()
        log_activity("[+] Active session established.")

        # Step 3: Query Mailbox
        log_activity("[*] Querying Mailbox status (Cmd 5101)...")
        st_mail, resp_mail = query_mailbox(bot)
        log_activity(f"[+] Mailbox query ACK (status={st_mail}, {len(resp_mail)} bytes).")

        # Step 4: Claim All Mail Attachments (Cmd 5105)
        log_activity("[*] Sending One-Click Claim All (Cmd 5105)...")
        st_claim, resp_claim = claim_all_mail(bot)

        if st_claim == 0:
            success_msg = f"All mail rewards and attachments claimed successfully! Server package: {len(resp_claim)} bytes."
            log_activity(f"[🎉] {success_msg}")
            update_state(
                status="sleep",
                pid=None,
                last_claim_time=format_ist_timestamp(),
                last_result=success_msg,
                message=success_msg
            )
            return True
        else:
            fail_msg = f"Mail claim returned server status: {st_claim}"
            log_activity(f"[-] {fail_msg}")
            update_state(
                status="sleep",
                pid=None,
                last_claim_time=format_ist_timestamp(),
                last_result=fail_msg,
                message=fail_msg
            )
            return False

    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"Mail claim service encountered an error: {e}"
        log_activity(f"[-] {err_msg}")
        log_activity(f"Traceback:\n{tb}")
        update_state(
            status="sleep",
            pid=None,
            last_result=err_msg,
            message=err_msg
        )
        return False

    finally:
        if bot:
            bot.close()
        log_activity("[*] Mail Auto-Claimer service disconnected and entered SLEEP mode.")


def main():
    parser = argparse.ArgumentParser(description="Mail Auto-Claimer Service (Cmd 5105)")
    parser.add_argument("--account", "-a", default="tx263424183", help="Account username")
    parser.add_argument("--password", "-p", default="380746", help="Account password")
    parser.add_argument("--server-id", "-s", default=182, type=int, help="Server ID")
    parser.add_argument("--dry-run", action="store_true", help="Simulate execution without network requests")
    args = parser.parse_args()

    run_mail_claim(
        account=args.account,
        password=args.password,
        server_id=args.server_id,
        dry_run=args.dry_run
    )


if __name__ == "__main__":
    main()
