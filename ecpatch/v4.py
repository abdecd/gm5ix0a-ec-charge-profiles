"""v4 charge-target profile patch for GM5IX0A / MRO13 EC-V14.6.

The selector and target-computation tail are replaced in the 8051 routine at
CPU addresses 0xC704..0xC823 (EC file offsets 0x1C704..0x1C823):

* battery-age derating (XRAM 0x0A51) is no longer read;
* accumulated-aging-counter derating (XRAM 0x09C9:0x09CA) is no longer read;
* cycle-count derating is kept (XRAM 0x0A4B:0x0A4C, big-endian);
* profile derating from XRAM 0x07A6 bits 5:4:
    high_capacity (0x00):   0 mV/cell
    balanced      (0x10): 200 mV/cell
    stationary    (0x20): 400 mV/cell
* profile and cycle derating combine as max(), not additive;
* 400 mV/cell cannot fit in the 8-bit step register, so the selector loads the
  0xFF sentinel and the tail maps that to a fixed 1,600 mV total (4S only);
* the preserved prefix copies base voltage XRAM 0x030E:0x030F to
  0x0A4F:0x0A50 and protects base voltages below 500 mV;
* the preserved RET at 0xC824 is required by early-exit LJMPs and is not touched.

Only this 288-byte region is rewritten; 282 bytes differ from the stock EC
because a few bytes happen to match the original image.
"""
from __future__ import annotations

import hashlib

from .asm8051 import Asm

# --- Stock firmware and layout constants -----------------------------------

EC_SIZE = 262144
STOCK_IMAGE_SIZE = 24117248
EC_IMAGE_BASE = 0x51CACC

SEL_START = 0x1C704       # CPU 0xC704
TAIL_START = 0x1C7EE      # CPU 0xC7EE
RET_OFF = 0x1C824         # CPU 0xC824, must remain 0x22 (RET)
REWRITE_SIZE = RET_OFF - SEL_START  # 288 bytes

STOCK_SHA256 = "cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2"
V4_EC_SHA256 = "3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e"
STOCK_IMAGE_SHA256 = "3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6"
V4_IMAGE_SHA256 = "6ea870c0b76820b8bd326cda5e7473f2b91cac5b252c0d8b3093bc97bb72ade3"

EXPECTED_DIFF_BYTES = 282


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- Patch assembly ---------------------------------------------------------

