"""Tiny 8051 byte emitter with label fixups used to build the EC patch region."""
from __future__ import annotations


class Asm:
    """Emit 8051 machine code at a CPU base address and resolve labels."""

    def __init__(self, base: int) -> None:
        self.base = base
        self.code = bytearray()
        self.labels: dict[str, int] = {}
        # (offset in code, kind, label, instruction address, instruction length)
        self.fixups: list[tuple[int, str, str, int, int]] = []

    @property
    def pc(self) -> int:
        return self.base + len(self.code)

    def label(self, name: str) -> None:
        self.labels[name] = self.pc

    def emit(self, *values: int) -> None:
        self.code.extend(values)

    def imm8(self, op: int, value: int) -> None:
        if not 0 <= value <= 0xFF:
            raise ValueError(f"imm8 out of range: {value:#x}")
        self.emit(op, value)

    def imm16(self, op: int, value: int) -> None:
        if not 0 <= value <= 0xFFFF:
            raise ValueError(f"imm16 out of range: {value:#x}")
        self.emit(op, (value >> 8) & 0xFF, value & 0xFF)

    def rel(self, op: int, label: str) -> None:
        pos = len(self.code)
        self.emit(op, 0)
        self.fixups.append((pos + 1, "rel", label, self.base + pos, 2))

    def rel3(self, op: int, imm8: int, label: str) -> None:
        pos = len(self.code)
        self.emit(op, imm8, 0)
        self.fixups.append((pos + 2, "rel", label, self.base + pos, 3))

    def abs16(self, op: int, label: str) -> None:
        pos = len(self.code)
        self.emit(op, 0, 0)
        self.fixups.append((pos + 1, "abs", label, self.base + pos, 3))

    def finish(self) -> bytes:
        for pos, kind, label, iaddr, ilen in self.fixups:
            if label not in self.labels:
                raise ValueError(f"undefined label: {label}")
            target = self.labels[label]
            if kind == "abs":
                self.code[pos] = (target >> 8) & 0xFF
                self.code[pos + 1] = target & 0xFF
            else:
                rel = target - (iaddr + ilen)
                if not -128 <= rel <= 127:
                    raise ValueError(f"branch out of range: {label} rel={rel}")
                self.code[pos] = rel & 0xFF
        return bytes(self.code)
