# GM5IX0A EC-V14.6 Charge-Target and Capacity-Estimate Patch

[简体中文](README.md) | **English**

This project stems from issues observed on a Mechrevo Yaoshi 15 Pro: the battery
would not charge to full capacity, runtime was short, charging was capped at
16.8 V despite very low cycle counts, the three charging modes behaved
identically, and after a higher-capacity battery upgrade the system still used
the old full-charge estimate. EC firmware reverse engineering traced these
symptoms to factory battery age, accumulated aging counter, and cycle-count
derating, plus a separately maintained full-charge capacity estimate in the EC
fuel gauge.

Unofficial research toolkit and patch source for the ITE EC firmware on the
**Mechrevo Yaoshi 15 Pro / GM5IX0A (MRO13)** laptop.

> **Warning — experimental firmware modification.** Flashing the wrong image or
> losing power mid-flash can brick the EC (recovery may require an SPI
> programmer). Raising the charge voltage of an aged battery can increase
> thermal and aging risk. This project is not affiliated with or endorsed by
> Mechrevo, Tongfang/Uniwill, ITE, XMG/Schenker, or TUXEDO. Use at your own
> risk; no warranty.

## What the patch changes

### Charge target

- **Battery age no longer lowers the charge voltage:** the EC still records
  battery age (`0x036C`/`0x039D`), but the charge-target calculation no longer
  reads it.
- **Accumulated aging counter no longer lowers the charge voltage:**
  `0x09C9`/`0x09CA` are not used for the target.
- **Cycle-count derating is kept:** at 150/250/350/450/550 cycles, the per-cell
  target is reduced by 50/100/150/200/250 mV respectively.
- **Charging-profile derating is kept:**
  - high_capacity: no derating; 17,800 mV for 4S;
  - balanced: 200 mV/cell (800 mV total for 4S), target 17,000 mV;
  - stationary: 400 mV/cell (1,600 mV total for 4S), target 16,200 mV.
- If both a profile derating and a cycle derating apply, the **larger** derating
  wins; they are not added together.
- The final target is the pack-requested base voltage (17,800 mV on this unit)
  minus the derating, written to EC target registers `0x0522/0x0523`.
- The target calculation is at EC file `0x1C704–0x1C823`; the prefix
  `0x1C6E1–0x1C703` and the `RET` at `0x1C824` are preserved.

### Full-charge capacity estimate (`v5_reset_design`)

Current build artifacts carry the `_reset_design` suffix to make clear that
**after flashing and booting, the EC resets/locks the full-charge estimate to
the design capacity and freezes further capacity learning**.

- The full-charge estimate follows the design-capacity field XRAM `0x0312`
  (6400 mAh on this unit) and synchronizes working variables
  `0x0340 / 0x0342 / 0x03C0`, `XIF2 = 0x0404`, and mirrors `0x051C / 0x051E`.
- A 73-byte code cave is added at EC file `0x17372` (CPU `0xF372`); the patched
  EC differs from stock in **395 bytes** total.
- Trade-off: if the real battery capacity is well below the design capacity,
  low-battery percentages will be optimistic and a sudden shutdown under load
  or low temperature becomes possible. BMS low-voltage protection remains
  active.

### Resulting target voltages (4S, base 17,800 mV)

| Mode | TCCD profile | Current test unit (cycles=4) | cycles ≥ 550 |
|---|---|---:|---:|
| Max capacity | `high_capacity` | 17,800 mV | 16,800 mV |
| Balanced | `balanced` | 17,000 mV | 16,800 mV |
| Stationary | `stationary` | 16,200 mV | 16,200 mV |

## Supported configuration

- Model: **GM5IX0A / MRO13** only (verified on one unit).
- EC firmware: **EC-V14.6**, 262144 bytes.
- Battery: **PHID1-00-18-4S1P-1** (cell marking **4ICP5/63/128**), 4S, 15.48 V nominal, 17.8 V charge limit; rated 6300 mAh / 97.5 Wh, typical 6450 mAh / 99.8 Wh; the EC design-capacity field on this unit is 6400 mAh.
- Other models, EC versions, or battery series counts are not supported.

