#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Victory Road (Champion Road) Box Claim Tool (victory_road.py)

Reverse-Engineered Protocol:
  - Cmd 2501 (0x09c5): Query Victory Road Status (payload: 66)
  - Cmd 2504 (0x09c8): Claim Victory Road Box 1..15 (payload: 66 <72 ^ box_id>)

Provides an interactive menu-driven CLI (1-15) to claim any Victory Road box
reward on demand, plus optional CLI flags for scripted single-box runs.
"""

import argparse
import struct
import sys
import time

# Ensure UTF-8 output on Windows consoles
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from login_account import GameSession, gateway_login, xor_crypt

# ==========================================
# PROTOCOL CONSTANTS
# ==========================================
CMD_VICTORY_ROAD_INFO = 2501       # 0x09c5 - Query Victory Road Status
CMD_VICTORY_ROAD_BOX_CLAIM = 2504  # 0x09c8 - Claim Victory Road Box (1..15)

PLAINTEXT_VICTORY_INFO = bytes.fromhex("66")

# Verified Decrypted Plaintexts for Boxes 1..15
# Pattern: 0x66 followed by (0x72 ^ box_number)
BOX_CLAIM_PAYLOADS = {
    1: bytes.fromhex("6673"),
    2: bytes.fromhex("6670"),
    3: bytes.fromhex("6671"),
    4: bytes.fromhex("6676"),
    5: bytes.fromhex("6677"),
    6: bytes.fromhex("6674"),
    7: bytes.fromhex("6675"),
    8: bytes.fromhex("667a"),
    9: bytes.fromhex("667b"),
    10: bytes.fromhex("6678"),
    11: bytes.fromhex("6679"),
    12: bytes.fromhex("667e"),
    13: bytes.fromhex("667f"),
    14: bytes.fromhex("667c"),
    15: bytes.fromhex("667d"),
}


def build_box_claim_packet(token_prefix: bytes, session_token_str: str, box_num: int) -> bytes:
    """Builds the full binary HTTP body for claiming Victory Road Box `box_num` (1-15)."""
    payload = BOX_CLAIM_PAYLOADS.get(box_num)
    if payload is None:
        raise ValueError(f"Invalid box number {box_num}. Must be between 1 and 15.")
    enc = xor_crypt(payload, session_token_str)
    return token_prefix + struct.pack(">I", CMD_VICTORY_ROAD_BOX_CLAIM) + enc


def query_victory_road_status(bot: GameSession) -> tuple[int, bytes]:
    """Queries Victory Road state (Cmd 2501)."""
    enc = xor_crypt(PLAINTEXT_VICTORY_INFO, bot.session_token_str)
    body = bot.token_prefix + struct.pack(">I", CMD_VICTORY_ROAD_INFO) + enc
    _, resp = bot.send_http(body)
    status = resp[4] if len(resp) >= 5 else -1
    dec = xor_crypt(resp[9:], bot.session_token_str) if status == 0 and len(resp) > 9 else b""
    return status, dec


def claim_victory_box(bot: GameSession | None, box_num: int, dry_run: bool = False) -> bool:
    """Claims a single Victory Road box (1-15) using Cmd 2504."""
    payload = BOX_CLAIM_PAYLOADS.get(box_num)
    if payload is None:
        print(f"[!] Invalid Box number {box_num}. Must be 1 to 15.")
        return False

    print("\n" + "=" * 65)
    print(f" [VICTORY ROAD] CLAIMING BOX #{box_num} (Cmd {CMD_VICTORY_ROAD_BOX_CLAIM} / 0x{CMD_VICTORY_ROAD_BOX_CLAIM:04x})")
    print("=" * 65)
    print(f"[*] Box Number:        #{box_num}")
    print(f"[*] Decrypted Payload: {payload.hex()}")

    if dry_run:
        sample_tok = "8W824iN86EW2MGZlnYr2VfpQJl1NaPCvLXeAaoNz/x0="
        sample_prefix = bytes([len(sample_tok)]) + sample_tok.encode("ascii")
        sample_pkt = build_box_claim_packet(sample_prefix, sample_tok, box_num)
        print(f"[DRY-RUN] Encrypted Payload (sample token): {sample_pkt[-2:].hex()}")
        print(f"[DRY-RUN] Full Packet ({len(sample_pkt)} bytes): {sample_pkt.hex()}")
        return True

    if bot is None:
        print("[!] Active game session required.")
        return False

    body = build_box_claim_packet(bot.token_prefix, bot.session_token_str, box_num)
    print(f"[*] Encrypted Payload: {body[-2:].hex()} ({len(body)} bytes total)")
    _, resp = bot.send_http(body)

    status = resp[4] if len(resp) >= 5 else -1
    if status == 0:
        print(f"[+] [SUCCESS] Box #{box_num} claimed! Server response: {len(resp)} bytes")
        if len(resp) > 9:
            dec = xor_crypt(resp[9:], bot.session_token_str)
            print(f"    Decrypted reward data ({len(dec)}B): {dec[:48].hex()}" + ("..." if len(dec) > 48 else ""))
        return True

    print(f"[!] Box #{box_num} claim rejected (status={status}).")
    print("    Possible reasons: Box already claimed, stage not cleared yet, or chest locked.")
    if len(resp) > 9:
        dec_err = xor_crypt(resp[9:], bot.session_token_str)
        print(f"    Server payload ({len(dec_err)}B): {dec_err[:32].hex()}")
    return False


def print_menu():
    """Displays the interactive 1-15 Victory Road Box Claim menu."""
    print("\n" + "-" * 65)
    print(" Victory Road — Box Claim Menu (Cmd 2504)")
    print("-" * 65)
    for row in range(5):
        cols = []
        for col in range(3):
            box_id = row + 1 + col * 5
            hex_str = BOX_CLAIM_PAYLOADS[box_id].hex()
            cols.append(f"[{box_id:2d}] Box {box_id:2d} ({hex_str})")
        print("   " + "   ".join(cols))
    print("-" * 65)
    print("   [ s] Check Victory Road status (Cmd 2501)")
    print("   [ q] Quit program")
    print("-" * 65)


def run_interactive_menu(bot: GameSession | None, dry_run: bool = False):
    """Runs the menu-driven loop allowing selection of Boxes 1-15."""
    while True:
        print_menu()
        try:
            choice = input("\n[?] Choose Box (1-15), 's' for status, or 'q' to quit: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n[*] Exiting...")
            break

        lower = choice.lower()
        if lower in {"q", "quit", "exit"}:
            print("[*] Goodbye!")
            break

        if lower in {"s", "status"}:
            if dry_run:
                print("[DRY-RUN] Skipping live Victory Road status query (Cmd 2501).")
            elif bot is not None:
                st, dec = query_victory_road_status(bot)
                if st == 0 and dec:
                    active_node = dec[1] if len(dec) > 1 else 0
                    print(f"[+] [2501] Status OK ({len(dec)} bytes) | active_node=0x{active_node:02x}")
                else:
                    print(f"[!] [2501] Query returned status={st}")
            continue

        if not choice.isdigit():
            print("[!] Invalid input. Please enter a number from 1 to 15 (or 'q' to quit).")
            continue

        box_num = int(choice)
        if not (1 <= box_num <= 15):
            print("[!] Choice out of range. Please choose between 1 and 15.")
            continue

        claim_victory_box(bot, box_num, dry_run=dry_run)
        time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description="Pokemon Remake - Victory Road Box Claimer (1-15)")
    parser.add_argument("--account", "-a", default="tx263424183", help="Account username (default: tx263424183)")
    parser.add_argument("--password", "-p", default="380746", help="Account password (default: 380746)")
    parser.add_argument("--server-id", "-s", default=182, type=int, help="Server ID (default: 182)")
    parser.add_argument("--box", "-b", default=None, type=int, help="Directly claim a specific box (1-15) without menu")
    parser.add_argument("--dry-run", action="store_true", help="Build and inspect packets offline without connecting")
    args = parser.parse_args()

    print("=" * 65)
    print(" 🏆 POKEMON REMAKE - VICTORY ROAD BOX CLAIMER (1-15)")
    print("=" * 65)

    if args.dry_run:
        print("[*] Running in DRY-RUN mode (no network connection or packets sent).")
        if args.box is not None:
            claim_victory_box(None, args.box, dry_run=True)
        else:
            run_interactive_menu(None, dry_run=True)
        return

    token, srv_ip, srv_port = gateway_login(args.account, args.password, args.server_id)
    if not token:
        print("[!] Gateway login failed.")
        sys.exit(1)

    bot = GameSession(srv_ip, srv_port, token, args.server_id)
    try:
        bot.login()

        if args.box is not None:
            claim_victory_box(bot, args.box, dry_run=False)
        else:
            run_interactive_menu(bot, dry_run=False)
    finally:
        bot.close()


if __name__ == "__main__":
    main()
