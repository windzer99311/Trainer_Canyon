#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Victory Road Automated Service (victory_road_service.py)

Daily Flow:
  1. Query Victory Road state via Cmd 2501 (08 00).
  2. If any stage is undefeated (stage_idx < 15):
     - Defeat all remaining stages (stage_idx .. 14) one by one.
     - Claim any unclaimed chests (Cmd 2504).
  3. Else (stage_idx >= 15, all 15 already defeated):
     - Claim any leftover unclaimed chests first.
     - Send daily Reset once (Cmd 2506, 08 00).
     - Dynamically defeat all 15 new opponents (0 .. 14).
     - Claim all 15 unlocked chests (Cmd 2504).
  4. Persist live status and logs to data/victory_road_state.json and
     data/victory_road_activity.log for the Streamlit Web UI.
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

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(SCRIPT_DIR).lower() == "scripts":
    PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
else:
    PROJECT_ROOT = SCRIPT_DIR

if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
scripts_sub = os.path.join(PROJECT_ROOT, "scripts")
if os.path.isdir(scripts_sub) and scripts_sub not in sys.path:
    sys.path.insert(0, scripts_sub)

from login_account import GameSession, gateway_login, xor_crypt
from victory_road_clear import (
    CMD_HEARTBEAT_BATTLE,
    CMD_VR_CLAIM_BOX,
    CMD_VR_ENTER,
    CMD_VR_INFO,
    CMD_VR_RESET,
    CMD_VR_RESULT,
    PLAINTEXT_HEARTBEAT_1000,
    edit_pet_pb,
    encode_pb,
    extract_box_flags,
    extract_team_uids,
    parse_pb,
    pick_pp_override,
    send_vr_cmd,
    to_dict,
)

DATA_DIR = os.path.join(PROJECT_ROOT, "data")
STATE_FILE = os.path.join(DATA_DIR, "victory_road_state.json")
LOG_FILE = os.path.join(DATA_DIR, "victory_road_activity.log")


def get_local_tz():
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
        "service_name": "victory_road",
        "phase": "idle",
        "current_stage": 0,
        "stages_cleared": 0,
        "chests_claimed": 0,
        "reset_used": False,
        "pid": None,
        "start_time": None,
        "updated_time": None,
        "last_run": None,
        "message": "Victory Road service is idle (sleep).",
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


def _claim_unclaimed(bot: GameSession, stage_idx: int, box_flags: list[int]) -> list[int]:
    claimed: list[int] = []
    limit = min(stage_idx, 15)
    for idx in range(limit):
        if idx < len(box_flags) and box_flags[idx] != 0:
            continue
        box_id = idx + 1
        st, _ = send_vr_cmd(bot, CMD_VR_CLAIM_BOX, bytes([0x08, box_id]))
        if st == 0:
            claimed.append(box_id)
            log_activity(f"[+] Claimed Victory Road Chest #{box_id:02d}/15 (status=0)")
        else:
            log_activity(f"[!] Chest #{box_id:02d}/15 claim returned status={st}")
        time.sleep(0.25)
    return claimed