def assemble_selector() -> tuple[bytes, dict[str, int]]:
    """Build the new target selector at CPU 0xC704 (131 bytes)."""
    a = Asm(0xC704)

    # 1) Stationary mode -> 400 mV/cell sentinel (0xFF).
    a.imm16(0x90, 0x07A6); a.emit(0xE0); a.imm8(0x54, 0x30)
    a.rel3(0xB4, 0x20, "chk_cyc550")
    a.imm8(0x7B, 0xFF)
    a.abs16(0x02, "tail")

    # 2) cycles >= 550 -> 250 mV/cell.
    a.label("chk_cyc550")
    a.emit(0xC3); a.imm16(0x90, 0x0A4C); a.emit(0xE0); a.imm8(0x94, 0x26)
    a.imm16(0x90, 0x0A4B); a.emit(0xE0); a.imm8(0x94, 0x02)
    a.rel(0x50, "step250")

    # 3) Balanced mode -> 200 mV/cell (cycles >= 550 already won above).
    a.label("chk_balanced")
    a.imm16(0x90, 0x07A6); a.emit(0xE0); a.imm8(0x54, 0x30)
    a.rel3(0xB4, 0x10, "chk_cyc450")
    a.imm8(0x7B, 0xC8)
    a.abs16(0x02, "tail")

    # 4) cycles >= 450 -> 200 mV/cell.
    a.label("chk_cyc450")
    a.emit(0xC3); a.imm16(0x90, 0x0A4C); a.emit(0xE0); a.imm8(0x94, 0xC2)
    a.imm16(0x90, 0x0A4B); a.emit(0xE0); a.imm8(0x94, 0x01)
    a.rel(0x50, "step200")

    # 5) cycles >= 350 -> 150 mV/cell.
    a.label("chk_cyc350")
    a.emit(0xC3); a.imm16(0x90, 0x0A4C); a.emit(0xE0); a.imm8(0x94, 0x5E)
    a.imm16(0x90, 0x0A4B); a.emit(0xE0); a.imm8(0x94, 0x01)
    a.rel(0x50, "step150")

    # 6) cycles >= 250 -> 100 mV/cell.
    a.label("chk_cyc250")
    a.emit(0xC3); a.imm16(0x90, 0x0A4C); a.emit(0xE0); a.imm8(0x94, 0xFA)
    a.imm16(0x90, 0x0A4B); a.emit(0xE0); a.imm8(0x94, 0x00)
    a.rel(0x50, "step100")

    # 7) cycles >= 150 -> 50 mV/cell.
    a.label("chk_cyc150")
    a.emit(0xC3); a.imm16(0x90, 0x0A4C); a.emit(0xE0); a.imm8(0x94, 0x96)
    a.imm16(0x90, 0x0A4B); a.emit(0xE0); a.imm8(0x94, 0x00)
    a.rel(0x50, "step50")

    # No cycle derating -> step 0.
    a.abs16(0x02, "tail")

    # Step stubs.
    a.label("step250"); a.imm8(0x7B, 0xFA); a.abs16(0x02, "tail")
    a.label("step200"); a.imm8(0x7B, 0xC8); a.abs16(0x02, "tail")
    a.label("step150"); a.imm8(0x7B, 0x96); a.abs16(0x02, "tail")
    a.label("step100"); a.imm8(0x7B, 0x64); a.abs16(0x02, "tail")
    a.label("step50");  a.imm8(0x7B, 0x32); a.abs16(0x02, "tail")

    a.labels["tail"] = TAIL_START
    return a.finish(), a.labels


def assemble_tail() -> tuple[bytes, dict[str, int]]:
    """Build the target-computation tail at CPU 0xC7EE (43 bytes)."""
    b = Asm(0xC7EE)
    b.emit(0xEB)                            # MOV A,R3
    b.rel3(0xB4, 0xFF, "normal")            # CJNE A,#0xFF,normal
    b.imm8(0x7E, 0x06); b.imm8(0x7F, 0x40)  # R6:R7 = 0x0640 (1600 mV total, 4S)
    b.rel(0x80, "sub")
    b.label("normal")
    b.imm16(0x90, 0x0A46); b.emit(0xE0)     # A = cell count (4)
    b.imm8(0xF5, 0xF0)                      # MOV B,A
    b.emit(0xEB)                            # A = step
    b.emit(0xA4)                            # MUL AB -> B:A = step*cells
    b.imm8(0xAE, 0xF0)                      # MOV R6,B (high)
    b.emit(0xFF)                            # R7 = A (low)
    b.label("sub")
    b.emit(0xC3)                            # CLR C
    b.imm16(0x90, 0x0A50); b.emit(0xE0); b.emit(0x9F); b.emit(0xFD)  # base low - prod low -> R5
    b.imm16(0x90, 0x0A4F); b.emit(0xE0); b.emit(0x9E)                # base high - prod high - borrow
    b.imm16(0x90, 0x0523); b.emit(0xF0)     # target high
    b.imm16(0x90, 0x0522); b.emit(0xED); b.emit(0xF0)  # target low
    b.emit(0x22)                            # RET
    return b.finish(), b.labels


