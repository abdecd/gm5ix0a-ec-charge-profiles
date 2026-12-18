"""Guard tests and optional integration checks against user-supplied firmware."""
from __future__ import annotations

import os
import unittest
from pathlib import Path

from ecpatch import v4
from ecpatch.sim8051 import run_target_routine

STOCK_EC_ENV = "STOCK_EC"
STOCK_IMAGE_ENV = "STOCK_IMAGE"


class TestStockGuard(unittest.TestCase):
    def test_rejects_wrong_size(self) -> None:
        with self.assertRaises(ValueError):
            v4.verify_stock_bytes(b"\x00" * 10)

    def test_rejects_unknown_stock_image(self) -> None:
        with self.assertRaises(ValueError):
            v4.verify_stock_bytes(bytes(v4.EC_SIZE))

    @unittest.skipUnless(os.environ.get(STOCK_EC_ENV),
                         f"set {STOCK_EC_ENV}=path/to/stock.bin to run")
    def test_real_stock_ec_integration(self) -> None:
        stock = Path(os.environ[STOCK_EC_ENV]).read_bytes()
        self.assertEqual(v4.sha256(stock), v4.STOCK_SHA256)

        patched = v4.patch_stock_ec(stock)
        self.assertEqual(v4.sha256(patched), v4.V4_EC_SHA256)
        stats = v4.diff_stats(stock, patched)
        self.assertEqual(stats["count"], v4.EXPECTED_DIFF_BYTES)
        self.assertEqual(stats["first"], v4.SEL_START)
        self.assertEqual(stats["last"], v4.RET_OFF - 1)
        self.assertEqual(patched[v4.RET_OFF], 0x22)

        # Full routine including the preserved stock prefix and <500 mV guard.
        for mode, want in ((0x00, 17800), (0x10, 17000), (0x20, 16200)):
            target, reads, _ = run_target_routine(patched, mode, 3, start_pc=0xC6E1)
            self.assertEqual(target, want)
            self.assertFalse(reads & {0x0A51, 0x09C9, 0x09CA})

        target, _, _ = run_target_routine(
            patched, 0x20, 3, cells=4, base_mv=400, start_pc=0xC6E1,
        )
        self.assertEqual(target, 400)

    @unittest.skipUnless(os.environ.get(STOCK_IMAGE_ENV) and os.environ.get(STOCK_EC_ENV),
                         f"set {STOCK_EC_ENV} and {STOCK_IMAGE_ENV} to run")
    def test_real_image_integration(self) -> None:
        stock = Path(os.environ[STOCK_EC_ENV]).read_bytes()
        image = Path(os.environ[STOCK_IMAGE_ENV]).read_bytes()
        patched_image = v4.patch_stock_image(image, stock)
        self.assertEqual(v4.sha256(patched_image), v4.V4_IMAGE_SHA256)

    def test_patch_image_requires_matching_ec_slice(self) -> None:
        image = bytes(v4.STOCK_IMAGE_SIZE)
        with self.assertRaises(ValueError):
            v4.patch_stock_image(image, bytes([0x11]) * v4.EC_SIZE)


if __name__ == "__main__":
    unittest.main()
