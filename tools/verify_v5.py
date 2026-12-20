#!/usr/bin/env python3
"""Offline verification for the v5 capacity patch.

No firmware is required for the built-in self-test:

    python3 tools/verify_v5.py

Full verification against the stock EC (and optional BIOS image):

    python3 tools/verify_v5.py --stock STOCK.bin --ec OUT_V5.bin \
        --image OUT_IMAGE.bin
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecpatch import v4, v5  # noqa: E402
from ecpatch.sim8051 import run_target_routine  # noqa: E402

AGE_ADDRS = {0x0A51, 0x09C9, 0x09CA}


def ensure(cond: bool, message: str) -> None:
    if not cond:
        raise AssertionError(message)


def run_cave_with_ec13(design_mah: int) -> tuple[dict[int, int], int, int, int]:
    """Tiny interpreter for v5.CAPACITY_CAVE with a stubbed EC13 helper."""
    xram = {0x0312: (design_mah >> 8) & 0xFF, 0x0313: design_mah & 0xFF}
    regs = [0] * 8
    a = 0
    dptr = 0
    pc = v5.CAVE_CPU_ADDR
    end = pc + len(v5.CAPACITY_CAVE)
    stack: list[int] = []

    def at(addr: int) -> int:
        return v5.CAPACITY_CAVE[addr - v5.CAVE_CPU_ADDR]

    for _ in range(1000):
        if pc == 0xEC13:
            value = (xram.get(0x0340, 0) << 8) | xram.get(0x0341, 0)
            regs[7] = value // 100
            regs[6] = 0
            pc = stack.pop()
            continue
        ensure(v5.CAVE_CPU_ADDR <= pc < end, f"cave PC out of range: {pc:#x}")
        op = at(pc)
        pc += 1
        if op == 0x90:
            dptr = (at(pc) << 8) | at(pc + 1)
            pc += 2
        elif op == 0xE0:
            a = xram.get(dptr, 0)
        elif op == 0xF0:
            xram[dptr] = a
        elif op == 0xA3:
            dptr = (dptr + 1) & 0xFFFF
        elif op == 0xFF:
            regs[7] = a
        elif op == 0xEF:
            a = regs[7]
        elif op == 0xFE:
            regs[6] = a
        elif op == 0xEE:
            a = regs[6]
        elif op == 0xCF:
            a, regs[7] = regs[7], a
        elif op == 0x12:
            target = (at(pc) << 8) | at(pc + 1)
            pc += 2
            stack.append(pc)
            pc = target
        elif op == 0x22:
            if not stack:
                return xram, a, regs[7], dptr
            pc = stack.pop()
        else:
            raise AssertionError(f"unexpected cave opcode {op:#X} at {pc - 1:#x}")
    raise AssertionError("cave did not finish")


def verify_cave_self_test() -> None:
    for design_mah in (6400, 5000, 6300, 6450):
        xram, a, r7, dptr = run_cave_with_ec13(design_mah)
        quotient = design_mah // 100
        ensure((xram[0x0340] << 8 | xram[0x0341]) == design_mah,
               f"0x0340 not design for {design_mah}")
        ensure(xram[0x0342] == quotient and xram[0x03C0] == quotient,
               f"100mAh units wrong for {design_mah}")
        for low in (0x0402, 0x0404, 0x051C, 0x051E):
            value = xram[low] | (xram[low + 1] << 8)
            ensure(value == design_mah, f"LE mirror 0x{low:X} wrong for {design_mah}")
        ensure(a == quotient and r7 == quotient and dptr == 0x0342,
               f"cave return registers wrong for {design_mah}")


def synthetic_base() -> bytearray:
    base = bytearray([0xAA]) * v5.EC_SIZE
    base[v5.CAVE_FILE_OFF:v5.CAVE_FILE_OFF + v5.CAVE_MAX_LEN] = b"\xFF" * v5.CAVE_MAX_LEN
    for off, orig in (
        (v5.SYNC_FORCE_OFF, v5.SYNC_FORCE_ORIG),
        (v5.LEARN_WRITE_OFF, v5.LEARN_WRITE_ORIG),
        (v5.PARSER_342_OFF, v5.PARSER_342_ORIG),
        (v5.PARSER_XIF2_OFF, v5.PARSER_XIF2_ORIG),
        (v5.RESTORE_XIF2_OFF, v5.RESTORE_XIF2_ORIG),
        (v5.COPY_XIF2_SRC1_OFF, v5.COPY_XIF2_SRC1_ORIG),
        (v5.COPY_XIF2_SRC2_OFF, v5.COPY_XIF2_SRC2_ORIG),
    ):
        base[off:off + len(orig)] = orig
    return base


def verify_synthetic_patch() -> None:
    base = synthetic_base()
    patched = v5.apply_capacity_patch(bytes(base))
    ensure(bytes(patched[v5.CAVE_FILE_OFF:v5.CAVE_FILE_OFF + len(v5.CAPACITY_CAVE)]) == v5.CAPACITY_CAVE,
           "cave bytes not applied")
    ensure(patched[v5.SYNC_FORCE_OFF:v5.SYNC_FORCE_OFF + len(v5.SYNC_FORCE_ORIG)] == v5.SYNC_FORCE_PATCH,
           "sync force bytes not applied")
    ensure(patched[v5.LEARN_WRITE_OFF:v5.LEARN_WRITE_OFF + len(v5.LEARN_WRITE_ORIG)] == v5.LEARN_WRITE_PATCH,
           "learning write bytes not applied")
    ensure(patched[v5.COPY_XIF2_SRC1_OFF:v5.COPY_XIF2_SRC1_OFF + 3] == bytes.fromhex("900402"),
           "XIF2 copy source 1 not applied")
    ensure(patched[v5.COPY_XIF2_SRC2_OFF:v5.COPY_XIF2_SRC2_OFF + 3] == bytes.fromhex("900403"),
           "XIF2 copy source 2 not applied")
    allowed: set[int] = set()
    for start, end in v5.patch_regions():
        allowed.update(range(start, end))
    diff = [i for i, (x, y) in enumerate(zip(base, patched)) if x != y]
    ensure(diff and all(i in allowed for i in diff),
           "synthetic patch changed bytes outside expected regions")


def verify_full(stock_path: Path, ec_path: Path, image_path: Path | None,
                log) -> None:
    stock = stock_path.read_bytes()
    ensure(len(stock) == v5.EC_SIZE, f"stock EC size {len(stock)}")
    ensure(v5.sha256(stock) == v5.STOCK_SHA256,
           f"stock EC SHA-256 mismatch: {v5.sha256(stock)}")

    expected = v5.patch_stock_ec(stock)
    ec = ec_path.read_bytes()
    ensure(ec == expected, "supplied --ec does not match generated v5 EC")
    ensure(v5.sha256(ec) == v5.V5_EC_SHA256,
           f"v5 EC SHA-256 mismatch: {v5.sha256(ec)}")

    log("=== v5 capacity patch verification (full, with stock firmware) ===")
    log(f"stock EC size: {len(stock)}  SHA-256: {v5.sha256(stock)}")
    log(f"v5 EC size   : {len(ec)}  SHA-256: {v5.sha256(ec)}")
    stats = v5.diff_stats(stock, ec)
    log(f"stock-vs-v5 differing bytes: {stats['count']} "
        f"range 0x{stats['first']:05X}..0x{stats['last']:05X}")

    allowed: set[int] = set()
    for start, end in v5.patch_regions():
        allowed.update(range(start, end))
    unexpected = [i for i, (a, b) in enumerate(zip(stock, ec))
                  if a != b and i not in allowed]
    ensure(not unexpected, f"diffs outside allowed patch regions: {unexpected[:10]}")
    log("diff regions confined to v4 + v5 capacity sites: OK")

    ensure(ec[v4.SEL_START:v4.RET_OFF] == v4.build_region(),
           "v4 selector/tail region was modified")
    ensure(ec[v4.RET_OFF] == 0x22, "C824 RET was not preserved")
    log("v4 target region preserved and C824 RET intact: OK")

    for label, off, want in (
        ("sync-force patch", v5.SYNC_FORCE_OFF, v5.SYNC_FORCE_PATCH),
        ("learn-write patch", v5.LEARN_WRITE_OFF, v5.LEARN_WRITE_PATCH),
        ("parser 0x0342 write", v5.PARSER_342_OFF, v5.PARSER_342_PATCH),
        ("parser 0x0404 write", v5.PARSER_XIF2_OFF, v5.PARSER_XIF2_PATCH),
        ("restore 0x0404 write", v5.RESTORE_XIF2_OFF, v5.RESTORE_XIF2_PATCH),
        ("XIF2 copy source 1", v5.COPY_XIF2_SRC1_OFF, v5.COPY_XIF2_SRC1_PATCH),
        ("XIF2 copy source 2", v5.COPY_XIF2_SRC2_OFF, v5.COPY_XIF2_SRC2_PATCH),
    ):
        ensure(ec[off:off + len(want)] == want, f"{label} mismatch")
        log(f"{label}: OK")

    ensure(ec[v5.CAVE_FILE_OFF:v5.CAVE_FILE_OFF + len(v5.CAPACITY_CAVE)] == v5.CAPACITY_CAVE,
           "capacity cave mismatch")
    log(f"capacity cave at file 0x{v5.CAVE_FILE_OFF:05X} "
        f"(CPU 0x{v5.CAVE_CPU_ADDR:04X}, {len(v5.CAPACITY_CAVE)} bytes): OK")

    for mode, want in ((0x00, 17800), (0x10, 17000), (0x20, 16200), (0x30, 17800)):
        target, reads, _ = run_target_routine(ec, mode, cycles=3, start_pc=0xC6E1)
        ensure(target == want, f"target mode {mode:#x}: got {target}, expected {want}")
        ensure(not (reads & AGE_ADDRS), f"target mode {mode:#x} read age fields")
    log("v4 target routine preserved: 17800 / 17000 / 16200 mV, age fields unread: OK")

    if image_path is not None:
        image = image_path.read_bytes()
        ensure(len(image) == v5.STOCK_IMAGE_SIZE,
               f"BIOS image must be {v5.STOCK_IMAGE_SIZE} bytes")
        ensure(image[v5.EC_IMAGE_BASE:v5.EC_IMAGE_BASE + v5.EC_SIZE] == ec,
               "BIOS image EC slice does not match standalone v5 EC")
        image_sha = v5.sha256(image)
        if image_sha == v5.V5_IMAGE_SHA256:
            log(f"BIOS image EC slice OK; SHA-256: {image_sha} (matches expected)")
        else:
            log(f"BIOS image EC slice OK; SHA-256: {image_sha} "
                "(differs from reference; BIOS may differ outside EC slice)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline verification of the GM5IX0A EC-V14.6 v5 patch.",
    )
    parser.add_argument("--stock", type=Path, help="stock 262144-byte EC image")
    parser.add_argument("--ec", type=Path, help="patched v5 262144-byte EC image")
    parser.add_argument("--image", type=Path, help="optional patched v5 BIOS image")
    parser.add_argument("--log", type=Path, help="optional log path")
    args = parser.parse_args(argv)

    if bool(args.stock) != bool(args.ec):
        parser.error("--stock and --ec must be given together")
    if args.image and not args.stock:
        parser.error("--image requires --stock")

    lines: list[str] = []

    def log(text: str = "") -> None:
        print(text)
        lines.append(text)

    if args.stock and args.ec:
        verify_full(args.stock, args.ec, args.image, log)
        log("RESULT: ALL V5 OFFLINE CHECKS PASSED")
    else:
        log("=== v5 capacity patch self-test (no firmware) ===")
        verify_cave_self_test()
        log("cave logic (design capacity -> XIF1/XIF2/working fields): OK")
        verify_synthetic_patch()
        log("synthetic patch sites and diff confinement: OK")
        log("RESULT: ALL V5 SELF-TESTS PASSED")

    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        args.log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
