#!/usr/bin/env python3
"""Build the 16 MiB FAT16 ECFLASH_V4.IMG boot image from local inputs.

Inputs default to the gitignored local/ directory:
  local/stock/EC_ITE_EC-V14.6_stock.bin
  local/tools/IFUX64.EFI
  local/tools/BOOTX64.EFI
  local/legacy/*.bin                 (optional extra EC images)

Requires dosfstools (mkfs.vfat/mkfs.fat) and mtools (mmd, mcopy).
The generated image is written to out/ECFLASH_V4.IMG by default.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecpatch import v4  # noqa: E402

DEFAULT_STOCK_EC = ROOT / "local/stock/EC_ITE_EC-V14.6_stock.bin"
DEFAULT_IFUX64 = ROOT / "local/tools/IFUX64.EFI"
DEFAULT_UEFI_SHELL = ROOT / "local/tools/BOOTX64.EFI"
DEFAULT_LEGACY_DIR = ROOT / "local/legacy"
DEFAULT_OUT_IMG = ROOT / "out/ECFLASH_V4.IMG"

STOCK_NAME = "EC_ITE_EC-V14.6_stock.bin"
PATCHED_NAME = "EC_ITE_EC-V14.6_ageunlock_v4.bin"
IFUX64_NAME = "IFUX64.EFI"
UEFI_SHELL_NAME = "BOOTX64.EFI"

IFUX64_SHA256 = "b013ddd898061a96bd10c8faffeb0b54300e5be4dcd933728b8a927b759f362d"
IMAGE_SIZE_KIB = 16 * 1024


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_readme(legacy_names: list[str]) -> str:
    lines = [
        "UEFI Shell EC 刷写目录",
        "=====================",
        "",
        "适用：GM5IX0A / MRO13，原厂 EC-V14.6，4S 电池",
        "",
        "当前补丁：",
        "  最大容量 17,800 mV / 均衡 17,000 mV / 工作站 16,200 mV",
        "  电池年龄与累计老化计数降额不再参与目标选择；循环次数降额保留。",
        "",
        "刷写 v4：",
        "  fs0:",
        "  cd ECFLASH",
        "  ls",
        f"  IFUX64.efi {PATCHED_NAME} 0 1",
        "",
        "回滚 / 备用：",
        f"  原厂 EC:  IFUX64.efi {STOCK_NAME} 0 1",
    ]
    for name in legacy_names:
        lines.append(f"  {name}:  IFUX64.efi {name} 0 1")
    lines += [
        "",
        "注意：",
        "- 接好电源适配器，刷写过程中不要断电或强制关机。",
        "- 确认 EC 文件为完整的 262144 字节。",
        "- 等到 Verify OK 并让机器自动复位。",
        "- 刷完进 Linux 后可在最大容量模式读 EC 0x0522/0x0523；应为 88 45 = 17800 mV。",
        "",
    ]
    return "\n".join(lines)


def run_command(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        raise SystemExit(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout.strip()}"
        )


def read_from_image(mcopy: str, image: Path, path: str) -> bytes:
    proc = subprocess.run(
        [mcopy, "-i", str(image), f"::{path}", "-"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        raise SystemExit(
            f"failed to read {path} from image: "
            f"{proc.stderr.decode(errors='replace').strip()}"
        )
    return proc.stdout


def read_input(path: Path, label: str) -> bytes:
    if not path.is_file():
        raise SystemExit(f"missing {label}: {path}")
    return path.read_bytes()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the 16 MiB FAT16 ECFLASH_V4.IMG boot image.",
    )
    parser.add_argument("--stock-ec", type=Path, default=DEFAULT_STOCK_EC,
                        help=f"stock EC-V14.6 image (default: {DEFAULT_STOCK_EC})")
    parser.add_argument("--ifux64", type=Path, default=DEFAULT_IFUX64,
                        help=f"IFUX64.EFI tool (default: {DEFAULT_IFUX64})")
    parser.add_argument("--uefi-shell", type=Path, default=DEFAULT_UEFI_SHELL,
                        help=f"UEFI Shell BOOTX64.EFI (default: {DEFAULT_UEFI_SHELL})")
    parser.add_argument("--legacy-dir", type=Path, default=DEFAULT_LEGACY_DIR,
                        help=f"optional directory of extra EC images (default: {DEFAULT_LEGACY_DIR})")
    parser.add_argument("--out-img", type=Path, default=DEFAULT_OUT_IMG,
                        help=f"output FAT16 image (default: {DEFAULT_OUT_IMG})")
    args = parser.parse_args(argv)

    mkfs = shutil.which("mkfs.vfat") or shutil.which("mkfs.fat")
    mcopy = shutil.which("mcopy")
    mmd = shutil.which("mmd")
    if not mkfs:
        raise SystemExit("mkfs.vfat/mkfs.fat not found (install dosfstools)")
    if not mcopy or not mmd:
        raise SystemExit("mcopy/mmd not found (install mtools)")

    stock_bytes = read_input(args.stock_ec, "stock EC")
    patched_bytes = v4.patch_stock_ec(stock_bytes)

    ifux_bytes = read_input(args.ifux64, "IFUX64.EFI")
    if sha256(ifux_bytes) != IFUX64_SHA256:
        raise SystemExit(
            f"unexpected IFUX64.EFI SHA-256: {sha256(ifux_bytes)} "
            f"(expected {IFUX64_SHA256})"
        )

    shell_bytes = read_input(args.uefi_shell, "UEFI Shell")

    legacy: dict[str, bytes] = {}
    if args.legacy_dir.is_dir():
        for path in sorted(args.legacy_dir.glob("*.bin")):
            if path.name in (STOCK_NAME, PATCHED_NAME):
                raise SystemExit(f"legacy EC name conflicts with built-in file: {path.name}")
            data = path.read_bytes()
            if len(data) != v4.EC_SIZE:
                raise SystemExit(f"legacy EC must be {v4.EC_SIZE} bytes: {path}")
            legacy[path.name] = data

    readme_bytes = build_readme(list(legacy)).encode("utf-8")

    out_img: Path = args.out_img
    out_img.parent.mkdir(parents=True, exist_ok=True)
    out_img.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        stock_path = tmp / STOCK_NAME
        patched_path = tmp / PATCHED_NAME
        readme_path = tmp / "README.txt"
        stock_path.write_bytes(stock_bytes)
        patched_path.write_bytes(patched_bytes)
        readme_path.write_bytes(readme_bytes)

        run_command([
            mkfs, "-C", "-F", "16", "-n", "ECFLASH",
            "-R", "4", "-r", "512", "-s", "4",
            str(out_img), str(IMAGE_SIZE_KIB),
        ])
        run_command([mmd, "-i", str(out_img), "::/EFI", "::/EFI/BOOT", "::/ECFLASH"])
        run_command([mcopy, "-i", str(out_img), str(args.uefi_shell),
                     f"::/EFI/BOOT/{UEFI_SHELL_NAME}"])
        run_command([mcopy, "-i", str(out_img), str(args.ifux64),
                     f"::/ECFLASH/{IFUX64_NAME}"])
        run_command([mcopy, "-i", str(out_img), str(stock_path),
                     f"::/ECFLASH/{STOCK_NAME}"])
        run_command([mcopy, "-i", str(out_img), str(patched_path),
                     f"::/ECFLASH/{PATCHED_NAME}"])
        run_command([mcopy, "-i", str(out_img), str(readme_path),
                     "::/ECFLASH/README.txt"])
        for name, data in legacy.items():
            tmp_ec = tmp / name
            tmp_ec.write_bytes(data)
            run_command([mcopy, "-i", str(out_img), str(tmp_ec), f"::/ECFLASH/{name}"])

    expected = {
        "/EFI/BOOT/BOOTX64.EFI": shell_bytes,
        f"/ECFLASH/{IFUX64_NAME}": ifux_bytes,
        f"/ECFLASH/{STOCK_NAME}": stock_bytes,
        f"/ECFLASH/{PATCHED_NAME}": patched_bytes,
        "/ECFLASH/README.txt": readme_bytes,
    }
    for name, data in legacy.items():
        expected[f"/ECFLASH/{name}"] = data

    if out_img.stat().st_size != IMAGE_SIZE_KIB * 1024:
        raise SystemExit(f"unexpected image size: {out_img.stat().st_size}")

    for image_path, expected_bytes in expected.items():
        actual = read_from_image(mcopy, out_img, image_path)
        if actual != expected_bytes:
            raise SystemExit(f"read-back mismatch inside image: {image_path}")

    print(f"ECFLASH image : {out_img}")
    print(f"size          : {out_img.stat().st_size} bytes (FAT16, label ECFLASH)")
    print(f"sha256        : {sha256(out_img.read_bytes())}")
    print("included      :")
    for image_path in expected:
        print(f"  {image_path}")
    print("read-back     : all files match inputs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