def _clear_remaining_stages(
    bot: GameSession,
    cur_dec: bytes,
    heartbeat_interval: float,
    heartbeats: int,
) -> tuple[int, bytes, int]:
    """Clears all stages from current stage_idx up to 15. Returns (cleared_count, last_dec, final_stage_idx)."""
    cleared = 0
    while True:
        fs = parse_pb(cur_dec)
        stage_idx = next((v for k, _, v in fs if k == 1), 0)
        if stage_idx >= 15:
            return cleared, cur_dec, stage_idx

        team_slot, team_uids = extract_team_uids(fs)
        team_str = ",".join(str(u) for u in team_uids) + ","

        my_pets_by_uid = {}
        enemy_pets_raw = []
        opp_info = None
        for fn, wt, v in fs:
            if fn == 7 and wt == 2:
                d = to_dict(v)
                my_pets_by_uid[d[1][0][1]] = v
            elif fn == 10 and wt == 2:
                d10 = to_dict(v)
                opp_info = (
                    d10.get(1, [(0, 0)])[0][1],
                    d10.get(3, [(0, 0)])[0][1],
                    d10.get(6, [(0, 0)])[0][1],
                )
                for k, kwt, val in parse_pb(v):
                    if k == 9 and kwt == 2:
                        enemy_pets_raw.append(val)

        if not enemy_pets_raw:
            log_activity(f"[!] No enemy pets found at stage_idx={stage_idx}; stopping.")
            return cleared, cur_dec, stage_idx

        update_state(
            phase="battling",
            current_stage=stage_idx + 1,
            message=f"Fighting Victory Road Stage {stage_idx + 1}/15 (opp={opp_info})...",
        )
        log_activity(f"[*] Stage {stage_idx + 1}/15 (opp={opp_info}, enemies={len(enemy_pets_raw)})")

        team_pairs = [(uid, to_dict(my_pets_by_uid[uid])[28][0][1]) for uid in team_uids]
        pb_2502 = [(1, 0, stage_idx)]
        for uid in team_uids:
            pb_2502.append((2, 0, uid))
        for uid, pwr in team_pairs:
            pb_2502.append((3, 2, encode_pb([(1, 0, uid), (2, 0, pwr)])))

        st2502, _ = send_vr_cmd(bot, CMD_VR_ENTER, encode_pb(pb_2502))
        if st2502 != 0:
            log_activity(f"[!] Cmd 2502 failed at Stage {stage_idx + 1}/15 (status={st2502})")
            return cleared, cur_dec, stage_idx

        for _ in range(heartbeats):
            time.sleep(heartbeat_interval)
            enc_hb = xor_crypt(PLAINTEXT_HEARTBEAT_1000, bot.session_token_str)
            bot.send_http(bot.token_prefix + struct.pack(">I", CMD_HEARTBEAT_BATTLE) + enc_hb)

        lead_uid = team_uids[0]
        pp_ov = pick_pp_override(my_pets_by_uid[lead_uid])
        pb_2503 = [(1, 0, 1)]
        for uid in team_uids:
            pet_pb = (
                edit_pet_pb(my_pets_by_uid[uid], zero_hp=False, skill_pp_overrides=pp_ov)
                if uid == lead_uid
                else my_pets_by_uid[uid]
            )
            pb_2503.append((2, 2, pet_pb))
        pb_2503.append((3, 2, encode_pb([(1, 0, team_slot), (2, 2, team_str)])))
        for ep in enemy_pets_raw:
            pb_2503.append((4, 2, edit_pet_pb(ep, zero_hp=True)))
        if stage_idx != 0:
            pb_2503.append((5, 0, stage_idx))

        st2503, dec2503 = send_vr_cmd(bot, CMD_VR_RESULT, encode_pb(pb_2503))
        if st2503 != 0 or not dec2503:
            log_activity(f"[!] Cmd 2503 failed at Stage {stage_idx + 1}/15 (status={st2503})")
            return cleared, cur_dec, stage_idx

        try:
            next_fs = parse_pb(dec2503)
            next_idx = next((v for k, _, v in next_fs if k == 1), stage_idx)
        except Exception:
            st_rq, dec_rq = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
            if st_rq != 0:
                return cleared, cur_dec, stage_idx
            dec2503 = dec_rq
            next_idx = next((v for k, _, v in parse_pb(dec2503) if k == 1), stage_idx)

        if next_idx <= stage_idx:
            log_activity(f"[!] Stage did not advance ({stage_idx} -> {next_idx}); stopping.")
            return cleared, cur_dec, stage_idx

        cleared += 1
        update_state(stages_cleared=cleared, current_stage=next_idx)
        log_activity(f"[+] Stage {stage_idx + 1}/15 cleared ({stage_idx} -> {next_idx}, pp_edit={pp_ov})")
        cur_dec = dec2503