def build_region() -> bytes:
    """Return the 288-byte replacement region for EC offsets 0x1C704..0x1C823."""
    selector, _ = assemble_selector()
    tail, _ = assemble_tail()

    if len(selector) != 131:
        raise AssertionError(f"selector length changed: {len(selector)}")
    if len(tail) != 43 or tail[-1] != 0x22:
        raise AssertionError(f"tail length/end changed: {len(tail)}, {tail[-1]:#x}")

    pad1 = bytes(TAIL_START - (SEL_START + len(selector)))
    pad2 = bytes(RET_OFF - (TAIL_START + len(tail)))
    region = selector + pad1 + tail + pad2

    if len(region) != REWRITE_SIZE or len(pad1) != 103 or len(pad2) != 11:
        raise AssertionError("unexpected rewrite region layout")

    # 0xB5 is CJNE A,direct,rel; the patch uses 0xB4 (CJNE A,#imm,rel).
    if 0xB5 in region:
        raise AssertionError("0xB5 opcode must not appear in v4 patch code")

    return region


# --- Patch application and checks ------------------------------------------

def verify_stock_bytes(stock_bytes: bytes) -> None:
    """Reject anything that is not the exact supported stock EC-V14.6 image."""
    if len(stock_bytes) != EC_SIZE:
        raise ValueError(f"stock EC must be {EC_SIZE} bytes, got {len(stock_bytes)}")
    actual = sha256(stock_bytes)
    if actual != STOCK_SHA256:
        raise ValueError(
            "unsupported stock EC image: "
            f"sha256 {actual} != expected {STOCK_SHA256}"
        )
    if stock_bytes[RET_OFF] != 0x22:
        raise ValueError("stock EC sanity check failed: 0xC824 is not RET (0x22)")
    if stock_bytes[0x1C6E1] != 0xE4:
        raise ValueError("stock EC sanity check failed: 0xC6E1 is not CLR A (0xE4)")


def apply_patch(ec_bytes: bytes | bytearray) -> bytes:
    """Replace 0x1C704..0x1C823 in an EC image without checking its hash."""
    if len(ec_bytes) != EC_SIZE:
        raise ValueError(f"EC image must be {EC_SIZE} bytes, got {len(ec_bytes)}")
    out = bytearray(ec_bytes)
    out[SEL_START:RET_OFF] = build_region()
    return bytes(out)


def patch_stock_ec(stock_bytes: bytes) -> bytes:
    """Verify the supported stock EC, apply v4, and verify the output hash."""
    verify_stock_bytes(stock_bytes)
    out = apply_patch(stock_bytes)
    actual = sha256(out)
    if actual != V4_EC_SHA256:
        raise AssertionError(f"unexpected patched EC hash: {actual}")
    if out[RET_OFF] != 0x22:
        raise AssertionError("C824 RET was not preserved")
    return out


def patch_stock_image(image_bytes: bytes, stock_ec_bytes: bytes) -> bytes:
    """Patch the EC slice inside a full 24 MiB BIOS image."""
    if len(image_bytes) != STOCK_IMAGE_SIZE:
        raise ValueError(
            f"BIOS image must be {STOCK_IMAGE_SIZE} bytes, got {len(image_bytes)}"
        )
    if len(stock_ec_bytes) != EC_SIZE:
        raise ValueError("stock EC size mismatch")
    ec_slice = image_bytes[EC_IMAGE_BASE:EC_IMAGE_BASE + EC_SIZE]
    if ec_slice != stock_ec_bytes:
        raise ValueError("EC slice in BIOS image does not match the supplied stock EC")
    out = bytearray(image_bytes)
    out[EC_IMAGE_BASE + SEL_START:EC_IMAGE_BASE + RET_OFF] = build_region()
    return bytes(out)


def diff_stats(stock_bytes: bytes, patched_bytes: bytes) -> dict[str, int | None]:
    """Return count and first/last offset of differing bytes."""
    if len(stock_bytes) != len(patched_bytes):
        raise ValueError("size mismatch")
    offsets = [i for i, (a, b) in enumerate(zip(stock_bytes, patched_bytes)) if a != b]
    if not offsets:
        return {"count": 0, "first": None, "last": None}
    return {"count": len(offsets), "first": offsets[0], "last": offsets[-1]}
