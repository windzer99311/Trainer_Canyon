#!/usr/bin/env python3
"""
Pokemon Remake / Pocket Pet (com.pocketpet.pocpet)
Victory Road Dynamic Auto-Clear Tool (victory_road_clear.py)

Flow:
  1. Query Victory Road state via Cmd 2501 (0x09c5, plaintext 08 00).
  2. If all 15 stages are already defeated (stage_idx >= 15), send Reset via
     Cmd 2506 (0x09ca, plaintext 08 00) to refresh the 15 opponents.
  3. Dynamically fight & clear every undefeated stage (stage_idx .. 14) one by one:
     - Cmd 2502 (enter stage battle with active team)
     - 3x Cmd 1000 in-battle heartbeats
     - Cmd 2503 (submit victory with enemy HP=0 and stage_idx in f5 when > 0)
  4. Auto-claim any unclaimed chests (1..stage_idx where f4[i] == 0) via Cmd 2504.
"""

import argparse
import struct
import sys
import time
from pathlib import Path

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from login_account import GameSession, gateway_login, xor_crypt

CMD_HEARTBEAT_BATTLE = 1000  # 0x03e8
CMD_VR_INFO = 2501           # 0x09c5
CMD_VR_ENTER = 2502          # 0x09c6
CMD_VR_RESULT = 2503         # 0x09c7
CMD_VR_CLAIM_BOX = 2504      # 0x09c8
CMD_VR_RESET = 2506          # 0x09ca

PLAINTEXT_HEARTBEAT_1000 = bytes.fromhex("6672")
DEFAULT_TEAM_UIDS = [186500760, 186880010, 186873760, 186567735, 186534054, 186870122]


def vr_crypt(data: bytes, tok_ascii: str) -> bytes:
    """Victory Road XOR cipher: tok[i % 44] ^ b'nrutas'[(i % 44) % 6]."""
    tb = tok_ascii.encode("ascii")
    n = len(tb)
    return bytes(b ^ tb[i % n] ^ b"nrutas"[(i % n) % 6] for i, b in enumerate(data))


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    res, shift = 0, 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        res |= (b & 0x7F) << shift
        if not (b & 0x80):
            return res, pos
        shift += 7
    raise ValueError("EOF varint")


def _encode_varint(v: int) -> bytes:
    out = bytearray()
    while v > 0x7F:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.append(v & 0x7F)
    return bytes(out)


def parse_pb(buf: bytes) -> list[tuple[int, int, object]]:
    pos = 0
    fields = []
    while pos < len(buf):
        tag, pos = _read_varint(buf, pos)
        fn, wt = tag >> 3, tag & 7
        if fn == 0:
            raise ValueError("fn=0")
        if wt == 0:
            v, pos = _read_varint(buf, pos)
            fields.append((fn, wt, v))
        elif wt == 1:
            fields.append((fn, wt, buf[pos : pos + 8]))
            pos += 8
        elif wt == 2:
            ln, pos = _read_varint(buf, pos)
            if pos + ln > len(buf):
                raise ValueError("len oob")
            fields.append((fn, wt, buf[pos : pos + ln]))
            pos += ln
        elif wt == 5:
            fields.append((fn, wt, buf[pos : pos + 4]))
            pos += 4
        else:
            raise ValueError(f"wt={wt}")
    return fields


def encode_pb(fields: list[tuple[int, int, object]]) -> bytes:
    out = bytearray()
    for fn, wt, val in fields:
        out.extend(_encode_varint((fn << 3) | wt))
        if wt == 0:
            out.extend(_encode_varint(int(val)))
        elif wt in (1, 5):
            out.extend(val)
        elif wt == 2:
            b = val.encode("utf-8") if isinstance(val, str) else val
            out.extend(_encode_varint(len(b)))
            out.extend(b)
    return bytes(out)


def to_dict(buf: bytes) -> dict[int, list[tuple[int, object]]]:
    d = {}
    for k, wt, v in parse_pb(buf):
        d.setdefault(k, []).append((wt, v))
    return d


def edit_pet_pb(
    pet_bytes: bytes,
    zero_hp: bool = False,
    skill_pp_overrides: dict[int, int] | None = None,
) -> bytes:
    fields = parse_pb(pet_bytes)
    out_fields = []
    for fn, wt, val in fields:
        if fn == 21 and zero_hp:
            continue
        if fn == 10 and wt == 2 and skill_pp_overrides:
            sfields = parse_pb(val)
            sid = next((v for k, _, v in sfields if k == 1), None)
            if sid in skill_pp_overrides:
                new_pp = skill_pp_overrides[sid]
                new_sfields = []
                for sk, swt, sv in sfields:
                    if sk == 3 and swt == 0:
                        if new_pp != 0:
                            new_sfields.append((sk, swt, new_pp))
                    else:
                        new_sfields.append((sk, swt, sv))
                out_fields.append((fn, wt, encode_pb(new_sfields)))
            else:
                out_fields.append((fn, wt, val))
        else:
            out_fields.append((fn, wt, val))
    return encode_pb(out_fields)


