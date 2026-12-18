"""Tests for ECFLASH image build helpers."""
from __future__ import annotations

import unittest

from tools.build_ecflash_img import PATCHED_NAME, STOCK_NAME, build_readme


class TestBuildReadme(unittest.TestCase):
    def test_readme_lists_current_and_rollback_commands(self) -> None:
        text = build_readme([
            "EC_ITE_EC-V14.6_ageunlock.bin",
            "EC_ITE_EC-V14.6_ageunlock_v2.bin",
        ])
        self.assertIn("GM5IX0A / MRO13", text)
        self.assertIn(f"IFUX64.efi {PATCHED_NAME} 0 1", text)
        self.assertIn(f"IFUX64.efi {STOCK_NAME} 0 1", text)
        self.assertIn("IFUX64.efi EC_ITE_EC-V14.6_ageunlock.bin 0 1", text)
        self.assertIn("IFUX64.efi EC_ITE_EC-V14.6_ageunlock_v2.bin 0 1", text)
        self.assertIn("17,800 mV", text)

    def test_readme_without_legacy_images(self) -> None:
        text = build_readme([])
        self.assertIn(f"IFUX64.efi {PATCHED_NAME} 0 1", text)
        self.assertNotIn("ageunlock_v2.bin", text)


if __name__ == "__main__":
    unittest.main()
