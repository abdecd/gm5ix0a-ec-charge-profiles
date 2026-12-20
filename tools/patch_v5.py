#!/usr/bin/env python3
"""Generate the v5-patched EC capacity image from a stock EC-V14.6 image.

v5 = v4 charge-target patch + fixed design-capacity fuel-gauge estimate
(raw_xif2 follows raw_xif1 and capacity learning is frozen).

The input SHA-256 is checked before any output is written.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecpatch import v4, v5  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Build the GM5IX0A / MRO13 EC-V14.6 v5 repeatable-capacity patch "
                    "from a stock EC-V14.6 image.",
    )
    p.add_argument("--stock", required=True, type=Path,
                   help="stock 262144-byte EC_V14.6 image")
    p.add_argument("--out-ec", required=True, type=Path,
                   help="output path for the patched 262144-byte EC image")
    p.add_argument("--stock-image", type=Path,
                   help="optional stock 24117248-byte BIOS image containing the same stock EC")
    p.add_argument("--out-image", type=Path,
                   help="output path for the patched BIOS image (requires --stock-image)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if bool(args.stock_image) != bool(args.out_image):
        build_parser().error("--stock-image and --out-image must be given together")
    if args.out_ec.resolve() == args.stock.resolve():
        build_parser().error("--out-ec must not overwrite --stock")

    stock = args.stock.read_bytes()
    v4_ec = v4.patch_stock_ec(stock)
    patched = v5.patch_stock_ec(stock)
    stats = v5.diff_stats(stock, patched)

    # v5 may differ from stock only inside the v4 region plus v5 capacity regions.
    regions = v5.patch_regions()
    allowed: set[int] = set()
    for start, end in regions:
        allowed.update(range(start, end))
    unexpected = [i for i, (a, b) in enumerate(zip(stock, patched))
                  if a != b and i not in allowed]
    if unexpected:
        raise SystemExit(f"unexpected v5 diffs outside patch regions: {unexpected[:8]}")

    # v4 region must be byte-identical to the standalone v4 output.
    if patched[v4.SEL_START:v4.RET_OFF] != v4.build_region():
        raise SystemExit("v4 target-selector region was not preserved")
    if patched[v4.RET_OFF] != 0x22:
        raise SystemExit("C824 RET was not preserved")
    if v5.sha256(patched) != v5.V5_EC_SHA256:
        raise SystemExit(f"unexpected v5 EC hash: {v5.sha256(patched)}")

    args.out_ec.parent.mkdir(parents=True, exist_ok=True)
    args.out_ec.write_bytes(patched)

    print(f"stock EC SHA-256   : {v4.sha256(stock)}")
    print(f"v4 EC SHA-256      : {v4.sha256(v4_ec)}")
    print(f"v5 EC SHA-256      : {v5.sha256(patched)} (matches expected)")
    print(f"EC size            : {len(patched)} bytes")
    print("artifact suffix    : reset_design "
          "(flashing v5 resets full capacity to the design value)")
    print(f"diff vs stock      : {stats['count']} bytes "
          f"(0x{stats['first']:05X}..0x{stats['last']:05X})")
    print(f"v4 region          : 0x{v4.SEL_START:05X}..0x{v4.RET_OFF - 1:05X} preserved")
    print("capacity patch sites:")
    for label, off, orig in (
        ("capacity sync force", v5.SYNC_FORCE_OFF, v5.SYNC_FORCE_ORIG),
        ("learning final write", v5.LEARN_WRITE_OFF, v5.LEARN_WRITE_ORIG),
        ("parser 0x0342 write", v5.PARSER_342_OFF, v5.PARSER_342_ORIG),
        ("parser 0x0404 write", v5.PARSER_XIF2_OFF, v5.PARSER_XIF2_ORIG),
        ("restore 0x0404 write", v5.RESTORE_XIF2_OFF, v5.RESTORE_XIF2_ORIG),
        ("copy source 0x051C", v5.COPY_XIF2_SRC1_OFF, v5.COPY_XIF2_SRC1_ORIG),
        ("copy source 0x051D", v5.COPY_XIF2_SRC2_OFF, v5.COPY_XIF2_SRC2_ORIG),
    ):
        print(f"  0x{off:05X}  {len(orig):2d} B  {label}")
    print(f"  0x{v5.CAVE_FILE_OFF:05X}  {len(v5.CAPACITY_CAVE):2d} B  "
          f"capacity cave (CPU 0x{v5.CAVE_CPU_ADDR:04X})")
    print(f"wrote EC           : {args.out_ec}")

    if args.stock_image:
        if args.out_image.resolve() == args.stock_image.resolve():
            build_parser().error("--out-image must not overwrite --stock-image")
        image = args.stock_image.read_bytes()
        if len(image) != v4.STOCK_IMAGE_SIZE:
            raise SystemExit(f"BIOS image must be {v4.STOCK_IMAGE_SIZE} bytes, got {len(image)}")
        if image[v4.EC_IMAGE_BASE:v4.EC_IMAGE_BASE + v4.EC_SIZE] != stock:
            raise SystemExit("EC slice in BIOS image does not match --stock")
        out_image = v5.patch_stock_image(image, stock)
        image_sha = v5.sha256(out_image)
        if v5.sha256(image) == v4.STOCK_IMAGE_SHA256 and image_sha != v5.V5_IMAGE_SHA256:
            raise SystemExit(f"unexpected v5 image hash: {image_sha}")
        args.out_image.parent.mkdir(parents=True, exist_ok=True)
        args.out_image.write_bytes(out_image)
        print(f"patched image      : {args.out_image}")
        print(f"image SHA-256      : {image_sha}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