def send_vr_cmd(bot: GameSession, cmd: int, plaintext: bytes) -> tuple[int, bytes]:
    enc = vr_crypt(plaintext, bot.session_token_str)
    body = bot.token_prefix + struct.pack(">I", cmd) + enc
    _, resp = bot.send_http(body)
    status = resp[4] if len(resp) >= 5 else -1
    dec = vr_crypt(resp[9:], bot.session_token_str) if len(resp) > 9 else b""
    return status, dec


def pick_pp_override(pet_bytes: bytes) -> dict[int, int] | None:
    """Decrements 1 PP from an active skill with PP > 0."""
    d = to_dict(pet_bytes)
    best_sid = None
    best_pp = 0
    for _, sb in d.get(10, []):
        sd = to_dict(sb)
        sid = sd[1][0][1]
        pp = sd.get(3, [(0, 0)])[0][1]
        slot = sd.get(5, [(0, 0)])[0][1]
        if slot > 0 and pp > best_pp:
            best_pp = pp
            best_sid = sid
    if best_sid is not None and best_pp > 0:
        return {best_sid: best_pp - 1}
    return None


def extract_team_uids(fs: list[tuple[int, int, object]]) -> tuple[int, list[int]]:
    slot = 4
    uids = list(DEFAULT_TEAM_UIDS)
    for fn, wt, v in fs:
        if fn == 6 and wt == 2:
            d6 = to_dict(v)
            if 1 in d6:
                slot = d6[1][0][1]
            if 2 in d6:
                raw_str = d6[2][0][1].decode("utf-8", errors="ignore")
                parsed = [int(x) for x in raw_str.split(",") if x.strip().isdigit()]
                if parsed:
                    uids = parsed
            break
    return slot, uids


def extract_box_flags(fs: list[tuple[int, int, object]]) -> list[int]:
    return [int(v) for fn, wt, v in fs if fn == 4 and wt == 0]


def claim_unclaimed_chests(bot: GameSession, stage_idx: int, box_flags: list[int]) -> list[int]:
    """Claims all unlocked & unclaimed chests (1..stage_idx where f4[i] == 0) via Cmd 2504."""
    claimed: list[int] = []
    limit = min(stage_idx, 15)
    for idx in range(limit):
        is_claimed = box_flags[idx] if idx < len(box_flags) else 0
        if is_claimed != 0:
            continue
        box_id = idx + 1
        st, dec = send_vr_cmd(bot, CMD_VR_CLAIM_BOX, bytes([0x08, box_id]))
        if st == 0:
            claimed.append(box_id)
            print(f"[+] Chest #{box_id:02d} claimed (status=0, dec_len={len(dec)})", flush=True)
        else:
            print(f"[!] Chest #{box_id:02d} claim failed (status={st})", flush=True)
        time.sleep(0.25)
    if not claimed:
        print(f"[*] No unclaimed chests found for stages 1..{limit} (f4={box_flags[:limit]}).", flush=True)
    return claimed


