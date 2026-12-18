"""Accurate subset 8051 simulator for the GM5IX0A EC target-voltage routine.

Code mapping on this EC:
  0x0000-0x7FFF -> EC file 0x00000-0x07FFF (fixed lower 32 KiB)
  0x8000-0xFFFF -> EC file 0x18000-0x1FFFF (banked window)
"""
from __future__ import annotations

TARGET_HIGH = 0x0523
TARGET_LOW = 0x0522
BASE_COPY_HIGH = 0x0A4F
BASE_COPY_LOW = 0x0A50


def code_byte(ec: bytes | bytearray, addr: int) -> int:
    if 0x8000 <= addr <= 0xFFFF:
        return ec[0x18000 + (addr - 0x8000)]
    if 0x0000 <= addr <= 0x7FFF:
        return ec[addr]
    raise ValueError(f"code address out of range: {addr:#x}")


def run_target_routine(
    ec: bytes | bytearray,
    mode: int,
    cycles: int,
    cells: int = 4,
    base_mv: int = 17800,
    start_pc: int = 0xC6E1,
    max_steps: int = 5000,
) -> tuple[int, set[int], dict[int, int]]:
    """Run the target-voltage routine and return (target_mv, xram_reads, xram).

    start_pc=0xC6E1 runs the full stock prefix + patched selector/tail.
    start_pc=0xC704 runs only the rewritten selector/tail (base copy preloaded).
    """
    for name, value, limit in (
        ("mode", mode, 0xFF),
        ("cycles", cycles, 0xFFFF),
        ("cells", cells, 0xFF),
        ("base_mv", base_mv, 0xFFFF),
    ):
        if not 0 <= value <= limit:
            raise ValueError(f"{name} out of range: {value}")

    xram = {
        0x030E: (base_mv >> 8) & 0xFF,
        0x030F: base_mv & 0xFF,
        BASE_COPY_HIGH: (base_mv >> 8) & 0xFF,
        BASE_COPY_LOW: base_mv & 0xFF,
        0x07A6: mode,
        0x0A46: cells,
        0x0A4B: (cycles >> 8) & 0xFF,
        0x0A4C: cycles & 0xFF,
    }
    r = [0] * 8
    a = 0
    b = 0
    c = 0
    dptr = 0
    pc = start_pc
    reads: set[int] = set()
    returned = False

    def fetch() -> int:
        nonlocal pc
        value = code_byte(ec, pc)
        pc = (pc + 1) & 0xFFFF
        return value

    def fetch16() -> int:
        hi = fetch()
        lo = fetch()
        return (hi << 8) | lo

    def direct_read(addr: int) -> int:
        if addr == 0xF0:
            return b
        return xram.get(addr, 0)

    def direct_write(addr: int, value: int) -> None:
        nonlocal b
        if addr == 0xF0:
            b = value
        else:
            xram[addr] = value

    for _ in range(max_steps):
        op = fetch()
        if op == 0x00:                          # NOP
            pass
        elif op == 0xE4:                        # CLR A
            a = 0
        elif op == 0xFB:                        # MOV R3,A
            r[3] = a
        elif op == 0x90:                        # MOV DPTR,#imm16
            dptr = fetch16()
        elif op == 0xE0:                        # MOVX A,@DPTR
            reads.add(dptr)
            a = xram.get(dptr, 0)
        elif op == 0xF0:                        # MOVX @DPTR,A
            xram[dptr] = a
        elif op == 0xA3:                        # INC DPTR
            dptr = (dptr + 1) & 0xFFFF
        elif op == 0xCF:                        # XCH A,R7
            a, r[7] = r[7], a
        elif op == 0xFF:                        # MOV R7,A
            r[7] = a
        elif op == 0xEF:                        # MOV A,R7
            a = r[7]
        elif op == 0xEB:                        # MOV A,R3
            a = r[3]
        elif op == 0xED:                        # MOV A,R5
            a = r[5]
        elif op == 0xFD:                        # MOV R5,A
            r[5] = a
        elif op == 0x7B:                        # MOV R3,#imm8
            r[3] = fetch()
        elif op == 0x7E:                        # MOV R6,#imm8
            r[6] = fetch()
        elif op == 0x7F:                        # MOV R7,#imm8
            r[7] = fetch()
        elif op == 0xF5:                        # MOV direct,A
            direct_write(fetch(), a)
        elif op == 0xAE:                        # MOV R6,direct
            r[6] = direct_read(fetch())
        elif op == 0xA4:                        # MUL AB
            prod = a * b
            a = prod & 0xFF
            b = (prod >> 8) & 0xFF
            c = 0
        elif op == 0xC3:                        # CLR C
            c = 0
        elif op == 0x94:                        # SUBB A,#imm8
            imm = fetch()
            res = a - imm - c
            c = 1 if res < 0 else 0
            a = res & 0xFF
        elif op == 0x9F:                        # SUBB A,R7
            res = a - r[7] - c
            c = 1 if res < 0 else 0
            a = res & 0xFF
        elif op == 0x9E:                        # SUBB A,R6
            res = a - r[6] - c
            c = 1 if res < 0 else 0
            a = res & 0xFF
        elif op == 0x54:                        # ANL A,#imm8
            a &= fetch()
        elif op == 0xB4:                        # CJNE A,#imm8,rel
            imm = fetch()
            rel = fetch()
            if rel > 127:
                rel -= 256
            c = 1 if a < imm else 0
            if a != imm:
                pc = (pc + rel) & 0xFFFF
        elif op == 0x50:                        # JNC rel
            rel = fetch()
            if rel > 127:
                rel -= 256
            if c == 0:
                pc = (pc + rel) & 0xFFFF
        elif op == 0x80:                        # SJMP rel
            rel = fetch()
            if rel > 127:
                rel -= 256
            pc = (pc + rel) & 0xFFFF
        elif op == 0x02:                        # LJMP addr16
            pc = fetch16()
        elif op == 0x22:                        # RET
            returned = True
            break
        else:
            raise NotImplementedError(f"unsupported 8051 opcode {op:#04x} at PC {pc - 1:#06x}")

    if not returned:
        raise RuntimeError("routine did not return within max_steps")

    target = (xram[TARGET_HIGH] << 8) | xram[TARGET_LOW]
    return target, reads, xram
