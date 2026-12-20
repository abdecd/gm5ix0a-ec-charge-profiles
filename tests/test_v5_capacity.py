"""Offline tests for the v5 capacity-estimate patch."""
from __future__ import annotations

import os
import unittest
from pathlib import Path

from ecpatch import v4, v5
from ecpatch.asm8051 import Asm


def run_cave_with_ec13(design_mah: int) -> tuple[dict[int, int], int, int, int]:
    """Execute v5.CAPACITY_CAVE with a stubbed stock EC13 divide helper.

    EC13 (CPU 0xEC13) reads the big-endian 16-bit value at XRAM
    0x0340:0x0341, divides it by 100, and returns the quotient in R7.  The
    stub reproduces that contract so the cave's own byte order and writes are
    tested independently of stock firmware.
    """
    xram: dict[int, int] = {
        0x0312: (design_mah >> 8) & 0xFF,
        0x0313: design_mah & 0xFF,
    }
    regs = [0] * 8
    a = 0
    dptr = 0
    pc = v5.CAVE_CPU_ADDR
    code = v5.CAPACITY_CAVE
    end = v5.CAVE_CPU_ADDR + len(code)
    stack: list[int] = []

    def at(addr: int) -> int:
        return code[addr - v5.CAVE_CPU_ADDR]

    steps = 0
    while True:
        steps += 1
        if steps > 1000:
            raise AssertionError("cave did not return")
        if pc == 0xEC13:
            value = (xram.get(0x0340, 0) << 8) | xram.get(0x0341, 0)
            regs[7] = value // 100
            regs[6] = 0
            pc = stack.pop()
            continue
        if not (v5.CAVE_CPU_ADDR <= pc < end):
            raise AssertionError(f"unexpected PC: {pc:#x}")
        op = at(pc)
        pc += 1
        if op == 0x90:  # MOV DPTR,#imm16
            dptr = (at(pc) << 8) | at(pc + 1)
            pc += 2
        elif op == 0xE0:  # MOVX A,@DPTR
            a = xram.get(dptr, 0)
        elif op == 0xF0:  # MOVX @DPTR,A
            xram[dptr] = a
        elif op == 0xA3:  # INC DPTR
            dptr = (dptr + 1) & 0xFFFF
        elif op == 0xFF:  # MOV R7,A
            regs[7] = a
        elif op == 0xEF:  # MOV A,R7
            a = regs[7]
        elif op == 0xFE:  # MOV R6,A
            regs[6] = a
        elif op == 0xEE:  # MOV A,R6
            a = regs[6]
        elif op == 0xCF:  # XCH A,R7
            a, regs[7] = regs[7], a
        elif op == 0x12:  # LCALL addr16
            target = (at(pc) << 8) | at(pc + 1)
            pc += 2
            stack.append(pc)
            pc = target
        elif op == 0x22:  # RET
            if not stack:
                return xram, a, regs[7], dptr
            pc = stack.pop()
        else:
            raise AssertionError(f"unexpected opcode {op:#x} at {pc - 1:#x}")


class TestV5CapacityCave(unittest.TestCase):
    def test_cave_layout(self) -> None:
        self.assertEqual(v5.CAVE_CPU_ADDR, v5.CAVE_FILE_OFF - 0x8000)
        self.assertLessEqual(len(v5.CAPACITY_CAVE), v5.CAVE_MAX_LEN)
        self.assertEqual(v5.CAPACITY_CAVE[0], 0x90)
        self.assertEqual(v5.CAPACITY_CAVE[-1], 0x22)
        # The cave must not contain another RET before the final one.
        self.assertNotIn(0x22, v5.CAPACITY_CAVE[:-1])

    def test_design_capacity_6400(self) -> None:
        xram, a, r7, dptr = run_cave_with_ec13(6400)
        self.assertEqual((xram[0x0312], xram[0x0313]), (0x19, 0x00))
        self.assertEqual((xram[0x0340], xram[0x0341]), (0x19, 0x00))
        self.assertEqual(xram[0x0342], 64)
        self.assertEqual(xram[0x03C0], 64)
        for low, high in ((0x0402, 0x0403), (0x0404, 0x0405),
                          (0x051C, 0x051D), (0x051E, 0x051F)):
            self.assertEqual((xram[low], xram[high]), (0x00, 0x19))
        self.assertEqual(a, 64)
        self.assertEqual(r7, 64)
        self.assertEqual(dptr, 0x0342)

    def test_design_capacity_other_values(self) -> None:
        for design_mah in (5000, 6300, 6450):
            with self.subTest(design_mah=design_mah):
                xram, a, r7, dptr = run_cave_with_ec13(design_mah)
                be = design_mah // 100
                self.assertEqual((xram[0x0340], xram[0x0341]),
                                 ((design_mah >> 8) & 0xFF, design_mah & 0xFF))
                self.assertEqual(xram[0x0342], be)
                self.assertEqual(xram[0x03C0], be)
                self.assertEqual(xram[0x0404] | (xram[0x0405] << 8), design_mah)
                self.assertEqual(xram[0x051C] | (xram[0x051D] << 8), design_mah)
                self.assertEqual(a, be)
                self.assertEqual(r7, be)
                self.assertEqual(dptr, 0x0342)