def run_victory_road_clear(
    account: str = "tx263424183",
    password: str = "380746",
    server_id: int = 182,
    heartbeat_interval: float = 2.0,
    heartbeats: int = 3,
    claim_chests: bool = True,
    claim_only: bool = False,
) -> bool:
    gw_tok, ip, port = gateway_login(account, password, server_id)
    bot = GameSession(ip, port, gw_tok, server_id)
    bot.connect()
    bot.login()

    try:
        # 1. Query Victory Road (Cmd 2501, 08 00)
        st, cur_dec = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
        if st != 0 or not cur_dec:
            print(f"[!] Cmd 2501 failed: status={st}", flush=True)
            return False

        fs = parse_pb(cur_dec)
        stage_idx = next((v for k, _, v in fs if k == 1), 0)
        print(f"[1] Cmd 2501 status=0: current stage_idx={stage_idx}", flush=True)

        if claim_only:
            claim_unclaimed_chests(bot, stage_idx, extract_box_flags(fs))
            return True

        # 2. If all 15 stages are already defeated, send Reset (Cmd 2506, 08 00)
        if stage_idx >= 15:
            print("[*] All 15 stages already defeated -> sending Reset (Cmd 2506)...", flush=True)
            st_rst, dec_rst = send_vr_cmd(bot, CMD_VR_RESET, bytes.fromhex("0800"))
            print(f"[2] Cmd 2506 Reset status={st_rst}, dec_len={len(dec_rst)}", flush=True)
            if st_rst != 0:
                print("[!] Reset rejected (daily reset may already be used).", flush=True)
                if claim_chests:
                    claim_unclaimed_chests(bot, stage_idx, extract_box_flags(fs))
                return False
            if dec_rst:
                try:
                    fs = parse_pb(dec_rst)
                    cur_dec = dec_rst
                except Exception:
                    st, cur_dec = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
                    fs = parse_pb(cur_dec)
            else:
                st, cur_dec = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
                fs = parse_pb(cur_dec)
            stage_idx = next((v for k, _, v in fs if k == 1), 0)
            print(f"[+] Post-reset stage_idx={stage_idx}", flush=True)

        # 3. Dynamically clear all remaining stages one by one
        while True:
            fs = parse_pb(cur_dec)
            stage_idx = next((v for k, _, v in fs if k == 1), 0)
            if stage_idx >= 15:
                print("[+] All 15/15 Victory Road stages cleared!", flush=True)
                break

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
                print(f"[!] No enemy pets at stage_idx={stage_idx}; stopping.", flush=True)
                return False

            print(
                f"\n=== Stage {stage_idx + 1}/15 (idx={stage_idx}, opp={opp_info}, enemies={len(enemy_pets_raw)}) ===",
                flush=True,
            )

            # Enter battle (Cmd 2502)
            team_pairs = [(uid, to_dict(my_pets_by_uid[uid])[28][0][1]) for uid in team_uids]
            pb_2502 = [(1, 0, stage_idx)]
            for uid in team_uids:
                pb_2502.append((2, 0, uid))
            for uid, pwr in team_pairs:
                pb_2502.append((3, 2, encode_pb([(1, 0, uid), (2, 0, pwr)])))

            st2502, _ = send_vr_cmd(bot, CMD_VR_ENTER, encode_pb(pb_2502))
            if st2502 != 0:
                print(f"[!] Cmd 2502 failed at stage {stage_idx + 1}: status={st2502}", flush=True)
                return False

            # Heartbeats (Cmd 1000)
            for _ in range(heartbeats):
                time.sleep(heartbeat_interval)
                enc_hb = xor_crypt(PLAINTEXT_HEARTBEAT_1000, bot.session_token_str)
                bot.send_http(bot.token_prefix + struct.pack(">I", CMD_HEARTBEAT_BATTLE) + enc_hb)

            # Submit victory (Cmd 2503)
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
                print(f"[!] Cmd 2503 failed at stage {stage_idx + 1}: status={st2503}", flush=True)
                return False

            try:
                next_fs = parse_pb(dec2503)
                next_idx = next((v for k, _, v in next_fs if k == 1), stage_idx)
            except Exception as e:
                print(f"[!] parse_pb(dec2503) err ({e}); re-querying Cmd 2501...", flush=True)
                st_rq, dec_rq = send_vr_cmd(bot, CMD_VR_INFO, bytes.fromhex("0800"))
                if st_rq != 0:
                    return False
                dec2503 = dec_rq
                next_idx = next((v for k, _, v in parse_pb(dec2503) if k == 1), stage_idx)

            print(
                f"[+] Stage {stage_idx + 1}/15 cleared: status=0, pp_edit={pp_ov}, stage_idx {stage_idx} -> {next_idx}",
                flush=True,
            )
            if next_idx <= stage_idx:
                print(f"[!] Stage did not advance ({stage_idx} -> {next_idx}). Stopping.", flush=True)
                return False
            cur_dec = dec2503

        if claim_chests:
            final_fs = parse_pb(cur_dec)
            final_idx = next((v for k, _, v in final_fs if k == 1), 0)
            claim_unclaimed_chests(bot, final_idx, extract_box_flags(final_fs))

        return True
    finally:
        bot.close()


def main():
    parser = argparse.ArgumentParser(description="Victory Road Dynamic Clear & Auto-Claim (15 stages)")
    parser.add_argument("--account", "-a", default="tx263424183")
    parser.add_argument("--password", "-p", default="380746")
    parser.add_argument("--server-id", "-s", type=int, default=182)
    parser.add_argument("--heartbeat-interval", type=float, default=2.0)
    parser.add_argument("--heartbeats", type=int, default=3)
    parser.add_argument("--no-claim-chests", action="store_true", help="Skip auto-claiming chests after clearing")
    parser.add_argument("--claim-only", action="store_true", help="Only claim unclaimed chests for cleared stages")
    args = parser.parse_args()

    ok = run_victory_road_clear(
        account=args.account,
        password=args.password,
        server_id=args.server_id,
        heartbeat_interval=args.heartbeat_interval,
        heartbeats=args.heartbeats,
        claim_chests=not args.no_claim_chests,
        claim_only=args.claim_only,
    )
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
