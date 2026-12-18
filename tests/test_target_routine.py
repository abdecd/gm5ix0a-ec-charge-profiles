"""Tests for the v4 patch target-voltage algorithm using the subset 8051 simulator."""
from __future__ import annotations

import unittest

from ecpatch import v4
from ecpatch.sim8051 import TARGET_HIGH, TARGET_LOW, run_target_routine

AGE_ADDRS = {0x0A51, 0x09C9, 0x09CA}


def make_synthetic_ec() -> bytes:
    ec = bytearray(v4.EC_SIZE)
    ec[v4.SEL_START:v4.RET_OFF] = v4.build_region()
    ec[v4.RET_OFF] = 0x22
    return bytes(ec)


def cycle_step(cycles: int) -> int:
    if cycles < 150:
        return 0
    if cycles < 250:
        return 50
    if cycles < 350:
        return 100
    if cycles < 450:
        return 150
    if cycles < 550:
        return 200
    return 250


class TestTargetRoutine(unittest.TestCase):
    def setUp(self) -> None:
        self.ec = make_synthetic_ec()

    def run_case(self, mode: int, cycles: int, *, cells: int = 4,
                 base_mv: int = 17800) -> tuple[int, set[int], dict[int, int]]:
        target, reads, xram = run_target_routine(
            self.ec, mode, cycles, cells=cells, base_mv=base_mv, start_pc=0xC704,
        )
        self.assertFalse(reads & AGE_ADDRS,
                         f"age/aging register read: {sorted(hex(x) for x in reads & AGE_ADDRS)}")
        self.assertEqual(xram[TARGET_LOW], target & 0xFF)
        self.assertEqual(xram[TARGET_HIGH], (target >> 8) & 0xFF)
        return target, reads, xram

    def test_cycle_count_derating_table(self) -> None:
        cases = [
            (0, 0), (149, 0), (150, 50), (249, 50), (250, 100), (349, 100),
            (350, 150), (449, 150), (450, 200), (549, 200), (550, 250),
            (600, 250), (65535, 250),
        ]
        for cycles, step in cases:
            with self.subTest(cycles=cycles):
                target, _, _ = self.run_case(0x00, cycles)
                self.assertEqual(target, 17800 - 4 * step)
                self.assertEqual(step, cycle_step(cycles))

    def test_mode_targets_at_low_cycle_count(self) -> None:
        expected = {
            0x00: 17800,
            0x10: 17000,
            0x20: 16200,
            0x30: 17800,  # invalid bits fall through like max_capacity
        }
        for mode, want in expected.items():
            with self.subTest(mode=mode):
                target, reads, _ = self.run_case(mode, 3)
                self.assertEqual(target, want)
                self.assertIn(0x07A6, reads)
                self.assertNotIn(0x0A51, reads)

    def test_mode_cycle_interaction_is_max_not_additive(self) -> None:
        cycles_list = [0, 149, 150, 249, 250, 349, 350, 449, 450, 549, 550, 600]
        for cycles in cycles_list:
            with self.subTest(cycles=cycles):
                max_target, _, _ = self.run_case(0x00, cycles)
                self.assertEqual(max_target, 17800 - 4 * cycle_step(cycles))

                balanced_target, _, _ = self.run_case(0x10, cycles)
                self.assertEqual(balanced_target, 16800 if cycles >= 550 else 17000)

                stationary_target, _, _ = self.run_case(0x20, cycles)
                self.assertEqual(stationary_target, 16200)

    def test_sentinel_maps_to_fixed_1600mv(self) -> None:
        # 0xFF sentinel is designed for 4S: it always subtracts 1600 mV.
        self.assertEqual(self.run_case(0x20, 3, base_mv=17600)[0], 16000)
        self.assertEqual(self.run_case(0x20, 600, base_mv=17800)[0], 16200)
        self.assertEqual(self.run_case(0x20, 3, cells=3, base_mv=17800)[0], 16200)

    def test_normal_modes_scale_with_cell_count(self) -> None:
        self.assertEqual(self.run_case(0x10, 3, cells=3, base_mv=17800)[0], 17200)
        self.assertEqual(self.run_case(0x00, 150, cells=3, base_mv=17800)[0], 17650)
        self.assertEqual(self.run_case(0x00, 550, cells=3, base_mv=17800)[0], 17050)

    def test_stationary_mode_does_not_read_cells_or_cycle_counter(self) -> None:
        _, reads, _ = self.run_case(0x20, 3)
        self.assertEqual(reads, {0x07A6, 0x0A4F, 0x0A50})

    def test_selector_reads_expected_registers(self) -> None:
        _, reads, _ = self.run_case(0x00, 3)
        self.assertTrue({0x07A6, 0x0A46, 0x0A4B, 0x0A4C, 0x0A4F, 0x0A50} <= reads)


if __name__ == "__main__":
    unittest.main()