class TestV5PatchApplication(unittest.TestCase):
    def _synthetic_base(self) -> bytearray:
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

    def test_apply_touches_only_expected_regions(self) -> None:
        base = self._synthetic_base()
        patched = v5.apply_capacity_patch(bytes(base))

        allowed = set()
        for start, end in v5.patch_regions():
            if start == v5.v4.SEL_START:
                continue
            allowed.update(range(start, end))
        diff = {i for i, (a, b) in enumerate(zip(base, patched)) if a != b}
        self.assertTrue(diff)
        self.assertTrue(diff <= allowed)
        self.assertEqual(bytes(patched[v5.CAVE_FILE_OFF:v5.CAVE_FILE_OFF + len(v5.CAPACITY_CAVE)]),
                         v5.CAPACITY_CAVE)
        self.assertEqual(patched[v5.SYNC_FORCE_OFF:v5.SYNC_FORCE_OFF + len(v5.SYNC_FORCE_ORIG)],
                         v5.SYNC_FORCE_PATCH)
        self.assertEqual(patched[v5.LEARN_WRITE_OFF:v5.LEARN_WRITE_OFF + len(v5.LEARN_WRITE_ORIG)],
                         v5.LEARN_WRITE_PATCH)
        self.assertEqual(patched[v5.COPY_XIF2_SRC1_OFF:v5.COPY_XIF2_SRC1_OFF + 3], b"\x90\x04\x02")
        self.assertEqual(patched[v5.COPY_XIF2_SRC2_OFF:v5.COPY_XIF2_SRC2_OFF + 3], b"\x90\x04\x03")

    def test_rejects_unexpected_original_bytes(self) -> None:
        base = self._synthetic_base()
        base[v5.SYNC_FORCE_OFF] ^= 0xFF
        with self.assertRaises(ValueError):
            v5.apply_capacity_patch(bytes(base))

    def test_regions_are_disjoint_and_in_bounds(self) -> None:
        regions = sorted(v5.patch_regions())
        self.assertTrue(regions)
        for start, end in regions:
            self.assertLessEqual(0, start)
            self.assertLess(start, end)
            self.assertLessEqual(end, v5.EC_SIZE)
        for (_, end), (next_start, _) in zip(regions, regions[1:]):
            self.assertLessEqual(end, next_start)


if __name__ == "__main__":
    unittest.main()


STOCK_EC_ENV = "STOCK_EC"
STOCK_IMAGE_ENV = "STOCK_IMAGE"


@unittest.skipUnless(os.environ.get(STOCK_EC_ENV),
                     f"set {STOCK_EC_ENV}=path/to/stock.bin to run")
class TestV5StockIntegration(unittest.TestCase):
    def test_real_stock_ec_integration(self) -> None:
        stock = Path(os.environ[STOCK_EC_ENV]).read_bytes()
        self.assertEqual(v5.sha256(stock), v5.STOCK_SHA256)
        patched = v5.patch_stock_ec(stock)
        self.assertEqual(v5.sha256(patched), v5.V5_EC_SHA256)

        allowed: set[int] = set()
        for start, end in v5.patch_regions():
            allowed.update(range(start, end))
        diff = [i for i, (a, b) in enumerate(zip(stock, patched)) if a != b]
        self.assertTrue(diff)
        self.assertTrue(set(diff) <= allowed)
        self.assertEqual(patched[v4.SEL_START:v4.RET_OFF], v4.build_region())
        self.assertEqual(patched[v4.RET_OFF], 0x22)

    @unittest.skipUnless(os.environ.get(STOCK_IMAGE_ENV) and os.environ.get(STOCK_EC_ENV),
                         f"set {STOCK_EC_ENV} and {STOCK_IMAGE_ENV} to run")
    def test_real_image_integration(self) -> None:
        stock = Path(os.environ[STOCK_EC_ENV]).read_bytes()
        image = Path(os.environ[STOCK_IMAGE_ENV]).read_bytes()
        patched = v5.patch_stock_image(image, stock)
        self.assertEqual(v5.sha256(patched), v5.V5_IMAGE_SHA256)
        self.assertEqual(patched[v5.EC_IMAGE_BASE:v5.EC_IMAGE_BASE + v5.EC_SIZE],
                         v5.patch_stock_ec(stock))


if __name__ == "__main__":
    unittest.main()
