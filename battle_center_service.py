#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Battle Center Best-Point Automated Service (battle_center_service.py)

Plays daily Battle Center matches (default: 3) targeting the highest +points rival:
  1. Dynamically decrypts Cmd 1602 rival lists (3 opponents per refresh).
  2. For each match, enters a scouting phase (default: 6 minutes = 360s, which also
     covers the mandatory 5-minute = 300s post-match cooldown after Match 1 & Match 2):
       - Repeatedly refreshes (Cmd 1602) every `refresh_interval` seconds.
       - Tracks the highest rival points seen (`best_max_points`), raising the bar
         whenever a higher-point opponent appears during the window.
  3. Once both the hunt window (6 min) and cooldown (5 min) have elapsed:
       - Keeps refreshing until a rival appears with points >= `best_max_points`.
       - Challenges that rival (Cmd 1603, tie-breaking by lowest power), fights,
         settles victory (Cmd 1604), and returns to city (Cmd 2002).
  4. Repeats cleanly for all target matches while persisting live state to
     data/battle_center_state.json and data/battle_center_activity.log.
  5. Detects mobile device login kicks (Cmd 101: 00 00 00 05 00 00 00 00 65) and
     stops immediately to avoid session conflict.
"""

import argparse
import datetime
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

# Prioritize scripts/ directory over root forwarder stubs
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

from battle_center import (
    BattleCenterBot,
    parse_team_arg,
)
from login_account import gateway_login

# ==========================================
# FILE PATHS & CONSTANTS
# ==========================================
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
STATE_FILE = os.path.join(DATA_DIR, "battle_center_state.json")
LOG_FILE = os.path.join(DATA_DIR, "battle_center_activity.log")

KICK_SIGNATURE = b"\x00\x00\x00\x05\x00\x00\x00\x00\x65"
KICK_CMD_END = b"\x00\x00\x00\x00\x65"

DEFAULT_COOLDOWN_SECONDS = 300.0  # 5 minutes post-match Challenge CD
DEFAULT_HUNT_MINUTES = 6
DEFAULT_REFRESH_INTERVAL = 2.0
DEFAULT_SNIPE_TIMEOUT_SECONDS = 900.0  # 15 minutes safety cap in post-hunt snipe


class DeviceLoginKickException(Exception):
    """Raised when the game server kicks the session due to mobile device login."""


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
    """Logs message with timestamp in IST to activity log file and stdout."""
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
        "service_name": "battle_center",
        "target_matches": 3,
        "completed_matches": 0,
        "hunt_minutes": DEFAULT_HUNT_MINUTES,
        "phase": "idle",
        "current_match": 0,
        "current_max_points": 0,
        "refresh_count": 0,
        "hunt_remaining_sec": 0,
        "cooldown_remaining_sec": 0,
        "last_opponents": [],
        "matches_log": [],
        "pid": None,
        "start_time": None,
        "updated_time": None,
        "last_run": None,
        "device_login_alert": False,
        "message": "Battle Center service is idle (sleep).",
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


def is_device_login_kick(resp_body: bytes) -> bool:
    """Checks whether server response matches the device login kick packet."""
    if not resp_body:
        return False
    if resp_body == KICK_SIGNATURE:
        return True
    if len(resp_body) >= 5 and resp_body.endswith(KICK_CMD_END):
        return True
    return KICK_CMD_END in resp_body


class BattleCenterServiceSession(BattleCenterBot):
    """
    Buffered BattleCenterBot subclass with mobile device login kick detection.
    """

    def __init__(self, host: str, port: int, gateway_token: bytes, server_id: int):
        super().__init__(host, port, gateway_token, server_id)
        self._recv_buf = bytearray()

    def connect(self):
        self._recv_buf.clear()
        super().connect()

    def _recv_exact(self, n: int) -> bytes:
        while len(self._recv_buf) < n:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            self._recv_buf.extend(chunk)
        res = bytes(self._recv_buf[:n])
        del self._recv_buf[:n]
        return res

    def _recv_until(self, delimiter: bytes) -> bytes:
        while delimiter not in self._recv_buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            self._recv_buf.extend(chunk)
        pos = self._recv_buf.find(delimiter)
        if pos == -1:
            res = bytes(self._recv_buf)
            self._recv_buf.clear()
            return res
        res = bytes(self._recv_buf[: pos + len(delimiter)])
        del self._recv_buf[: pos + len(delimiter)]
        return res

    def send_http(self, body: bytes) -> tuple[bytes, bytes]:
        p = (
            b"POST / HTTP/1.1\r\n"
            b"Content-Type: application/x-www-form-urlencoded\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n"
            b"Expect: 100-continue\r\n"
            b"Connection: keep-alive\r\n"
            b"Host: " + f"{self.host}:{self.port}".encode() + b"\r\n\r\n"
        )
        self.sock.sendall(p)
        self._recv_until(b"\r\n\r\n")  # 100 Continue

        if is_device_login_kick(bytes(self._recv_buf)):
            raise DeviceLoginKickException("User logged in from another device (premature kick in buffer)")

        self.sock.sendall(body)
        hdr = self._recv_until(b"\r\n\r\n")

        cl = 0
        for line in hdr.decode("ascii", errors="ignore").split("\r\n"):
            if line.lower().startswith("content-length:"):
                cl = int(line.split(":")[1].strip())
                break

        body_data = self._recv_exact(cl)
        if is_device_login_kick(body_data):
            raise DeviceLoginKickException(
                "User logged in from mobile device (Server returned kick signature: 00 00 00 05 00 00 00 00 65)"
            )

        return hdr, body_data


def pick_page_best(opponents: list[dict]) -> dict | None:
    """Selects the rival with highest +points on the page, tie-breaking on lowest power."""
    if not opponents:
        return None
    return max(opponents, key=lambda r: (r.get("points", 0), -r.get("power", 0)))


def _summarize_opponents(opponents: list[dict]) -> list[dict]:
    return [
        {
            "slot": r.get("slot", 0),
            "name": r.get("name", ""),
            "level": r.get("level", 0),
            "power": r.get("power", 0),
            "points": r.get("points", 0),
        }
        for r in opponents
    ]


def hunt_best_opponent(
    refresh_fn,
    match_num: int,
    target_matches: int,
    hunt_seconds: float = DEFAULT_HUNT_MINUTES * 60.0,
    cooldown_until: float = 0.0,
    refresh_interval: float = DEFAULT_REFRESH_INTERVAL,
    max_snipe_seconds: float = DEFAULT_SNIPE_TIMEOUT_SECONDS,
    clock_fn=time.monotonic,
    sleep_fn=time.sleep,
    progress_cb=None,
) -> tuple[dict | None, dict]:
    """
    Executes the two-phase best-point rival search for one match:
      - Phase A (Hunting for >= `hunt_seconds` and until `cooldown_until`):
          Refreshes via `refresh_fn()` and tracks `best_max_points`.
          Whenever a rival with strictly higher points appears, raises `best_max_points`
          and continues refreshing in hopes of seeing an even higher value.
      - Phase B (Target Lock / Snipe after hunt window & cooldown end):
          Refreshes until a rival with `points >= best_max_points` appears, then returns it.

    Returns (chosen_opponent, metrics_dict).
    """
    hunt_start = clock_fn()
    hunt_deadline = max(hunt_start + max(0.0, hunt_seconds), cooldown_until)

    best_max_points: int | None = None
    best_ever_opponent: dict | None = None
    refresh_count = 0
    latest_opponents: list[dict] = []
    empty_streak = 0
    last_state_push = -999.0

    log_activity(
        f"[🔍] Match {match_num}/{target_matches} — Phase A: Hunting highest +Points "
        f"for {max(0.0, hunt_deadline - hunt_start):.0f}s..."
    )

    # -------------------------
    # PHASE A: HUNT / SCOUT
    # -------------------------
    while True:
        opponents = refresh_fn()
        refresh_count += 1
        now = clock_fn()

        if opponents:
            empty_streak = 0
            latest_opponents = opponents
            page_best = pick_page_best(opponents)
            pts_summary = ", ".join(f"S{r['slot']}:+{r['points']}" for r in opponents)

            if best_max_points is None:
                best_max_points = page_best["points"]
                best_ever_opponent = page_best
                log_activity(
                    f"[★] Match {match_num} Refresh #{refresh_count} [{pts_summary}] -> "
                    f"Initial max set: +{best_max_points} ({page_best['name']}, Lv.{page_best['level']}, Power {page_best['power']:,})"
                )
            elif page_best["points"] > best_max_points:
                old_max = best_max_points
                best_max_points = page_best["points"]
                best_ever_opponent = page_best
                log_activity(
                    f"[🔥] Match {match_num} Refresh #{refresh_count} [{pts_summary}] -> "
                    f"NEW MAX +{best_max_points} (up from +{old_max}, {page_best['name']})! Continuing hunt for higher..."
                )
            elif refresh_count % 15 == 0:
                rem_h = max(0, int(hunt_deadline - now))
                log_activity(
                    f"[*] Hunt #{refresh_count} [{pts_summary}] | Current Max: +{best_max_points} | Hunt Left: {rem_h}s"
                )
        else:
            empty_streak += 1
            if empty_streak >= 10:
                log_activity("[!] Opponent list returned empty 10 consecutive times during hunt.")

        if progress_cb and (now - last_state_push >= 4.0 or refresh_count == 1):
            last_state_push = now
            progress_cb(
                phase="hunting",
                current_match=match_num,
                current_max_points=best_max_points or 0,
                refresh_count=refresh_count,
                hunt_remaining_sec=max(0, int(hunt_deadline - now)),
                cooldown_remaining_sec=max(0, int(cooldown_until - now)),
                last_opponents=_summarize_opponents(latest_opponents),
            )

        if now >= hunt_deadline and now >= cooldown_until:
            page_best = pick_page_best(latest_opponents)
            if page_best and best_max_points is not None and page_best["points"] >= best_max_points:
                log_activity(
                    f"[🎯] Hunt window complete & current page already holds max +{page_best['points']}: "
                    f"Slot [{page_best['slot']}] {page_best['name']} (Power {page_best['power']:,})"
                )
                return page_best, {
                    "best_max_points": best_max_points,
                    "best_ever_opponent": best_ever_opponent,
                    "refreshes": refresh_count,
                    "snipe_fallback": False,
                }
            break

        wait_s = min(refresh_interval, max(0.05, hunt_deadline - now))
        sleep_fn(wait_s)

    # -------------------------
    # PHASE B: TARGET LOCK / SNIPE
    # -------------------------
    log_activity(
        f"[🎯] Match {match_num}/{target_matches} — Phase B: 6-min hunt finished ({refresh_count} refreshes). "
        f"Refreshing until opponent with >= +{best_max_points or 0} Points appears..."
    )
    snipe_start = clock_fn()
    best_snipe_candidate: dict | None = None

    while True:
        if max_snipe_seconds > 0 and (clock_fn() - snipe_start) >= max_snipe_seconds and latest_opponents:
            fallback = pick_page_best(latest_opponents)
            log_activity(
                f"[⚠️] Snipe safety timeout ({max_snipe_seconds:.0f}s) reached; selecting best current rival: "
                f"Slot [{fallback['slot']}] {fallback['name']} (+{fallback['points']} Points)."
            )
            return fallback, {
                "best_max_points": best_max_points or fallback["points"],
                "best_ever_opponent": best_ever_opponent or fallback,
                "refreshes": refresh_count,
                "snipe_fallback": True,
            }

        opponents = refresh_fn()
        refresh_count += 1
        now = clock_fn()

        if opponents:
            latest_opponents = opponents
            page_best = pick_page_best(opponents)
            if best_snipe_candidate is None or (
                page_best["points"], -page_best["power"]
            ) > (
                best_snipe_candidate["points"], -best_snipe_candidate["power"]
            ):
                best_snipe_candidate = page_best

            if best_max_points is None or page_best["points"] >= best_max_points:
                pts_summary = ", ".join(f"S{r['slot']}:+{r['points']}" for r in opponents)
                log_activity(
                    f"[✅] SNIPED TARGET on Refresh #{refresh_count} [{pts_summary}] -> "
                    f"Slot [{page_best['slot']}] {page_best['name']} (Lv.{page_best['level']} | "
                    f"Power {page_best['power']:,} | +{page_best['points']} Points, Target >= +{best_max_points or 0})"
                )
                return page_best, {
                    "best_max_points": best_max_points or page_best["points"],
                    "best_ever_opponent": best_ever_opponent or page_best,
                    "refreshes": refresh_count,
                    "snipe_fallback": False,
                }

            if refresh_count % 10 == 0:
                pts_summary = ", ".join(f"S{r['slot']}:+{r['points']}" for r in opponents)
                log_activity(
                    f"[*] Snipe #{refresh_count} [{pts_summary}] | Seeking >= +{best_max_points} "
                    f"(Best in snipe so far: +{best_snipe_candidate['points']})"
                )

        if progress_cb and (now - last_state_push >= 4.0):
            last_state_push = now
            progress_cb(
                phase="sniping",
                current_match=match_num,
                current_max_points=best_max_points or 0,
                refresh_count=refresh_count,
                hunt_remaining_sec=0,
                cooldown_remaining_sec=0,
                last_opponents=_summarize_opponents(latest_opponents),
            )

        sleep_fn(refresh_interval)


def _connect_session(account: str, password: str, server_id: int) -> BattleCenterServiceSession:
    gw_token, srv_ip, srv_port = gateway_login(account, password, server_id)
    if not gw_token:
        raise RuntimeError("Gateway login authentication failed.")
    bot = BattleCenterServiceSession(srv_ip, srv_port, gw_token, server_id)
    bot.login()
    return bot


def run_battle_center_service(
    target_matches: int = 3,
    hunt_minutes: float = DEFAULT_HUNT_MINUTES,
    cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
    refresh_interval: float = DEFAULT_REFRESH_INTERVAL,
    combat_time: int = 3,
    snipe_timeout_seconds: float = DEFAULT_SNIPE_TIMEOUT_SECONDS,
    account: str = "tx263424183",
    password: str = "380746",
    server_id: int = 182,
    attacking_team: list[tuple[int, int]] | None = None,
    dry_run: bool = False,
):
    my_pid = os.getpid()
    hunt_seconds = max(0.0, float(hunt_minutes) * 60.0)
    log_activity("=" * 65)
    log_activity(f"BATTLE CENTER BEST-POINT SERVICE STARTED (PID: {my_pid})")
    log_activity(
        f"Target Matches: {target_matches} | Hunt Window: {hunt_minutes} min ({hunt_seconds:.0f}s) | "
        f"Post-Match Cooldown: {cooldown_seconds:.0f}s | Refresh Interval: {refresh_interval:.1f}s"
    )
    log_activity(f"Account: {account} | Server: {server_id} | Dry-Run: {dry_run}")
    log_activity("=" * 65)

    matches_log: list[dict] = []
    update_state(
        status="running",
        service_name="battle_center",
        target_matches=target_matches,
        completed_matches=0,
        hunt_minutes=hunt_minutes,
        phase="connecting",
        current_match=0,
        current_max_points=0,
        refresh_count=0,
        hunt_remaining_sec=int(hunt_seconds),
        cooldown_remaining_sec=0,
        last_opponents=[],
        matches_log=matches_log,
        pid=my_pid,
        start_time=format_ist_timestamp(),
        device_login_alert=False,
        message=f"Starting Battle Center best-point hunt ({target_matches} matches, {hunt_minutes} min hunt/match)...",
    )

    if dry_run:
        log_activity("[DRY-RUN] Simulating Battle Center Best-Point flow (no live packets sent).")
        sample_pages = [
            [{"slot": 1, "name": "PlayerA", "level": 82, "power": 65000, "points": 32},
             {"slot": 2, "name": "PlayerB", "level": 83, "power": 71000, "points": 34},
             {"slot": 3, "name": "PlayerC", "level": 84, "power": 74000, "points": 44}],
            [{"slot": 1, "name": "PlayerD", "level": 81, "power": 60000, "points": 36},
             {"slot": 2, "name": "PlayerE", "level": 82, "power": 68000, "points": 40},
             {"slot": 3, "name": "PlayerF", "level": 83, "power": 69000, "points": 44}],
        ]
        idx = {"i": 0}
        t_sim = {"now": 0.0}

        def _fake_clock():
            return t_sim["now"]

        def _fake_sleep(dt):
            t_sim["now"] += dt

        def _fake_refresh():
            page = sample_pages[idx["i"] % len(sample_pages)]
            idx["i"] += 1
            return page

        chosen, meta = hunt_best_opponent(
            refresh_fn=_fake_refresh,
            match_num=1,
            target_matches=target_matches,
            hunt_seconds=10.0,
            cooldown_until=0.0,
            refresh_interval=2.0,
            clock_fn=_fake_clock,
            sleep_fn=_fake_sleep,
        )
        log_activity(f"[DRY-RUN] Selected: {chosen} | Meta: {meta}")
        update_state(
            status="sleep",
            phase="idle",
            pid=None,
            last_run=format_ist_timestamp(),
            message="[DRY-RUN] Simulated Battle Center run finished.",
        )
        return

    bot_holder = {"bot": None}

    def ensure_bot() -> BattleCenterServiceSession:
        if bot_holder["bot"] is None:
            log_activity(f"[*] Connecting to Gateway & World Server (Account: {account}, S{server_id})...")
            bot_holder["bot"] = _connect_session(account, password, server_id)
            log_activity("[+] World session established.")
        return bot_holder["bot"]

    def safe_refresh_opponents() -> list[dict]:
        """Executes Cmd 1602 with automatic session reconnect on transient socket errors."""
        last_err = None
        for attempt in range(1, 5):
            bot = ensure_bot()
            try:
                res = bot.query_opponents(show_table=False)
                if res.get("status") == 0:
                    return res.get("opponents", [])
                log_activity(f"[!] Cmd 1602 returned status {res.get('status')} (attempt {attempt}/4).")
                time.sleep(2.0)
            except DeviceLoginKickException:
                raise
            except Exception as e:
                last_err = e
                log_activity(f"[!] Refresh socket/protocol error ({e}) — reconnecting (attempt {attempt}/4)...")
                try:
                    bot.close()
                except Exception:
                    pass
                bot_holder["bot"] = None
                time.sleep(3.0)
        if last_err:
            raise last_err
        return []

    def _progress_cb(**fields):
        m_num = fields.get("current_match", 1)
        phase = fields.get("phase", "hunting")
        max_pts = fields.get("current_max_points", 0)
        rem_h = fields.get("hunt_remaining_sec", 0)
        ref_cnt = fields.get("refresh_count", 0)
        msg = (
            f"Match {m_num}/{target_matches} ({phase}): Max seen +{max_pts} pts | "
            f"Refreshes: {ref_cnt}" + (f" | Hunt left: {rem_h}s" if rem_h > 0 else " | Waiting for target")
        )
        update_state(message=msg, **fields)

    try:
        ensure_bot().query_status()
        completed = 0
        cooldown_until = 0.0

        for match_num in range(1, target_matches + 1):
            log_activity("\n" + "-" * 65)
            log_activity(f" ⚔️ STARTING MATCH {match_num}/{target_matches} BEST-POINT CYCLE")
            log_activity("-" * 65)

            chosen, metrics = hunt_best_opponent(
                refresh_fn=safe_refresh_opponents,
                match_num=match_num,
                target_matches=target_matches,
                hunt_seconds=hunt_seconds,
                cooldown_until=cooldown_until,
                refresh_interval=refresh_interval,
                max_snipe_seconds=snipe_timeout_seconds,
                progress_cb=_progress_cb,
            )

            if not chosen:
                log_activity(f"[-] Could not find any opponent for Match {match_num}. Stopping.")
                break

            # Execute challenge with cooldown retry protection
            challenged_ok = False
            final_chosen = chosen
            for retry_idx in range(1, 5):
                update_state(
                    phase="battling",
                    current_match=match_num,
                    current_max_points=metrics["best_max_points"],
                    refresh_count=metrics["refreshes"],
                    hunt_remaining_sec=0,
                    cooldown_remaining_sec=0,
                    message=f"Match {match_num}/{target_matches}: Challenging {final_chosen['name']} (+{final_chosen['points']} pts)...",
                )
                bot = ensure_bot()
                st_chal, _ = bot.challenge(slot=final_chosen["slot"], attacking_team=attacking_team)
                if st_chal == 0:
                    challenged_ok = True
                    break

                log_activity(
                    f"[!] Cmd 1603 rejected (status={st_chal}) on attempt {retry_idx}/4. "
                    "Waiting 15s (in case Challenge CD has a few seconds left)..."
                )
                time.sleep(15.0)
                new_opps = safe_refresh_opponents()
                if new_opps:
                    cand = pick_page_best(new_opps)
                    if cand:
                        final_chosen = cand

            if not challenged_ok:
                log_activity(
                    "[!] Challenge remained rejected after retries — daily challenge attempts may already be used up."
                )
                break

            # Simulate combat & heartbeats
            waited = 0
            while waited < combat_time:
                step = min(3, combat_time - waited)
                time.sleep(step)
                waited += step
                if waited < combat_time:
                    ensure_bot().in_battle_heartbeat()

            st_settle, _ = ensure_bot().settle_victory()
            ensure_bot().return_to_city()

            completed += 1
            entry = {
                "match": match_num,
                "slot": final_chosen["slot"],
                "name": final_chosen["name"],
                "level": final_chosen["level"],
                "power": final_chosen["power"],
                "points": final_chosen["points"],
                "max_seen": metrics["best_max_points"],
                "refreshes": metrics["refreshes"],
                "settle_status": st_settle,
                "time": format_ist_timestamp(),
            }
            matches_log.append(entry)

            if match_num < target_matches:
                cooldown_until = time.monotonic() + cooldown_seconds
                log_activity(
                    f"[⏳] Match {match_num} complete (+{final_chosen['points']} pts vs {final_chosen['name']}). "
                    f"5-min cooldown started ({cooldown_seconds:.0f}s); next hunt starts immediately."
                )

            update_state(
                completed_matches=completed,
                matches_log=matches_log,
                cooldown_remaining_sec=int(cooldown_seconds) if match_num < target_matches else 0,
                message=f"Completed {completed}/{target_matches} Battle Center match(es) (+{final_chosen['points']} pts).",
            )

        summary_msg = f"Completed Battle Center Best-Point run: {completed}/{target_matches} matches finished."
        log_activity(f"[+] {summary_msg}")
        update_state(
            status="sleep",
            phase="done",
            completed_matches=completed,
            hunt_remaining_sec=0,
            cooldown_remaining_sec=0,
            pid=None,
            last_run=format_ist_timestamp(),
            device_login_alert=False,
            message=summary_msg,
        )

    except DeviceLoginKickException as e:
        alert_msg = "DEVICE LOGIN DETECTED: You logged into your account from another device! Service stopped immediately."
        log_activity(f"[ALERT] {alert_msg}")
        log_activity(f"Details: {e}")
        update_state(
            status="sleep",
            phase="idle",
            pid=None,
            device_login_alert=True,
            message=alert_msg,
        )

    except Exception as e:
        tb = traceback.format_exc()
        err_msg = f"Battle Center service encountered an error: {e}"
        log_activity(f"[-] {err_msg}")
        log_activity(f"Traceback:\n{tb}")
        update_state(
            status="sleep",
            phase="error",
            pid=None,
            message=err_msg,
        )

    finally:
        if bot_holder["bot"]:
            try:
                bot_holder["bot"].close()
            except Exception:
                pass
        log_activity("[*] Battle Center service entered SLEEP mode.")


def main():
    parser = argparse.ArgumentParser(description="Battle Center Best-Point Background Service")
    parser.add_argument("--matches", "-m", type=int, default=3, choices=[1, 2, 3], help="Number of daily matches (default: 3)")
    parser.add_argument("--hunt-minutes", type=float, default=DEFAULT_HUNT_MINUTES, help="Scout/hunt window per match in minutes (default: 6)")
    parser.add_argument("--cooldown-seconds", type=float, default=DEFAULT_COOLDOWN_SECONDS, help="Post-match cooldown in seconds (default: 300 = 5 min)")
    parser.add_argument("--refresh-interval", type=float, default=DEFAULT_REFRESH_INTERVAL, help="Seconds between Cmd 1602 refreshes (default: 2.0)")
    parser.add_argument("--snipe-timeout", type=float, default=DEFAULT_SNIPE_TIMEOUT_SECONDS, help="Safety timeout for post-hunt snipe in seconds (default: 900)")
    parser.add_argument("--combat-time", "-c", type=int, default=3, help="Combat simulation seconds (default: 3)")
    parser.add_argument("--account", "-a", default="tx263424183", help="Account username (default: tx263424183)")
    parser.add_argument("--password", "-p", default="380746", help="Account password")
    parser.add_argument("--server-id", "-s", type=int, default=182, help="Server ID (default: 182)")
    parser.add_argument("--team", default=None, help="Optional attacking team override uid1:stat1,...")
    parser.add_argument("--dry-run", action="store_true", help="Simulate best-point hunt logic offline without live server requests")
    args = parser.parse_args()

    run_battle_center_service(
        target_matches=args.matches,
        hunt_minutes=args.hunt_minutes,
        cooldown_seconds=args.cooldown_seconds,
        refresh_interval=args.refresh_interval,
        combat_time=args.combat_time,
        snipe_timeout_seconds=args.snipe_timeout,
        account=args.account,
        password=args.password,
        server_id=args.server_id,
        attacking_team=parse_team_arg(args.team),
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
