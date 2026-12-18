# GM5IX0A EC Charge-Target Profiles

[简体中文](README.md) | **English**

This project stems from issues observed on a Mechrevo Yaoshi 15 Pro: the battery
would not charge to full capacity, runtime was short, charging was capped at
16.8 V despite very low cycle counts, and the three charging modes behaved
identically. EC firmware reverse engineering traced these symptoms to three
derating mechanisms — factory battery age, accumulated aging counter, and cycle
count — commonly known as a battery charge limit.

Unofficial research toolkit and patch source for the ITE EC firmware on the
**Mechrevo Yaoshi 15 Pro / GM5IX0A (MRO13)** laptop.

The patch rewrites the EC charge-target selector so that the
charging profile controls the final target voltage, while battery-age and
accumulated-aging-counter derating no longer affect it.

> **Warning — experimental firmware modification.** Flashing the wrong image or
> losing power mid-flash can brick the EC (recovery may require an SPI
> programmer). Raising the charge voltage of an aged battery can increase
> thermal and aging risk. This project is not affiliated with or endorsed by
> Mechrevo, Tongfang/Uniwill, ITE, XMG/Schenker, or TUXEDO. Use at your own
> risk; no warranty.

## What the patch changes

- **Battery-age derating removed from target selection:** XRAM `0x0A51` is no
  longer read (the original tasks still record `0x036C`/`0x039D`).
- **Accumulated-aging-counter derating removed from target selection:** XRAM
  `0x09C9`/`0x09CA` are no longer read or used for the target.
- **Cycle-count derating kept:** `150/250/350/450/550` cycles → `50/100/150/200/250`
  mV/cell (XRAM `0x0A4B:0x0A4C`, big-endian).
- **Profile derating from `0x07A6 & 0x30`:**
  - `0x00` high_capacity: 0 mV/cell
  - `0x10` balanced: 200 mV/cell
  - `0x20` stationary: 400 mV/cell
- Profile and cycle derating combine by **max()**, not addition.
- 400 mV/cell is represented by the `0xFF` sentinel and mapped to a fixed
  1,600 mV total (**4S only**).
- Only the 288-byte region `0x1C704–0x1C823` is rewritten; **282 bytes** differ
  from the stock EC. The prefix `0x1C6E1–0x1C703` and the `RET` at `0x1C824`
  are preserved.

### Resulting target voltages (4S, base 17,800 mV)

| Mode | TCCD profile | Current test unit (cycles=3) | cycles ≥ 550 |
|---|---|---:|---:|
| Max capacity | `high_capacity` | 17,800 mV | 16,800 mV |
| Balanced | `balanced` | 17,000 mV | 16,800 mV |
| Stationary | `stationary` | 16,200 mV | 16,200 mV |

## Supported configuration

- Model: **GM5IX0A / MRO13** only (verified on one unit).
- EC firmware: **EC-V14.6**, 262144 bytes.
- Battery: **4S**, base 17,800 mV.
- Other models, EC versions, or battery series counts are not supported.

## Repository contents

The repository provides the patch generator, offline verifier, live checker,
disassembler, tests, and documentation. To build and flash the patch, supply
your own stock EC-V14.6 image and flashing tools and check them against the
hashes below.

```text
ecpatch/               Python package: 8051 assembler, patch builder, simulator
tools/
  patch_v4.py           Generate the patched EC from a stock EC image (SHA-guarded)
  verify_offline.py     Subset 8051 verification; runs without any firmware
  ec_verify_live.py     Linux read-only live/profile checker (tccd + /dev/mem)
  disasm8051.py         Corrected MCS-51 disassembler for the EC code-bank layout
  build_ecflash_img.py  Build 16 MiB FAT16 ECFLASH_V4.IMG from local/ inputs
tests/                  Standard-library unittest suite
docs/                   Safety, design, flashing, verification, history, logs
```

## Quick start

Requires Python 3.10+ and no third-party packages.

```bash
# 1. Build the patched EC from your own stock EC image
python3 tools/patch_v4.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin

# 2. Verify offline (full check against your stock image)
python3 tools/verify_offline.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin

# 3. Run the test suite (no firmware required)
python3 -m unittest discover -v
```

- Output EC SHA-256 must be
  `3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e`.
- Full verification ends with `ALL V4 CHECKS PASSED`.
- `python3 tools/verify_offline.py` with no arguments runs synthetic
  code-region tests without any vendor firmware (used in CI).

### Local build inputs

Local stock firmware, BIOS image, and flashing tools live under `local/`
(`local/stock/`, `local/tools/`, optional `local/legacy/`).
With those inputs in place, the full local build is:

```bash
python3 tools/patch_v4.py \
  --stock local/stock/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin \
  --stock-image local/stock/image.bin \
  --out-image out/image-ageunlock-v4.bin

python3 tools/build_ecflash_img.py
```

`build_ecflash_img.py` writes `out/ECFLASH_V4.IMG` (16 MiB FAT16, label
`ECFLASH`) and requires `mkfs.vfat` (dosfstools) plus `mmd`/`mcopy` (mtools).

Flashing and rollback instructions (using your own `IFUX64.EFI` and UEFI Shell)
are in [docs/flashing.md](docs/flashing.md). Read
[docs/safety.md](docs/safety.md) first.

## Reference hashes

| File | Size | SHA-256 |
|---|---:|---|
| Stock EC-V14.6 | 262144 B | `cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2` |
| Patched EC-V14.6 | 262144 B | `3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e` |
| Reference stock BIOS image | 24117248 B | `3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6` |
| Reference patched BIOS image | 24117248 B | `6ea870c0b76820b8bd326cda5e7473f2b91cac5b252c0d8b3093bc97bb72ade3` |
| External `IFUX64.EFI` | 94784 B | `b013ddd898061a96bd10c8faffeb0b54300e5be4dcd933728b8a927b759f362d` |

The BIOS image hashes apply only when the source BIOS image matches the
reference; the EC slice inside the image is what matters for this patch.

## Documentation

The detailed documentation is currently written in Chinese:

- [docs/safety.md](docs/safety.md) — safety, compatibility, and unverified risks
- [docs/design.md](docs/design.md) — register map, algorithm, byte accounting
- [docs/flashing.md](docs/flashing.md) — build, flash, rollback, and live check
- [docs/verification.md](docs/verification.md) — offline and live verification records
- [docs/history.md](docs/history.md) — version history and the `0xB4`/`0xB5` lesson
- [docs/logs/](docs/logs/) — sanitized verification logs

Translations and corrections are welcome.

## License

- Source code and tests: **MIT** — see [LICENSE](LICENSE).
- Documentation and logs: **CC BY 4.0**, unless stated otherwise — see
  [NOTICE](NOTICE).

All product names and trademarks belong to their respective owners. This
project is unofficial and provides no warranty.
