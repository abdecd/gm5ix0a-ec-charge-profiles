# Contributing

Thanks for helping with the GM5IX0A / MRO13 EC-V14.6 patch research.

## Ground rules

- Keep commits to source, tests, and documentation. Firmware images,
  `.pkg`/`.IMG` files, `*.EFI` tools, and machine dumps are excluded by
  `.gitignore`.
- Keep firmware-specific assumptions explicit: EC version, 4S battery, base
  voltage, and CPU/EC file offsets.
- Do not weaken the stock SHA-256 guard without strong evidence and tests.
- Pull requests should be reproducible from a user-supplied stock EC image.

## Running checks

No third-party Python packages are required (Python 3.10+):

```bash
python3 -m unittest discover -v
python3 tools/verify_offline.py
python3 tools/patch_v4.py --help
```

Optional integration checks against a local stock EC image:

```bash
STOCK_EC=/path/to/EC_ITE_EC-V14.6_stock.bin \
STOCK_IMAGE=/path/to/image.bin \
python3 -m unittest discover -v
```

These paths are read from the environment.

## Code and documentation style

- Standard library only; keep scripts runnable directly from `tools/`.
- Every opcode or byte-offset change must have a regression test.
- Safety warnings and compatibility limits belong in `docs/safety.md` and both
  README files.
- English or Chinese contributions are welcome.
