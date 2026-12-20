"""v5 capacity-estimate patch for GM5IX0A / MRO13 EC-V14.6.

v5 is v4 plus a minimal fix for the stale learned full-charge capacity after a
battery upgrade (e.g. 80 Wh -> 99.8 Wh):

* keep v4's charge-target selector unchanged;
* make the EC fuel gauge's full-capacity estimate follow the design-capacity
  field XRAM 0x0312;
* force the main capacity-sync path to copy design capacity into the working
  variables (0x0340/0x0342/0x03C0) and the OS-visible full-capacity fields
  (0x0402/0x0404 and mirrors 0x051C/0x051E);
* neutralize the slow ±300 mAh capacity-learning update and the stale serial
  restore paths that would otherwise write the old learned 5500 mAh back.

Only the capacity-estimate path is touched.  v4 target selection, cycle-count
derating, BMS protections and charge termination logic are unchanged.

This is an experimental patch.  The cave and patch sites were derived from the
stock EC-V14.6 image; live verification after flashing is still required.

Artifact naming: v5 carries the `_reset_design` suffix to make clear that
flashing this version resets the full-charge estimate to the design capacity
instead of preserving an old learned value.
"""
from __future__ import annotations

import hashlib

from . import v4
from .asm8051 import Asm

EC_SIZE = v4.EC_SIZE
EC_IMAGE_BASE = v4.EC_IMAGE_BASE
STOCK_IMAGE_SIZE = v4.STOCK_IMAGE_SIZE

# v5 naming: flashing this build resets XIF2 to the design capacity (0x0312).
ARTIFACT_SUFFIX = "reset_design"
EC_ARTIFACT_NAME = "EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin"
IMAGE_ARTIFACT_NAME = "image-ageunlock-v5_reset_design.bin"
ECFLASH_ARTIFACT_NAME = "ECFLASH_V5_reset_design.IMG"

STOCK_SHA256 = v4.STOCK_SHA256
STOCK_IMAGE_SHA256 = v4.STOCK_IMAGE_SHA256
V4_EC_SHA256 = v4.V4_EC_SHA256
V4_IMAGE_SHA256 = v4.V4_IMAGE_SHA256

# Bank-2 cave: last ~3 KiB of the 32 KiB bank is 0xFF padding in stock.
CAVE_FILE_OFF = 0x17372
CAVE_CPU_ADDR = 0xF372
CAVE_MAX_LEN = 0x18000 - CAVE_FILE_OFF

# --- Patch sites (EC file offsets) -----------------------------------------

# CPU 0xDDA0 (file 0x15DA0): capacity-sync decision.  Force the design-capacity
# copy block at CPU 0xDDAA instead of only copying when the learned values
# disagree.  Original 10 bytes:
#   MOV DPTR,#0342 / MOVX A,@DPTR / XRL A,R7 / JNZ ... / MOV A,R6 / JZ ...
SYNC_FORCE_OFF = 0x15DA0
SYNC_FORCE_ORIG = bytes.fromhex("900342e06f7001ee601b")
SYNC_FORCE_PATCH = bytes.fromhex("02ddaa00000000000000")  # LJMP 0xDDAA + NOPs

# CPU 0xCBF4 (file 0x14BF4): capacity-learning final write.  Original:
#   MOV DPTR,#0342 / MOV A,R7 / MOVX @DPTR,A
# Replace with LCALL to the design-capacity cave; continue at CPU 0xCBF9.
LEARN_WRITE_OFF = 0x14BF4
LEARN_WRITE_ORIG = bytes.fromhex("900342eff0")
LEARN_WRITE_PATCH = bytes.fromhex("12f3720000")

# CPU 0xC78C (file 0x1478C): serial-table parser write to 0x0342.
# Original: MOV DPTR,#0342 / MOVX @DPTR,A  -> skip.
PARSER_342_OFF = 0x1478C
PARSER_342_ORIG = bytes.fromhex("900342f0")
PARSER_342_PATCH = b"\x00" * 4

# CPU 0xC7F0 (file 0x147F0): serial-table parser writes 0x0404 from 0x00C0/C1.
# Length 13 bytes; skip the write so a stale serial full-capacity value cannot
# overwrite the design-derived value.  Execution resumes at CPU 0xC7FD.
PARSER_XIF2_OFF = 0x147F0
PARSER_XIF2_ORIG = bytes.fromhex("9000c0e0fea3e090040412ebf6")
PARSER_XIF2_PATCH = b"\x00" * len(PARSER_XIF2_ORIG)

