#!/usr/bin/env python3
"""Generate the v4-patched EC charge-target image from a user-supplied stock EC image.

This repository does not distribute stock or patched firmware. Obtain a
262144-byte EC-V14.6 image from your own backup/official package and pass it
with --stock. The input SHA-256 is checked before any output is written.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecpatch import v4  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Build the GM5IX0A / MRO13 EC-V14.6 v4 charge-target patch "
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
    patched = v4.patch_stock_ec(stock)
    region = v4.build_region()
    stats = v4.diff_stats(stock, patched)

    assert len(region) == v4.REWRITE_SIZE == 288
    assert stats["count"] == v4.EXPECTED_DIFF_BYTES == 282
    assert stats["first"] == v4.SEL_START
    assert stats["last"] == v4.RET_OFF - 1
    assert patched[v4.RET_OFF] == 0x22

    args.out_ec.parent.mkdir(parents=True, exist_ok=True)
    args.out_ec.write_bytes(patched)

    print(f"stock EC SHA-256   : {v4.sha256(stock)}")
    print(f"patched EC SHA-256 : {v4.sha256(patched)} (matches expected)")
    print(f"EC size            : {len(patched)} bytes")
    print(f"rewritten region   : 0x{v4.SEL_START:05X}..0x{v4.RET_OFF - 1:05X} "
          f"({v4.REWRITE_SIZE} bytes)")
    print("layout             : selector 131 B + pad 103 B + tail 43 B + pad 11 B")
    print(f"diff vs stock      : {stats['count']} bytes "
          f"(0x{stats['first']:05X}..0x{stats['last']:05X})")
    print("C824 RET           : preserved (0x22)")
    print(f"wrote EC           : {args.out_ec}")

    if args.stock_image:
        if args.out_image.resolve() == args.stock_image.resolve():
            build_parser().error("--out-image must not overwrite --stock-image")
        image = args.stock_image.read_bytes()
        if len(image) != v4.STOCK_IMAGE_SIZE:
            raise SystemExit(f"BIOS image must be {v4.STOCK_IMAGE_SIZE} bytes, got {len(image)}")
        if image[v4.EC_IMAGE_BASE:v4.EC_IMAGE_BASE + v4.EC_SIZE] != stock:
            raise SystemExit("EC slice in BIOS image does not match --stock")
        out_image = v4.patch_stock_image(image, stock)
        if v4.sha256(image) == v4.STOCK_IMAGE_SHA256:
            if v4.sha256(out_image) != v4.V4_IMAGE_SHA256:
                raise SystemExit("patched image hash does not match expected v4-patched image hash")
        args.out_image.parent.mkdir(parents=True, exist_ok=True)
        args.out_image.write_bytes(out_image)
        print(f"patched image    : {args.out_image}")
        print(f"image SHA-256    : {v4.sha256(out_image)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
