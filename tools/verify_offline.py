#!/usr/bin/env python3
"""Offline verification of the v4-patched EC-V14.6 using an accurate subset 8051 simulator.

No firmware needs to be supplied to run the code-region tests:

    python3 tools/verify_offline.py

To run full-prefix, stock diff, and optional BIOS image checks:

    python3 tools/verify_offline.py --stock STOCK.bin --ec OUT.bin
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecpatch import v4  # noqa: E402
from ecpatch.sim8051 import TARGET_HIGH, TARGET_LOW, run_target_routine  # noqa: E402

AGE_ADDRS = {0x0A51, 0x09C9, 0x09CA}


def ensure(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def make_synthetic_ec() -> bytes:
    ec = bytearray(v4.EC_SIZE)
    ec[v4.SEL_START:v4.RET_OFF] = v4.build_region()
    ec[v4.RET_OFF] = 0x22
    return bytes(ec)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline verification of the GM5IX0A EC-V14.6 v4 patch.",
    )
    parser.add_argument("--stock", type=Path, help="stock 262144-byte EC image")
    parser.add_argument("--ec", type=Path, help="patched 262144-byte EC image")
    parser.add_argument("--image", type=Path,
                        help="optional patched 24117248-byte BIOS image (requires --stock)")
    parser.add_argument("--log", type=Path, help="optional file to also write output to")
    args = parser.parse_args(argv)

    if args.image and not args.stock:
        parser.error("--image requires --stock")

    lines: list[str] = []

    def log(text: str = "") -> None:
        print(text)
        lines.append(text)

    full_prefix = False
    stock: bytes | None = None

    if args.stock:
        stock = args.stock.read_bytes()
        expected = v4.patch_stock_ec(stock)
        if args.ec:
            ec = args.ec.read_bytes()
            ensure(ec == expected,
                   "supplied --ec does not match the v4-patched EC generated from --stock")
            ensure(v4.sha256(ec) == v4.V4_EC_SHA256,
                   "supplied --ec does not have the expected v4-patched EC SHA-256")
        else:
            ec = expected

        stats = v4.diff_stats(stock, ec)
        ensure(stats["count"] == v4.EXPECTED_DIFF_BYTES,
               f"expected {v4.EXPECTED_DIFF_BYTES} differing bytes, got {stats['count']}")
        ensure(stats["first"] == v4.SEL_START and stats["last"] == v4.RET_OFF - 1,
               f"unexpected diff range: {stats}")
        ensure(ec[v4.RET_OFF] == 0x22, "C824 RET was not preserved")
        full_prefix = True

        log("=== v4 patch offline verification (full, with stock firmware) ===")
        log(f"patched EC size: {len(ec)} SHA-256: {v4.sha256(ec)}")
        log(f"stock EC SHA-256: {v4.sha256(stock)}")
        log(f"stock-vs-patched differing bytes: {stats['count']} "
            f"range: 0x{stats['first']:x} .. 0x{stats['last']:x}")
        log("rewrite region: 288 bytes (selector 131 + pad 103 + tail 43 + pad 11)")
        log("C824 early-exit RET preserved: OK")

        if args.image:
            image = args.image.read_bytes()
            ensure(len(image) == v4.STOCK_IMAGE_SIZE,
                   f"BIOS image must be {v4.STOCK_IMAGE_SIZE} bytes")
            ensure(image[v4.EC_IMAGE_BASE:v4.EC_IMAGE_BASE + v4.EC_SIZE] == ec,
                   "BIOS image EC slice does not match standalone EC")
            log("full image EC slice matches standalone EC: OK")
            image_sha = v4.sha256(image)
            if image_sha == v4.V4_IMAGE_SHA256:
                log(f"patched image SHA-256: {image_sha} (matches expected)")
            else:
                log(f"patched image SHA-256: {image_sha} "
                    "(reference hash differs; BIOS may differ outside the EC slice)")
    elif args.ec:
        ec = args.ec.read_bytes()
        ensure(len(ec) == v4.EC_SIZE, f"EC image must be {v4.EC_SIZE} bytes")
        ensure(ec[v4.SEL_START:v4.RET_OFF] == v4.build_region(),
               "rewritten region does not match the generated v4 region")
        ensure(ec[v4.RET_OFF] == 0x22, "C824 RET was not preserved")
        full_prefix = False
        log("=== v4 patch offline verification (code-region mode) ===")
        log(f"EC size: {len(ec)} SHA-256: {v4.sha256(ec)}")
        log("rewritten region matches generated v4 patch region: OK")
        log("stock firmware not supplied: stock diff and full-prefix checks skipped")
    else:
        ec = make_synthetic_ec()
        full_prefix = False
        log("=== v4 patch offline verification (synthetic code-region mode) ===")
        log("no stock/EC supplied: stock diff and full-prefix checks skipped")

    ensure(len(v4.build_region()) == 288, "region length mismatch")
    ensure(0xB5 not in v4.build_region(), "0xB5 (CJNE A,direct) unexpectedly present")
    log("new code avoids 0xB5 (CJNE A,direct,rel); B4 is CJNE A,#imm,rel: OK")

    start_pc = 0xC6E1 if full_prefix else 0xC704

    def check_case(mode: int, cycles: int, want: int, *,
                   cells: int = 4, base_mv: int = 17800) -> tuple[int, set[int]]:
        target, reads, xram = run_target_routine(
            ec, mode, cycles, cells=cells, base_mv=base_mv, start_pc=start_pc,
        )
        ensure(not (reads & AGE_ADDRS),
               f"age/aging register read detected: {sorted(hex(x) for x in reads & AGE_ADDRS)}")
        ensure(target == want,
               f"mode={mode:#x} cycles={cycles} -> {target} mV, expected {want} mV")
        ensure(xram[TARGET_LOW] == (want & 0xFF) and xram[TARGET_HIGH] == (want >> 8),
               "target register bytes do not match expected little-endian value")
        return target, reads

    log("\nCycle-count derating still active (max mode, base 17800, 4 cells):")
    cycle_table = [
        (0, 0), (149, 0), (150, 50), (249, 50), (250, 100), (349, 100),
        (350, 150), (449, 150), (450, 200), (549, 200), (550, 250),
        (600, 250), (65535, 250),
    ]
    for cycles, step in cycle_table:
        want = 17800 - 4 * step
        target, _ = check_case(0x00, cycles, want)
        log(f"  cycles={cycles:5d} -> step={step:3d} mV/cell, target={target} mV OK")

    log("\nSelf-test of mode targets at current low cycle count (cycles=3, base 17800, 4 cells):")
    mode_table = [
        (0x00, "max_capacity", 17800),
        (0x10, "balanced", 17000),
        (0x20, "stationary", 16200),
        (0x30, "invalid_mode_0x30", 17800),
    ]
    for mode, name, want in mode_table:
        target, _ = check_case(mode, 3, want)
        log(f"  mode=0x{mode:02X} ({name:<16}) -> {target} mV OK")

    log("\nMode/cycle interaction (max(cycle_step, mode_step), non-additive):")
    cycles_list = [0, 149, 150, 249, 250, 349, 350, 449, 450, 549, 550, 600]
    for mode, name, formula in [
        (0x00, "max_capacity", lambda c: 17800 - 4 * (
            0 if c < 150 else 50 if c < 250 else 100 if c < 350 else
            150 if c < 450 else 200 if c < 550 else 250)),
        (0x10, "balanced", lambda c: 16800 if c >= 550 else 17000),
        (0x20, "stationary", lambda c: 16200),
    ]:
        results = []
        for c in cycles_list:
            want = formula(c)
            check_case(mode, c, want)
            results.append(f"{c}:{want}")
        log(f"  {name:<12}: " + ", ".join(results))

    log("\nOther base voltages / cells sanity:")
    basics = [
        (17600, 4, 0x20, 16000),
        (17800, 4, 0x10, 17000),
        (17800, 3, 0x10, 17200),
    ]
    if full_prefix:
        basics.append((400, 4, 0x20, 400))  # preserved stock <500 mV guard
    for base, cells, mode, want in basics:
        target, _ = check_case(mode, 3, want, cells=cells, base_mv=base)
        log(f"  base={base} cells={cells} mode=0x{mode:02X} -> {target} mV "
            f"(expected {want})")

    if full_prefix:
        log("\nALL V4 CHECKS PASSED")
    else:
        log("\nCODE-REGION V4 CHECKS PASSED (stock-only checks skipped)")

    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        args.log.write_text("\n".join(lines) + "\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