## Repository contents

```text
ecpatch/               Python package: 8051 assembler, patch builder, simulator
  v5.py                Full-charge capacity patch, code cave, v5 image builder
  v4.py                Charge-target voltage calculation (selector and tail)
tools/
  patch_v5.py          Build v5_reset_design EC and BIOS image from stock EC
  verify_v5.py         Offline v5 verification and capacity-cave self-test
  patch_v4.py          Build charge-target-only EC (history/rollback)
  verify_offline.py    Charge-target offline verification
  ec_verify_live.py    Linux read-only live/profile checker (tccd + /dev/mem)
  disasm8051.py        MCS-51 disassembler for the EC code-bank layout
  build_ecflash_img.py Build 16 MiB FAT16 ECFLASH_V4.IMG (rollback/compat)
tests/                 Standard-library unittest suite
docs/                  Safety, design, flashing, verification, history, logs
```

## Quick start

Requires Python 3.10+ and no third-party packages.

```bash
# 1. Build the v5_reset_design EC from your own stock EC image
python3 tools/patch_v5.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin

# 2. Verify offline (full check against your stock image)
python3 tools/verify_v5.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin

# 3. Run the test suite (no firmware required)
python3 -m unittest discover -v
```

- Output `v5_reset_design` EC SHA-256 must be
  `96b9cbcf69023c1266f1bebda526a54452ff266f0e845d0e7a28b559ad1674e8`.
- Full verification ends with `RESULT: ALL V5 OFFLINE CHECKS PASSED`.
- `python3 tools/verify_v5.py` with no arguments runs the capacity-cave and
  synthetic patch self-tests (used in CI).

## Local full build

Local inputs live under `local/`:

```text
local/stock/EC_ITE_EC-V14.6_stock.bin
local/stock/image.bin
local/tools/IFUX64.EFI
local/tools/BOOTX64.EFI
local/legacy/*.bin              # optional extra EC images
```

Build the `v5_reset_design` EC and full BIOS image:

```bash
python3 tools/patch_v5.py \
  --stock local/stock/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin \
  --stock-image local/stock/image.bin \
  --out-image out/image-ageunlock-v5_reset_design.bin
```

- Outputs: `out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin` and
  `out/image-ageunlock-v5_reset_design.bin`.
- The Ventoy-bootable image uses the same FAT16 layout; the local build
  artifact is `out/ECFLASH_V5_reset_design.IMG`, whose `ECFLASH/` directory
  contains the `v5_reset_design` EC, stock EC, rollback ECs, `IFUX64.EFI`, and
  the usage notes.
- `tools/build_ecflash_img.py` currently still builds `ECFLASH_V4.IMG`.

Flashing (using your own `IFUX64.EFI` and UEFI Shell):

```text
fs0:
cd ECFLASH
ls
IFUX64.efi EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin 0 1
```

Rollback is available in the same directory with the stock image or
`EC_ITE_EC-V14.6_ageunlock_v4.bin`. More detailed build, flash, rollback, and
live-check notes are in [docs/flashing.md](docs/flashing.md). Read
[docs/safety.md](docs/safety.md) first.

## Reference hashes

| File | Size | SHA-256 |
|---|---:|---|
| Stock EC-V14.6 | 262144 B | `cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2` |
| `v5_reset_design` EC-V14.6 | 262144 B | `96b9cbcf69023c1266f1bebda526a54452ff266f0e845d0e7a28b559ad1674e8` |
| Reference stock BIOS image | 24117248 B | `3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6` |
| Reference `v5_reset_design` BIOS image | 24117248 B | `78b046a2a79e0e5193079528ab819eb9b852af976d07cd8915d4af138a2c0f59` |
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
