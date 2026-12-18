#!/usr/bin/env python3
"""Minimal MCS-51 disassembler using the GM5IX0A EC code-bank mapping.

Example:
    python3 tools/disasm8051.py patched_ec.bin 0xC704 0xC824
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecpatch.sim8051 import code_byte  # noqa: E402

# opcode -> (format string with "{}" placeholders, operand kinds in order)
# operand kinds:
#   "b"    one-byte value (direct address, bit address, or immediate)
#   "w"    two-byte big-endian immediate/address
#   "r"    signed 8-bit PC-relative target
#   "a11"  11-bit AJMP/ACALL target
OPCODES: dict[int, tuple[str, tuple[str, ...]]] = {}


def d(op: int, fmt: str, *kinds: str) -> None:
    OPCODES[op] = (fmt, kinds)


# Grouped register / indirect instructions.
for i in range(8):
    d(0x08 + i, f"INC R{i}")
    d(0x18 + i, f"DEC R{i}")
    d(0x28 + i, f"ADD A,R{i}")
    d(0x38 + i, f"ADDC A,R{i}")
    d(0x48 + i, f"ORL A,R{i}")
    d(0x58 + i, f"ANL A,R{i}")
    d(0x68 + i, f"XRL A,R{i}")
    d(0x78 + i, f"MOV R{i},#{{}}", "b")
    d(0x88 + i, f"MOV {{}},R{i}", "b")
    d(0x98 + i, f"SUBB A,R{i}")
    d(0xA8 + i, f"MOV R{i},{{}}", "b")
    d(0xB8 + i, f"CJNE R{i},#{{}},{{}}", "b", "r")
    d(0xC8 + i, f"XCH A,R{i}")
    d(0xD8 + i, f"DJNZ R{i},{{}}", "r")
    d(0xE8 + i, f"MOV A,R{i}")
    d(0xF8 + i, f"MOV R{i},A")

for i in range(2):
    d(0x06 + i, f"INC @R{i}")
    d(0x16 + i, f"DEC @R{i}")
    d(0x26 + i, f"ADD A,@R{i}")
    d(0x36 + i, f"ADDC A,@R{i}")
    d(0x46 + i, f"ORL A,@R{i}")
    d(0x56 + i, f"ANL A,@R{i}")
    d(0x66 + i, f"XRL A,@R{i}")
    d(0x76 + i, f"MOV @R{i},#{{}}", "b")
    d(0x86 + i, f"MOV {{}},@R{i}", "b")
    d(0x96 + i, f"SUBB A,@R{i}")
    d(0xA6 + i, f"MOV @R{i},{{}}", "b")
    d(0xB6 + i, f"CJNE @R{i},#{{}},{{}}", "b", "r")
    d(0xC6 + i, f"XCH A,@R{i}")
    d(0xD6 + i, f"XCHD A,@R{i}")
    d(0xE2 + i, f"MOVX A,@R{i}")
    d(0xF2 + i, f"MOVX @R{i},A")
    d(0xE6 + i, f"MOV A,@R{i}")
    d(0xF6 + i, f"MOV @R{i},A")

# AJMP / ACALL share opcodes xx00001 / xx10001.
for op in range(0x100):
    if (op & 0x1F) == 0x01:
        d(op, "AJMP {}" if (op & 0x10) == 0 else "ACALL {}", "a11")

# Remaining instructions.
d(0x00, "NOP")
d(0x02, "LJMP {}", "w")
d(0x03, "RR A")
d(0x04, "INC A")
d(0x05, "INC {}", "b")
d(0x10, "JBC {},{}", "b", "r")
d(0x12, "LCALL {}", "w")
d(0x13, "RRC A")
d(0x14, "DEC A")
d(0x15, "DEC {}", "b")
d(0x20, "JB {},{}", "b", "r")
d(0x22, "RET")
d(0x23, "RL A")
d(0x24, "ADD A,#{}", "b")
d(0x25, "ADD A,{}", "b")
d(0x30, "JNB {},{}", "b", "r")
d(0x32, "RETI")
d(0x33, "RLC A")
d(0x34, "ADDC A,#{}", "b")
d(0x35, "ADDC A,{}", "b")
d(0x40, "JC {}", "r")
d(0x42, "ORL {},A", "b")
d(0x43, "ORL {},#{}", "b", "b")
d(0x44, "ORL A,#{}", "b")
d(0x45, "ORL A,{}", "b")
d(0x50, "JNC {}", "r")
d(0x52, "ANL {},A", "b")
d(0x53, "ANL {},#{}", "b", "b")
d(0x54, "ANL A,#{}", "b")
d(0x55, "ANL A,{}", "b")
d(0x60, "JZ {}", "r")
d(0x62, "XRL {},A", "b")
d(0x63, "XRL {},#{}", "b", "b")
d(0x64, "XRL A,#{}", "b")
d(0x65, "XRL A,{}", "b")
d(0x70, "JNZ {}", "r")
d(0x72, "ORL C,{}", "b")
d(0x73, "JMP @A+DPTR")
d(0x74, "MOV A,#{}", "b")
d(0x75, "MOV {},#{}", "b", "b")
d(0x80, "SJMP {}", "r")
d(0x82, "ANL C,{}", "b")
d(0x83, "MOVC A,@A+PC")
d(0x84, "DIV AB")
d(0x85, "MOV {},{}", "b", "b")
d(0x90, "MOV DPTR,#{}", "w")
d(0x92, "MOV {},C", "b")
d(0x93, "MOVC A,@A+DPTR")
d(0x94, "SUBB A,#{}", "b")
d(0x95, "SUBB A,{}", "b")
d(0xA0, "ORL C,/{}", "b")
d(0xA2, "MOV C,{}", "b")
d(0xA3, "INC DPTR")
d(0xA4, "MUL AB")
d(0xB0, "ANL C,/{}", "b")
d(0xB2, "CPL {}", "b")
d(0xB3, "CPL C")
d(0xB4, "CJNE A,#{},{}", "b", "r")   # CJNE A,#data,rel
d(0xB5, "CJNE A,{},{}", "b", "r")    # CJNE A,direct,rel
d(0xC0, "PUSH {}", "b")
d(0xC2, "CLR {}", "b")
d(0xC3, "CLR C")
d(0xC4, "SWAP A")
d(0xC5, "XCH A,{}", "b")
d(0xD0, "POP {}", "b")
d(0xD2, "SETB {}", "b")
d(0xD3, "SETB C")
d(0xD4, "DA A")
d(0xD5, "DJNZ {},{}", "b", "r")
d(0xE0, "MOVX A,@DPTR")
d(0xE4, "CLR A")
d(0xE5, "MOV A,{}", "b")
d(0xF0, "MOVX @DPTR,A")
d(0xF4, "CPL A")
d(0xF5, "MOV {},A", "b")


def decode_one(ec: bytes | bytearray, pc: int) -> tuple[str, int]:
    """Decode one instruction at CPU address pc, returning (text, length)."""
    op = code_byte(ec, pc)
    if op not in OPCODES:
        return f"{pc:04X}  {op:02X}            DB {op:02X}", 1

    fmt, kinds = OPCODES[op]
    offset = pc + 1
    length = 1
    raw_values: list[int] = []
    for kind in kinds:
        if kind in ("b", "r", "a11"):
            raw_values.append(code_byte(ec, offset))
            offset += 1
            length += 1
        elif kind == "w":
            hi = code_byte(ec, offset)
            lo = code_byte(ec, offset + 1)
            raw_values.append((hi << 8) | lo)
            offset += 2
            length += 2
        else:
            raise ValueError(f"bad operand kind: {kind}")

    operands: list[str] = []
    for kind, raw in zip(kinds, raw_values):
        if kind == "b":
            operands.append(f"{raw:02X}")
        elif kind == "w":
            operands.append(f"{raw:04X}")
        elif kind == "r":
            rel = raw - 256 if raw > 127 else raw
            target = (pc + length + rel) & 0xFFFF
            operands.append(f"{target:04X}")
        elif kind == "a11":
            target = ((pc + 2) & 0xF800) | ((op & 0xE0) << 3) | raw
            operands.append(f"{target:04X}")

    text = fmt.format(*operands) if operands else fmt
    raw_hex = " ".join(f"{code_byte(ec, pc + i):02X}" for i in range(length))
    return f"{pc:04X}  {raw_hex:<13} {text}", length


def disassemble(ec: bytes | bytearray, start_pc: int, end_pc: int) -> list[str]:
    lines: list[str] = []
    pc = start_pc
    while pc < end_pc:
        text, length = decode_one(ec, pc)
        lines.append(text)
        pc += length
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Disassemble a GM5IX0A EC image using its code-bank mapping.",
    )
    parser.add_argument("ec", type=Path, help="262144-byte EC image")
    parser.add_argument("start", type=lambda s: int(s, 0), help="start CPU address")
    parser.add_argument("end", type=lambda s: int(s, 0), help="end CPU address (exclusive)")
    args = parser.parse_args(argv)

    ec = args.ec.read_bytes()
    if len(ec) < 0x20000:
        parser.error("EC image is too small for the 0x8000-0xFFFF code bank")
    for line in disassemble(ec, args.start, args.end):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
