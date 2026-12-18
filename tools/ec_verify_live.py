#!/usr/bin/env python3
"""Live read-only verification of the v4 patch charging target voltages.

Tested on CachyOS with the TUXEDO Control Center DBus service (tccd) and
/dev/mem mapped at 0xfe410000. It switches the charging profile to each of the
three profiles, reads the EC mode/target registers, then always restores
high_capacity. It does not write EC firmware.

Run as root:
    sudo python3 tools/ec_verify_live.py --log ec-verify-live.txt
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_BASE = 0xFE410000
DEFAULT_DEVICE = "/dev/mem"
SVC = "com.tuxedocomputers.tccd"
PATH = "/com/tuxedocomputers/tccd"
IFACE = "com.tuxedocomputers.tccd"

EXPECT = {
    "high_capacity": (0x00, 17800),
    "balanced": (0x10, 17000),
    "stationary": (0x20, 16200),
}


def read_ec(device: str, base: int) -> dict[str, object]:
    fd = os.open(device, os.O_RDONLY)
    try:
        def rb(addr: int, size: int) -> bytes:
            return os.pread(fd, size, base + addr)

        base_mv = int.from_bytes(rb(0x030E, 2), "big")
        target_mv = int.from_bytes(rb(0x0522, 2), "little")
        mode = rb(0x07A6, 1)[0]
        cycles = int.from_bytes(rb(0x04A6, 2), "little")
        months_1 = rb(0x036C, 1)[0]
        months_2 = rb(0x039D, 1)[0]
        pow_src = rb(0x0490, 1)[0]
        status = rb(0x0497, 1)[0]
        return {
            "base_mv": base_mv,
            "target_mv": target_mv,
            "target_le_hex": rb(0x0522, 2).hex(" "),
            "mode_07a6": mode,
            "mode_bits": (mode >> 4) & 3,
            "cycles": cycles,
            "months_036c": months_1,
            "months_039d": months_2,
            "pow_source_0490": pow_src,
            "status_0497": status,
        }
    finally:
        os.close(fd)


def set_profile(profile: str) -> None:
    subprocess.run(
        ["busctl", "--system", "call", SVC, PATH, IFACE, "SetChargingProfile", "s", profile],
        check=True,
        stdout=subprocess.DEVNULL,
    )


def get_profile() -> str:
    out = subprocess.check_output(
        ["busctl", "--system", "call", SVC, PATH, IFACE, "GetCurrentChargingProfile"],
        text=True,
    )
    return out.strip().split('"')[1]


def remove_old_log(log_path: Path) -> None:
    try:
        log_path.unlink()
    except FileNotFoundError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify the three v4 patch charging target voltages on the live machine.",
    )
    parser.add_argument("--log", type=Path, default=Path("ec-verify-live.txt"),
                        help="log file to write (default: ./ec-verify-live.txt)")
    parser.add_argument("--device", default=DEFAULT_DEVICE,
                        help=f"memory device (default: {DEFAULT_DEVICE})")
    parser.add_argument("--base", type=lambda s: int(s, 0), default=DEFAULT_BASE,
                        help=f"EC memory window base (default: {DEFAULT_BASE:#x})")
    args = parser.parse_args(argv)

    log_path: Path = args.log
    if log_path.exists():
        remove_old_log(log_path)

    out: list[str] = []

    def log(text: str = "") -> None:
        print(text)
        out.append(text)

    all_ok = True
    snap: dict[str, object] | None = None
    restored_ok = False

    log("=== v4 patch live verification (EC-V14.6) ===")
    log("time: " + time.strftime("%Y-%m-%d %H:%M:%S"))
    log("initial profile: " + get_profile())
    log("initial EC: " + json.dumps(read_ec(args.device, args.base), ensure_ascii=False))

    try:
        for profile in ["high_capacity", "balanced", "stationary"]:
            want_mode, want_mv = EXPECT[profile]
            set_profile(profile)
            snap = None
            for _ in range(20):
                time.sleep(0.3)
                snap = read_ec(args.device, args.base)
                if snap["mode_bits"] == (want_mode >> 4) and snap["target_mv"] == want_mv:
                    break
            got_profile = get_profile()
            ok = (
                snap is not None
                and snap["mode_bits"] == (want_mode >> 4)
                and snap["target_mv"] == want_mv
                and got_profile == profile
            )
            all_ok = all_ok and ok
            log(
                f"[{profile}] tccd={got_profile} expected_mode=0x{want_mode:02X} "
                f"expected_target={want_mv}mV | "
                f"EC mode=0x{snap['mode_07a6']:02X} bits=0x{snap['mode_bits']:02X} "
                f"target={snap['target_mv']}mV (raw {snap['target_le_hex']}) "
                f"base={snap['base_mv']}mV -> " + ("OK" if ok else "MISMATCH")
            )
            log("    full: " + json.dumps(snap, ensure_ascii=False))
    finally:
        # Always restore high_capacity, even if a check above failed.
        try:
            set_profile("high_capacity")
            snap = None
            for _ in range(20):
                time.sleep(0.3)
                snap = read_ec(args.device, args.base)
                if snap["mode_bits"] == 0 and snap["target_mv"] == 17800:
                    break
            restored_ok = snap is not None and snap["mode_bits"] == 0 and snap["target_mv"] == 17800
            if snap is not None:
                log(
                    f"[restored high_capacity] tccd={get_profile()} "
                    f"EC mode=0x{snap['mode_07a6']:02X} target={snap['target_mv']}mV "
                    f"(raw {snap['target_le_hex']})"
                )
            else:
                log("[restore error] no EC snapshot after restoring high_capacity")
        except Exception as exc:  # noqa: BLE001 - keep restoring/logging best effort
            log("[restore error] " + repr(exc))
            restored_ok = False

        result_ok = all_ok and restored_ok
        log("RESULT: " + ("ALL OK" if result_ok else "CHECK FAILED"))
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text("\n".join(out) + "\n")

    return 0 if result_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
