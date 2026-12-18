"""Tests for the v4 patch assembler and disassembler."""
from __future__ import annotations

import unittest

from ecpatch import v4
from tools.disasm8051 import disassemble


class TestV4Assembler(unittest.TestCase):
    def test_region_layout(self) -> None:
        region = v4.build_region()
        selector, _ = v4.assemble_selector()
        tail, _ = v4.assemble_tail()

        self.assertEqual(len(selector), 131)
        self.assertEqual(len(tail), 43)
        self.assertEqual(len(region), 288)
        self.assertEqual(tail[-1], 0x22)  # RET
        self.assertNotIn(0xB5, region)     # CJNE A,direct,rel is not used
        self.assertEqual(region[131:131 + 103], bytes(103))  # padding
        self.assertEqual(region[-11:], bytes(11))            # trailing padding

    def test_cjne_immediate_opcodes(self) -> None:
        region = v4.build_region()

        def at(offset: int, size: int) -> bytes:
            start = offset - v4.SEL_START
            return region[start:start + size]

        self.assertEqual(at(0x1C70A, 3), bytes([0xB4, 0x20, 0x05]))
        self.assertEqual(at(0x1C727, 3), bytes([0xB4, 0x10, 0x05]))
        self.assertEqual(at(0x1C7EF, 3), bytes([0xB4, 0xFF, 0x06]))
        self.assertEqual(at(0x1C7EE, 1), bytes([0xEB]))  # MOV A,R3
        self.assertEqual(at(0x1C818, 1), bytes([0x22]))  # RET

    def test_disassembler_branch_targets(self) -> None:
        ec = bytearray(v4.EC_SIZE)
        ec[v4.SEL_START:v4.RET_OFF] = v4.build_region()
        ec[v4.RET_OFF] = 0x22
        lines = disassemble(ec, 0xC704, 0xC824)
        text = "\n".join(lines)

        self.assertIn("CJNE A,#20,C712", text)
        self.assertIn("CJNE A,#10,C72F", text)
        self.assertIn("CJNE A,#FF,C7F8", text)
        self.assertTrue(any(line.startswith("C704") and "MOV DPTR,#07A6" in line for line in lines))
        self.assertTrue(any(line.startswith("C818") and "RET" in line for line in lines))
        self.assertTrue(any(line.startswith("C7F6") and "SJMP C803" in line for line in lines))

    def test_apply_patch_only_touches_rewrite_region(self) -> None:
        baseline = bytearray([0xAA]) * v4.EC_SIZE
        baseline[v4.RET_OFF] = 0x22
        baseline = bytes(baseline)
        patched = v4.apply_patch(baseline)

        self.assertEqual(patched[:v4.SEL_START], baseline[:v4.SEL_START])
        self.assertEqual(patched[v4.SEL_START:v4.RET_OFF], v4.build_region())
        self.assertEqual(patched[v4.RET_OFF:], baseline[v4.RET_OFF:])
        self.assertEqual(patched[v4.RET_OFF], 0x22)

    def test_apply_patch_rejects_wrong_size(self) -> None:
        with self.assertRaises(ValueError):
            v4.apply_patch(b"\x00" * 16)


if __name__ == "__main__":
    unittest.main()