# CPU 0xBE11 (file 0x13E11): temporary save/restore path writes 0x0404 from
# 0x0A59.  Skip just the 0x0404 write (8 bytes); later code reloads A/R7.
RESTORE_XIF2_OFF = 0x13E11
RESTORE_XIF2_ORIG = bytes.fromhex("900404cff0a3eff0")
RESTORE_XIF2_PATCH = b"\x00" * len(RESTORE_XIF2_ORIG)

# CPU 0xAC31/0xAC36 (file 0x12C31/0x12C36): copy source 0x051C/0x051D into
# 0x0404/0x0405.  Change the source to the design field 0x0402/0x0403.
COPY_XIF2_SRC1_OFF = 0x12C31
COPY_XIF2_SRC1_ORIG = bytes.fromhex("90051c")
COPY_XIF2_SRC1_PATCH = bytes.fromhex("900402")
COPY_XIF2_SRC2_OFF = 0x12C36
COPY_XIF2_SRC2_ORIG = bytes.fromhex("90051d")
COPY_XIF2_SRC2_PATCH = bytes.fromhex("900403")

# Expected hashes are filled in after generating the candidate image.
V5_EC_SHA256 = "96b9cbcf69023c1266f1bebda526a54452ff266f0e845d0e7a28b559ad1674e8"
V5_IMAGE_SHA256 = "78b046a2a79e0e5193079528ab819eb9b852af976d07cd8915d4af138a2c0f59"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def assemble_capacity_cave() -> bytes:
    """Build the design-capacity writer at bank-2 CPU address 0xF372.

    The routine copies the 16-bit big-endian design capacity at XRAM
    0x0312:0x0313 into the working fuel-gauge variables and the ACPI-visible
    little-endian fields:

      XRAM 0x0340:0x0341 <- design (big-endian)
      XRAM 0x0342        <- design / 100
      XRAM 0x03C0        <- design / 100
      XRAM 0x0402:0x0403 <- design (little-endian, XIF1)
      XRAM 0x0404:0x0405 <- design (little-endian, XIF2)
      XRAM 0x051C:0x051D <- design (little-endian)
      XRAM 0x051E:0x051F <- design (little-endian)

    On return DPTR=0x0342, A=R7=design/100.  The learning path resumption at
    CPU 0xCBF9 expects exactly that.
    """
    a = Asm(CAVE_CPU_ADDR)

    # Load design capacity (big-endian at 0x0312:0x0313) and write 0x0340:0341.
    a.imm16(0x90, 0x0312)   # MOV DPTR,#0312
    a.emit(0xE0, 0xFF)      # MOVX A,@DPTR ; MOV R7,A  (high byte)
    a.emit(0xA3, 0xE0)      # INC DPTR ; MOVX A,@DPTR  (low byte)
    a.imm16(0x90, 0x0340)   # MOV DPTR,#0340
    a.emit(0xCF, 0xF0)      # XCH A,R7 ; MOVX @DPTR,A  (high byte)
    a.emit(0xA3, 0xEF, 0xF0)  # INC DPTR ; MOV A,R7 ; MOVX @DPTR,A (low byte)

    # Divide 0x0340:0x0341 by 100 using the stock helper at CPU 0xEC13.
    a.emit(0x12, 0xEC, 0x13)  # LCALL 0xEC13 -> R7 = design/100
    a.imm16(0x90, 0x03C0)
    a.emit(0xEF, 0xF0)      # MOV A,R7 ; MOVX @DPTR,A
    a.imm16(0x90, 0x0342)
    a.emit(0xF0)            # MOVX @DPTR,A

    # Reload design bytes: R7=high, R6=low.
    a.imm16(0x90, 0x0312)
    a.emit(0xE0, 0xFF)      # MOVX A,@DPTR ; MOV R7,A (high)
    a.emit(0xA3, 0xE0, 0xFE)  # INC DPTR ; MOVX A,@DPTR ; MOV R6,A (low)

    # Write little-endian copies.  A holds low, R7 holds high.
    for addr in (0x0402, 0x0404, 0x051C, 0x051E):
        a.imm16(0x90, addr)
        a.emit(0xEE, 0xF0)      # MOV A,R6 ; MOVX @DPTR,A  (low)
        a.emit(0xA3, 0xEF, 0xF0)  # INC DPTR ; MOV A,R7 ; MOVX @DPTR,A (high)

    # Leave DPTR=0x0342 and A=R7=design/100 for the resumed learning path.
    a.imm16(0x90, 0x0342)
    a.emit(0xE0, 0xFF)      # MOVX A,@DPTR ; MOV R7,A
    a.emit(0x22)            # RET
    return a.finish()


CAPACITY_CAVE = assemble_capacity_cave()


