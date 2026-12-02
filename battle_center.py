#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Battle Center Automated Bot (battle_center.py)

Dedicated to Battle Center (对战中心 / Arena PvP) operations:
  - Cmd 1601 (0x0641): Query Battle Center Status, Points & Daily Attempts (empty body)
  - Cmd 1602 (0x0642): Query & Dynamically Decrypt Rival List (name, lvl, power, +points, pets)
  - Cmd 1603 (0x0643): Initiate Challenge against selected Slot (1-3) + attacking lineup
  - Cmd 1604 (0x0644): Settle Battle Victory & Claim Arena Rewards
  - Cmd 2002 (0x07d2): Return to City Scene

Uses login_account.py for authentication and session management.
"""

import argparse
import os
import struct
import sys
import time

# Ensure UTF-8 output on Windows consoles
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Ensure imports resolve whether running from root or scripts/
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

from login_account import (
    GameSession,
    encode_int_field,
    encode_string_field,
    gateway_login,
    xor_crypt,
)

# ==========================================
# PROTOCOL COMMAND IDS & CRYPTO
# ==========================================
CMD_BATTLE_CENTER_INFO = 1601       # 0x0641 - Query Status, Rank & Attempts (empty body)
CMD_BATTLE_CENTER_OPPONENTS = 1602  # 0x0642 - Query Rival List & Leaderboard (empty body)
CMD_BATTLE_CENTER_CHALLENGE = 1603  # 0x0643 - Start Battle / Challenge Opponent
CMD_BATTLE_CENTER_SETTLE = 1604     # 0x0644 - Settle Victory & Claim Rewards
CMD_HEARTBEAT_BATTLE = 1000         # 0x03e8 - In-Battle Heartbeat Keep-Alive
CMD_RETURN_CITY = 2002              # 0x07d2 - Return to City Scene

# Inner static protobuf XOR mask ("saturn" reversed)
INNER_XOR_KEY = b"nrutas"

# Verified attacking lineup from live Cmd 1603 capture [(pet_uid, stat_val), ...]
DEFAULT_ATTACKING_TEAM = [
    (186500760, 27064),
    (186534054, 13745),
    (186567735, 18718),
]

# Legacy 64-byte Cmd 1603 challenge payload fallback (slot 2)
PLAINTEXT_1603_CHALLENGE = bytes.fromhex(
    "6670677c69a2f5892d64bc297c7a7dadf98a36628d40737b6693e2803963fb5f677c69e3fe852d64ec567c7a66aeed8d3963c455677c69aef68b2d64ce53"
)

# Settle Victory Payload (Cmd 1604, protobuf f1=1, f2=7425 XOR nrutas)
PLAINTEXT_1604_SETTLE = bytes.fromhex("667365f55b")

# In-Battle Heartbeat Keep-Alive
PLAINTEXT_HEARTBEAT_1000 = bytes.fromhex("6672")


# ==========================================
# DYNAMIC CRYPTO & PROTOBUF CODEC
# ==========================================
def derive_server_key(session_token: str) -> bytes:
    """
    Derives the 44-byte XOR key used by server protobuf responses and requests:
        derived_key[k] = session_token[k] ^ b"nrutas"[k % 6]
    """
    tok = session_token.encode("ascii")
    return bytes(tok[k] ^ INNER_XOR_KEY[k % len(INNER_XOR_KEY)] for k in range(len(tok)))


def crypt_server_protobuf(data: bytes, session_token: str) -> bytes:
    """Symmetric XOR encrypt/decrypt for Battle Center protobuf payloads."""
    derived = derive_server_key(session_token)
    return bytes(b ^ derived[i % len(derived)] for i, b in enumerate(data))


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Truncated protobuf varint")


def parse_pb_fields(buf: bytes) -> list[tuple[int, int, int | bytes]]:
    """Parses protobuf bytes into ordered (field_num, wire_type, value) tuples."""
    pos = 0
    fields = []
    while pos < len(buf):
        tag, pos = _read_varint(buf, pos)
        fnum, wt = tag >> 3, tag & 7
        if fnum == 0:
            raise ValueError(f"Invalid field number 0 at offset {pos}")
        if wt == 0:
            val, pos = _read_varint(buf, pos)
            fields.append((fnum, wt, val))
        elif wt == 1:
            val = struct.unpack("<Q", buf[pos : pos + 8])[0]
            pos += 8
            fields.append((fnum, wt, val))
        elif wt == 2:
            ln, pos = _read_varint(buf, pos)
            if ln > len(buf) - pos:
                raise ValueError(f"Length {ln} exceeds remaining {len(buf) - pos} bytes")
            val = buf[pos : pos + ln]
            pos += ln
            fields.append((fnum, wt, val))
        elif wt == 5:
            val = struct.unpack("<I", buf[pos : pos + 4])[0]
            pos += 4
            fields.append((fnum, wt, val))
        else:
            raise ValueError(f"Unsupported wire type {wt}")
    return fields


def _parse_pet_block(pet_bytes: bytes) -> dict:
    """Extracts core attributes from a defending pet protobuf block (f12)."""
    pet = {"uid": 0, "species_id": 0, "base_id": 0, "level": 0}
    try:
        for fn, wt, val in parse_pb_fields(pet_bytes):
            if wt == 0:
                if fn == 1:
                    pet["uid"] = val
                elif fn == 2:
                    pet["species_id"] = val
                elif fn == 3:
                    pet["base_id"] = val
                elif fn == 4:
                    pet["level"] = val
    except Exception:
        pass
    return pet


def parse_opponents_protobuf(pb_bytes: bytes) -> list[dict]:
    """Parses decrypted Cmd 1602 protobuf bytes into a list of rival dictionaries."""
    opponents = []
    for fnum, wt, val in parse_pb_fields(pb_bytes):
        if fnum != 1 or wt != 2 or not isinstance(val, bytes):
            continue

        rival = {
            "slot": 0,
            "uid": 0,
            "name": "",
            "level": 0,
            "avatar": "",
            "vip": 0,
            "power": 0,
            "rank": 0,
            "score": 0,
            "points": 0,
            "lineup_uids": [],
            "pets": [],
            "guild_id": 0,
            "guild_name": "",
        }
        for sf, swt, sval in parse_pb_fields(val):
            if sf == 1 and swt == 0:
                rival["slot"] = sval
            elif sf == 2 and swt == 0:
                rival["uid"] = sval
            elif sf == 3 and swt == 2:
                rival["name"] = sval.decode("utf-8", errors="replace").strip("\x00\r\n")
            elif sf == 4 and swt == 0:
                rival["level"] = sval
            elif sf == 5 and swt == 2:
                rival["avatar"] = sval.decode("utf-8", errors="replace").strip("\x00\r\n")
            elif sf == 6 and swt == 0:
                rival["vip"] = sval
            elif sf == 7 and swt == 0:
                rival["power"] = sval
            elif sf == 8 and swt == 0:
                rival["rank"] = sval
            elif sf == 9 and swt == 0:
                rival["score"] = sval
            elif sf == 10 and swt == 0:
                rival["points"] = sval
            elif sf == 11 and swt == 2:
                try:
                    for lf, lwt, lval in parse_pb_fields(sval):
                        if lf == 2 and lwt == 2:
                            txt = lval.decode("ascii", errors="ignore")
                            rival["lineup_uids"] = [int(x) for x in txt.split(",") if x.strip().isdigit()]
                except Exception:
                    pass
            elif sf == 12 and swt == 2:
                rival["pets"].append(_parse_pet_block(sval))
            elif sf == 15 and swt == 0:
                rival["guild_id"] = sval
            elif sf == 16 and swt == 2:
                rival["guild_name"] = sval.decode("utf-8", errors="replace").strip("\x00\r\n")

        opponents.append(rival)

    opponents.sort(key=lambda r: r.get("slot", 0))
    return opponents


def decode_opponents_response(resp_body: bytes, session_token: str) -> list[dict]:
    """Decrypts raw HTTP response body from Cmd 1602 and parses all rivals."""
    if len(resp_body) <= 9:
        return []
    pb = crypt_server_protobuf(resp_body[9:], session_token)
    return parse_opponents_protobuf(pb)


def build_challenge_protobuf(
    slot: int,
    attacking_team: list[tuple[int, int]] | None = None,
) -> bytes:
    """
    Builds dynamic Cmd 1603 protobuf payload:
      f1 = target slot (1, 2, or 3)
      f2 = repeated attacking pet entries [(pet_uid, stat_val), ...]
    """
    if slot not in (1, 2, 3):
        raise ValueError(f"Invalid opponent slot {slot}; must be 1, 2, or 3.")
    team = attacking_team if attacking_team else DEFAULT_ATTACKING_TEAM
    parts = [encode_int_field(1, slot)]
    for pet_uid, stat_val in team:
        pet_msg = encode_int_field(1, int(pet_uid)) + encode_int_field(2, int(stat_val))
        parts.append(encode_string_field(2, pet_msg))
    return b"".join(parts)


def parse_team_arg(team_str: str | None) -> list[tuple[int, int]] | None:
    """Parses '--team uid1:stat1,uid2:stat2,...' into [(uid, stat), ...]."""
    if not team_str:
        return None
    out = []
    for item in team_str.split(","):
        item = item.strip()
        if not item:
            continue
        if ":" in item:
            uid_s, stat_s = item.split(":", 1)
            out.append((int(uid_s.strip()), int(stat_s.strip())))
        else:
            out.append((int(item), 10000))
    return out if out else None


def print_opponents_table(opponents: list[dict]):
    """Displays parsed Cmd 1602 opponents cleanly."""
    if not opponents:
        print("[!] No opponents parsed.")
        return
    print("\n" + "-" * 78)
    print(f" {'Slot':<4} {'Name':<18} {'Lv':>3} {'VIP':>3} {'Power':>8} {'Rank':>5} {'Points':>7} {'Guild'}")
    print("-" * 78)
    for r in opponents:
        print(
            f" [{r['slot']}]  {r['name'][:17]:<18} {r['level']:>3} {r['vip']:>3} "
            f"{r['power']:>8,} {r['rank']:>5} {'+' + str(r['points']):>7} {r['guild_name']}"
        )
    print("-" * 78)


def select_opponent(
    opponents: list[dict],
    strategy: str = "weakest",
    target_slot: int | None = None,
) -> dict | None:
    """Selects an opponent from parsed Cmd 1602 rivals."""
    if not opponents:
        return None
    if target_slot is not None:
        for r in opponents:
            if r["slot"] == target_slot:
                return r
        return None
    if strategy == "highest_points":
        return max(opponents, key=lambda r: (r["points"], -r["power"]))
    # Default "weakest": prioritize highest points, tie-break lowest power
    return min(opponents, key=lambda r: (-r["points"], r["power"]))


class BattleCenterBot(GameSession):
    """
    Automates Battle Center interactions on top of GameSession with dynamic Cmd 1602/1603 parsing.
    """

    def query_status(self) -> dict:
        """
        Queries Battle Center profile (Cmd 1601).
        Returns status info dictionary including decoded protobuf fields if available.
        """
        print("\n[*] Querying Battle Center Status (Cmd 1601)...")
        body = self.token_prefix + struct.pack(">I", CMD_BATTLE_CENTER_INFO)
        _, resp = self.send_http(body)
        status = resp[4] if len(resp) >= 5 else -1

        result = {"status": status, "raw_len": len(resp), "pb_len": 0, "fields": []}
        if status == 0 and len(resp) > 9:
            pb = crypt_server_protobuf(resp[9:], self.session_token_str)
            result["pb_len"] = len(pb)
            try:
                result["fields"] = parse_pb_fields(pb)
                summary = ", ".join(f"f{fn}={v}" for fn, wt, v in result["fields"] if wt == 0)
                print(f"[+] Status: OK (0) | Data: {len(pb)}B | {summary}")
            except Exception:
                # Fallback display if payload isn't standard outer protobuf
                dec = xor_crypt(resp[9:], self.session_token_str)
                print(f"[+] Status: OK (0) | Data: {len(dec)}B | hex: {dec.hex()}")
        else:
            print(f"[!] Status query failed (status: {status})")
        return result

    def query_opponents(self, show_table: bool = True) -> dict:
        """
        Queries Battle Center opponent list (Cmd 1602) and dynamically decrypts all rivals.
        Returns dictionary with status and parsed `opponents` list.
        """
        print("\n[*] Querying Battle Center Opponents & Leaderboard (Cmd 1602)...")
        body = self.token_prefix + struct.pack(">I", CMD_BATTLE_CENTER_OPPONENTS)
        _, resp = self.send_http(body)
        status = resp[4] if len(resp) >= 5 else -1

        result = {"status": status, "raw_len": len(resp), "opponents": []}
        if status == 0 and len(resp) > 9:
            opponents = decode_opponents_response(resp, self.session_token_str)
            result["opponents"] = opponents
            print(f"[+] Opponents query OK (0) | Decoded {len(opponents)} rival(s) from {len(resp) - 9:,}B")
            if show_table:
                print_opponents_table(opponents)
        else:
            print(f"[!] Opponents query failed (status: {status})")
        return result

    def challenge(
        self,
        slot: int | None = None,
        attacking_team: list[tuple[int, int]] | None = None,
        custom_payload: bytes | None = None,
    ) -> tuple[int, bytes]:
        """
        Sends Cmd 1603 to initiate a battle challenge against `slot` (1-3).
        """
        if custom_payload is not None:
            enc_payload = xor_crypt(custom_payload, self.session_token_str)
            slot_desc = "custom payload"
        elif slot is not None:
            pb = build_challenge_protobuf(slot, attacking_team=attacking_team)
            enc_payload = crypt_server_protobuf(pb, self.session_token_str)
            slot_desc = f"Slot #{slot}"
        else:
            enc_payload = xor_crypt(PLAINTEXT_1603_CHALLENGE, self.session_token_str)
            slot_desc = "default legacy payload"

        body = self.token_prefix + struct.pack(">I", CMD_BATTLE_CENTER_CHALLENGE) + enc_payload
        print(f"\n[*] Sending Battle Challenge (Cmd 1603 -> {slot_desc}, {len(enc_payload)}B)...")
        _, resp = self.send_http(body)
        status = resp[4] if len(resp) >= 5 else -1
        dec = crypt_server_protobuf(resp[9:], self.session_token_str) if len(resp) > 9 else b""

        if status == 0:
            print(f"[+] Challenge accepted! Battle initiated (status: 0, response: {len(resp)} bytes)")
        else:
            print(f"[!] Challenge returned status: {status} (response: {len(resp)} bytes)")
            if dec:
                print(f"    Server payload (hex): {dec[:60].hex()}")
        return status, dec

    def in_battle_heartbeat(self):
        """Sends an in-battle keep-alive heartbeat (Cmd 1000)."""
        enc_hb = xor_crypt(PLAINTEXT_HEARTBEAT_1000, self.session_token_str)
        body = self.token_prefix + struct.pack(">I", CMD_HEARTBEAT_BATTLE) + enc_hb
        try:
            self.send_http(body)
        except Exception:
            pass

    def settle_victory(self, custom_payload: bytes | None = None) -> tuple[int, bytes]:
        """Sends Cmd 1604 to claim victory and receive rewards."""
        payload = custom_payload if custom_payload else PLAINTEXT_1604_SETTLE
        enc_payload = xor_crypt(payload, self.session_token_str)
        body = self.token_prefix + struct.pack(">I", CMD_BATTLE_CENTER_SETTLE) + enc_payload

        print("\n[*] Sending Victory Settlement (Cmd 1604)...")
        _, resp = self.send_http(body)
        status = resp[4] if len(resp) >= 5 else -1
        dec = crypt_server_protobuf(resp[9:], self.session_token_str) if len(resp) > 9 else b""

        if status == 0:
            print(f"[+] Battle Victory Claimed! (status: 0, response: {len(resp)} bytes)")
            if dec:
                print(f"    Reward data (hex first 60): {dec[:60].hex()}...")
        else:
            print(f"[!] Settle returned status: {status} (len: {len(resp)})")
            if dec:
                print(f"    Server response (hex): {dec[:60].hex()}")
        return status, dec

    def return_to_city(self):
        """Cleanly returns to city scene (Cmd 2002)."""
        body = self.token_prefix + struct.pack(">I", CMD_RETURN_CITY)
        try:
            self.send_http(body)
            print("[*] Returned to City Scene (Cmd 2002).")
        except Exception:
            pass

    def run_battle(
        self,
        combat_seconds: int = 3,
        round_num: int = 1,
        target_slot: int | None = None,
        strategy: str = "weakest",
        attacking_team: list[tuple[int, int]] | None = None,
    ) -> bool:
        """
        Executes a complete dynamic Battle Center round:
          1. Query current status (Cmd 1601)
          2. Query & decrypt dynamic opponent list (Cmd 1602)
          3. Pick target slot (explicit `target_slot` or `strategy`)
          4. Initiate challenge (Cmd 1603)
          5. Wait combat duration with keep-alive heartbeats (Cmd 1000)
          6. Settle victory & claim rewards (Cmd 1604)
          7. Return to City scene (Cmd 2002)
        """
        print("\n" + "=" * 65)
        print(f" ⚔️ BATTLE CENTER - DYNAMIC COMBAT ROUND #{round_num}")
        print("=" * 65)

        self.query_status()
        opp_res = self.query_opponents(show_table=True)
        opponents = opp_res.get("opponents", [])
        chosen = select_opponent(opponents, strategy=strategy, target_slot=target_slot)

        chosen_slot = chosen["slot"] if chosen else (target_slot or 1)
        if chosen:
            print(
                f"[🎯] Selected Rival: Slot [{chosen['slot']}] {chosen['name']} "
                f"(Lv.{chosen['level']} | Power: {chosen['power']:,} | +{chosen['points']} Points)"
            )
        else:
            print(f"[*] Could not parse rival list; falling back to Slot #{chosen_slot}.")

        st_chal, _ = self.challenge(slot=chosen_slot, attacking_team=attacking_team)
        if st_chal != 0:
            print("[!] Challenge not accepted (may already be in combat or attempts spent).")
            print("[*] Attempting settlement in case a battle was already in progress...")

        print(f"[*] Simulating combat ({combat_seconds}s)...")
        waited = 0
        while waited < combat_seconds:
            step = min(3, combat_seconds - waited)
            time.sleep(step)
            waited += step
            if waited < combat_seconds:
                self.in_battle_heartbeat()

        st_settle, _ = self.settle_victory()
        self.return_to_city()

        if st_settle == 0:
            print(f"\n[🎉] ROUND #{round_num} FINISHED SUCCESSFULLY!")
            return True
        print(f"\n[⚠️] Round #{round_num} settlement ended with status {st_settle}.")
        return False

    def run_multi_battles(
        self,
        count: int = 1,
        combat_seconds: int = 3,
        interval: float = 2.0,
        target_slot: int | None = None,
        strategy: str = "weakest",
        attacking_team: list[tuple[int, int]] | None = None,
    ):
        """Executes multiple dynamic Battle Center battle rounds in succession."""
        successes = 0
        print("\n" + "=" * 65)
        print(f" 🏟️  STARTING BATTLE CENTER BATCH ({count} rounds | strategy={strategy})")
        print("=" * 65)

        for i in range(1, count + 1):
            ok = self.run_battle(
                combat_seconds=combat_seconds,
                round_num=i,
                target_slot=target_slot,
                strategy=strategy,
                attacking_team=attacking_team,
            )
            if ok:
                successes += 1
            if i < count:
                print(f"[*] Waiting {interval}s before next round...")
                time.sleep(interval)

        print("\n" + "=" * 65)
        print(f" 📊 BATCH SUMMARY: {successes}/{count} rounds won successfully.")
        print("=" * 65)

    def run_interactive_menu(
        self,
        combat_seconds: int = 3,
        attacking_team: list[tuple[int, int]] | None = None,
    ):
        """Interactive menu: dynamically decrypts Cmd 1602 rivals and lets user pick Slot 1-3."""
        round_num = 0
        while True:
            self.query_status()
            opp_res = self.query_opponents(show_table=True)
            opponents = opp_res.get("opponents", [])

            print(" Options:")
            print("   [1/2/3] Challenge Slot 1, 2, or 3")
            print("   [  a  ] Auto-pick best target (highest +Points, lowest Power)")
            print("   [  r  ] Refresh opponents list (Cmd 1602)")
            print("   [  q  ] Quit")

            try:
                choice = input("\n[?] Select action: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                print("\n[*] Exiting...")
                break

            if choice in {"q", "quit", "exit"}:
                break
            if choice in {"r", "refresh"}:
                continue

            if choice == "a":
                chosen = select_opponent(opponents, strategy="weakest")
                slot_sel = chosen["slot"] if chosen else 1
            elif choice in {"1", "2", "3"}:
                slot_sel = int(choice)
            else:
                print("[!] Invalid choice. Enter 1, 2, 3, a, r, or q.")
                continue

            round_num += 1
            self.run_battle(
                combat_seconds=combat_seconds,
                round_num=round_num,
                target_slot=slot_sel,
                attacking_team=attacking_team,
            )


def main():
    parser = argparse.ArgumentParser(description="Pokemon Remake - Dynamic Battle Center Bot")
    parser.add_argument("--account", "-a", default="tx263424183", help="Account username (default: tx879961962)")
    parser.add_argument("--password", "-p", default="380746", help="Account password (default: 435782)")
    parser.add_argument("--server-id", "-s", default=182, type=int, help="Server ID (default: 182)")
    parser.add_argument(
        "--action",
        choices=["info", "opponents", "battle", "full", "menu"],
        default="full",
        help="Action: info, opponents, battle, full, menu (default: full)",
    )
    parser.add_argument("--slot", type=int, choices=[1, 2, 3], default=None, help="Explicit rival slot (1, 2, or 3)")
    parser.add_argument(
        "--strategy",
        choices=["weakest", "highest_points"],
        default="weakest",
        help="Auto-selection strategy when --slot is not set (default: weakest)",
    )
    parser.add_argument(
        "--team",
        default=None,
        help="Optional attacking team override as uid1:stat1,uid2:stat2,...",
    )
    parser.add_argument("--count", "-c", default=1, type=int, help="Number of battle rounds to run (default: 1)")
    parser.add_argument("--combat-time", "-t", default=3, type=int, help="Combat simulation seconds (default: 3)")
    parser.add_argument("--interval", "-i", default=2.0, type=float, help="Interval between rounds in seconds (default: 2.0)")
    args = parser.parse_args()

    attacking_team = parse_team_arg(args.team)

    print("=" * 65)
    print(" 🏟️  POKEMON REMAKE - DYNAMIC BATTLE CENTER BOT")
    print("=" * 65)
    print(f" • Target Account: {args.account}")
    print(f" • Server ID:      {args.server_id}")
    print(f" • Action:         {args.action}")
    print(f" • Strategy/Slot:  {f'Slot {args.slot}' if args.slot else args.strategy}")
    print(f" • Battle Rounds:  {args.count}")

    gw_token, s_ip, s_port = gateway_login(args.account, args.password, args.server_id)
    if not gw_token:
        print("[!] Gateway login failed.")
        sys.exit(1)

    bot = BattleCenterBot(s_ip, s_port, gw_token, args.server_id)
    try:
        bot.login()

        if args.action == "info":
            bot.query_status()
        elif args.action == "opponents":
            bot.query_opponents(show_table=True)
        elif args.action == "menu":
            bot.run_interactive_menu(combat_seconds=args.combat_time, attacking_team=attacking_team)
        elif args.action == "battle":
            if args.count > 1:
                bot.run_multi_battles(
                    count=args.count,
                    combat_seconds=args.combat_time,
                    interval=args.interval,
                    target_slot=args.slot,
                    strategy=args.strategy,
                    attacking_team=attacking_team,
                )
            else:
                bot.challenge(slot=args.slot or 1, attacking_team=attacking_team)
                time.sleep(args.combat_time)
                bot.settle_victory()
                bot.return_to_city()
        elif args.action == "full":
            if args.count > 1:
                bot.run_multi_battles(
                    count=args.count,
                    combat_seconds=args.combat_time,
                    interval=args.interval,
                    target_slot=args.slot,
                    strategy=args.strategy,
                    attacking_team=attacking_team,
                )
            else:
                bot.run_battle(
                    combat_seconds=args.combat_time,
                    round_num=1,
                    target_slot=args.slot,
                    strategy=args.strategy,
                    attacking_team=attacking_team,
                )

    except KeyboardInterrupt:
        print("\n[*] Interrupted by user.")
    finally:
        bot.close()
        print("[*] Session closed.")


if __name__ == "__main__":
    main()