def run_victory_road_service(
    account: str = "tx263424183",
    password: str = "380746",
    server_id: int = 182,
    heartbeat_interval: float = 2.0,
    heartbeats: int = 3,
    dry_run: bool = False,
) -> bool:
    my_pid = os.getpid()
    update_state(
        status="running",
        pid=my_pid,
        phase="connecting",
        current_stage=0,
        stages_cleared=0,
        chests_claimed=0,
        reset_used=False,
        start_time=format_ist_timestamp(),
        message="Starting Victory Road automation...",
    )
    log_activity("=" * 65)
    log_activity(f"VICTORY ROAD SERVICE STARTED (PID: {my_pid})")
    log_activity(f"Account: {account} | Server: {server_id} | Dry-Run: {dry_run}")
    log_activity("=" * 65)

    if dry_run:
        log_activity("[DRY-RUN] Simulated: Cmd 2501 -> clear/reset -> Cmd 2504 claim chests.")
        update_state(
            status="sleep",
            pid=None,
            phase="idle",
            last_run=format_ist_timestamp(),
            message="Victory Road dry-run completed.",
        )
        return True

    bot = None
    total_cleared = 0
    total_claimed: list[int] = []
    reset_used = False

    try:
        gw_tok, ip, port = gateway_login(account, password, server_id)
        bot = GameSession(ip, port, gw_tok, server_id)
        bot.connect()
        bot.login()
        log_activity(f"[+] Connected to S{server_id} ({ip}:{port})")

        st, cur_dec = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
        if st != 0 or not cur_dec:
            log_activity(f"[!] Cmd 2501 query failed: status={st}")
            update_state(phase="error", message=f"Cmd 2501 query failed (status={st}).")
            return False

        fs = parse_pb(cur_dec)
        stage_idx = next((v for k, _, v in fs if k == 1), 0)
        box_flags = extract_box_flags(fs)
        log_activity(f"[1] Cmd 2501 status=0: stage_idx={stage_idx}, box_flags={box_flags}")

        if stage_idx < 15:
            log_activity(f"[*] Undefeated stages remaining ({stage_idx}..14) -> clearing without reset...")
            cleared, cur_dec, final_idx = _clear_remaining_stages(bot, cur_dec, heartbeat_interval, heartbeats)
            total_cleared += cleared
            final_fs = parse_pb(cur_dec)
            total_claimed.extend(_claim_unclaimed(bot, final_idx, extract_box_flags(final_fs)))
        else:
            log_activity("[*] All 15 stages already defeated -> claiming any leftover chests first...")
            total_claimed.extend(_claim_unclaimed(bot, stage_idx, box_flags))

            log_activity("[*] Sending daily Victory Road Reset (Cmd 2506, 08 00)...")
            st_rst, dec_rst = send_vr_cmd(bot, CMD_VR_RESET, bytes.fromhex("0800"))
            if st_rst != 0:
                log_activity(f"[!] Cmd 2506 Reset rejected (status={st_rst}; daily reset may already be used).")
                update_state(
                    phase="done",
                    chests_claimed=len(total_claimed),
                    message=f"All 15 already cleared; daily reset unavailable (status={st_rst}). Claimed {len(total_claimed)} chests.",
                )
                return True

            reset_used = True
            update_state(reset_used=True)
            if dec_rst:
                try:
                    parse_pb(dec_rst)
                    cur_dec = dec_rst
                except Exception:
                    _, cur_dec = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
            else:
                _, cur_dec = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))

            log_activity("[+] Reset succeeded! Clearing all 15 new stages...")
            cleared, cur_dec, final_idx = _clear_remaining_stages(bot, cur_dec, heartbeat_interval, heartbeats)
            total_cleared += cleared
            final_fs = parse_pb(cur_dec)
            total_claimed.extend(_claim_unclaimed(bot, final_idx, extract_box_flags(final_fs)))

        msg = (
            f"Victory Road finished: {total_cleared} stages cleared, "
            f"{len(total_claimed)} chests claimed, reset_used={reset_used}."
        )
        log_activity(f"[+] {msg}")
        update_state(
            phase="done",
            stages_cleared=total_cleared,
            chests_claimed=len(total_claimed),
            reset_used=reset_used,
            last_run=format_ist_timestamp(),
            message=msg,
        )
        return True
    except Exception as e:
        log_activity(f"[-] Victory Road service error: {e}")
        log_activity(traceback.format_exc())
        update_state(phase="error", message=f"Error: {e}")
        return False
    finally:
        if bot is not None:
            try:
                bot.close()
            except Exception:
                pass
        update_state(status="sleep", pid=None, phase="idle")


def main():
    parser = argparse.ArgumentParser(description="Victory Road Automated Service")
    parser.add_argument("--account", "-a", default="tx263424183")
    parser.add_argument("--password", "-p", default="380746")
    parser.add_argument("--server-id", "-s", type=int, default=182)
    parser.add_argument("--heartbeat-interval", type=float, default=2.0)
    parser.add_argument("--heartbeats", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    ok = run_victory_road_service(
        account=args.account,
        password=args.password,
        server_id=args.server_id,
        heartbeat_interval=args.heartbeat_interval,
        heartbeats=args.heartbeats,
        dry_run=args.dry_run,
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