def _replace(ec: bytearray, off: int, orig: bytes, new: bytes, label: str) -> None:
    if len(orig) != len(new):
        raise ValueError(f"{label}: patch length mismatch")
    got = bytes(ec[off:off + len(orig)])
    if got != orig:
        raise ValueError(
            f"{label}: unexpected bytes at 0x{off:X}: got {got.hex(' ')} expected {orig.hex(' ')}"
        )
    ec[off:off + len(orig)] = new


def apply_capacity_patch(v4_ec: bytes | bytearray) -> bytearray:
    """Apply the v5 capacity-estimate patch on top of a v4 EC image."""
    if len(v4_ec) != EC_SIZE:
        raise ValueError(f"EC image must be {EC_SIZE} bytes, got {len(v4_ec)}")
    ec = bytearray(v4_ec)

    if bytes(ec[CAVE_FILE_OFF:CAVE_FILE_OFF + len(CAPACITY_CAVE)]) != b"\xFF" * len(CAPACITY_CAVE):
        raise ValueError("capacity cave overlaps non-0xFF stock bytes")
    ec[CAVE_FILE_OFF:CAVE_FILE_OFF + len(CAPACITY_CAVE)] = CAPACITY_CAVE

    _replace(ec, SYNC_FORCE_OFF, SYNC_FORCE_ORIG, SYNC_FORCE_PATCH, "sync force")
    _replace(ec, LEARN_WRITE_OFF, LEARN_WRITE_ORIG, LEARN_WRITE_PATCH, "learning write")
    _replace(ec, PARSER_342_OFF, PARSER_342_ORIG, PARSER_342_PATCH, "parser 0x0342")
    _replace(ec, PARSER_XIF2_OFF, PARSER_XIF2_ORIG, PARSER_XIF2_PATCH, "parser 0x0404")
    _replace(ec, RESTORE_XIF2_OFF, RESTORE_XIF2_ORIG, RESTORE_XIF2_PATCH, "restore 0x0404")
    _replace(ec, COPY_XIF2_SRC1_OFF, COPY_XIF2_SRC1_ORIG, COPY_XIF2_SRC1_PATCH, "copy source 1")
    _replace(ec, COPY_XIF2_SRC2_OFF, COPY_XIF2_SRC2_ORIG, COPY_XIF2_SRC2_PATCH, "copy source 2")
    return ec


def patch_stock_ec(stock: bytes) -> bytes:
    """Generate the v5-patched EC image from the stock EC-V14.6 image."""
    v4_ec = v4.patch_stock_ec(stock)
    return bytes(apply_capacity_patch(v4_ec))


def patch_stock_image(image: bytes, stock: bytes) -> bytes:
    """Generate the full BIOS image with the v5 EC embedded in the EC slice."""
    if len(image) != STOCK_IMAGE_SIZE:
        raise ValueError(f"BIOS image must be {STOCK_IMAGE_SIZE} bytes, got {len(image)}")
    if image[EC_IMAGE_BASE:EC_IMAGE_BASE + EC_SIZE] != stock:
        raise ValueError("EC slice in BIOS image does not match stock EC")
    out = bytearray(image)
    out[EC_IMAGE_BASE:EC_IMAGE_BASE + EC_SIZE] = patch_stock_ec(stock)
    return bytes(out)


def diff_stats(a: bytes, b: bytes) -> dict[str, int]:
    if len(a) != len(b):
        raise ValueError("diff length mismatch")
    diffs = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if not diffs:
        return {"count": 0, "first": -1, "last": -1}
    return {"count": len(diffs), "first": diffs[0], "last": diffs[-1]}


def patch_regions() -> tuple[tuple[int, int], ...]:
    """Return all file-offset regions intentionally rewritten by v5."""
    regions = [
        (v4.SEL_START, v4.RET_OFF),
        (SYNC_FORCE_OFF, SYNC_FORCE_OFF + len(SYNC_FORCE_ORIG)),
        (LEARN_WRITE_OFF, LEARN_WRITE_OFF + len(LEARN_WRITE_ORIG)),
        (PARSER_342_OFF, PARSER_342_OFF + len(PARSER_342_ORIG)),
        (PARSER_XIF2_OFF, PARSER_XIF2_OFF + len(PARSER_XIF2_ORIG)),
        (RESTORE_XIF2_OFF, RESTORE_XIF2_OFF + len(RESTORE_XIF2_ORIG)),
        (COPY_XIF2_SRC1_OFF, COPY_XIF2_SRC1_OFF + len(COPY_XIF2_SRC1_ORIG)),
        (COPY_XIF2_SRC2_OFF, COPY_XIF2_SRC2_OFF + len(COPY_XIF2_SRC2_ORIG)),
        (CAVE_FILE_OFF, CAVE_FILE_OFF + len(CAPACITY_CAVE)),
    ]
    return tuple(regions)
