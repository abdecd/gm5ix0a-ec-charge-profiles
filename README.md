# GM5IX0A EC-V14.6 充电目标电压补丁

**简体中文** | [English](README.en.md)

本项目源于机械革命耀世 15 Pro 电池充不满、续航不足、循环次数极低却被限制在 16.8 V、
三种充电模式无区别等现象。通过 EC 固件逆向分析，定位到出厂写入的电池年龄、累计老化计数
及循环次数三种降额机制，即用户俗称的「电池锁容」。

面向机械革命 耀世 15 Pro / **GM5IX0A（MRO13）** 的 ITE EC 固件非官方研究项目，
包含补丁生成器、离线验证器、实机检查工具、测试和文档。构建和刷写时请自备原厂
EC-V14.6 镜像与刷写工具，并核对下方参考哈希。

> **警告：实验性固件修改。** 刷错镜像或刷写中断可能导致 EC 变砖（可能需要 SPI 编程器
> 救回）。对使用较久的电池提高充电电压可能增加发热和老化风险。本项目与机械革命、
> 同方/Uniwill、ITE、XMG/Schenker、TUXEDO 均无关联；使用风险自行承担，不提供任何担保。

## 本补丁做了什么

- **目标选择不再读取电池年龄**（XRAM `0x0A51`）；原任务仍继续记录 `0x036C`/`0x039D`。
- **目标选择不再读取累计老化计数**（XRAM `0x09C9`/`0x09CA`）。
- **保留循环次数降额**：150/250/350/450/550 次 → 50/100/150/200/250 mV/节
  （XRAM `0x0A4B:0x0A4C`，大端）。
- **按充电模式降额**（读取 `0x07A6 & 0x30`）：
  - `0x00` 最大容量：0 mV/节
  - `0x10` 均衡：200 mV/节
  - `0x20` 工作站：400 mV/节
- 模式降额与循环降额**取较大者**，不叠加。
- 400 mV/节用 `0xFF` 哨兵表示，在尾段映射为固定 **1,600 mV**（仅适用于 4S）。
- 只改写 EC 文件 `0x1C704–0x1C823` 共 **288 字节**；与原厂实际不同 **282 字节**。
  前缀 `0x1C6E1–0x1C703` 与 `0x1C824` 的 `RET` 保持原厂不变。

### 目标电压结果（4S，基础 17,800 mV）

| 模式 | TCCD profile | 当前测试机（循环 3 次） | 循环 ≥ 550 次 |
|---|---|---:|---:|
| 最大容量 | `high_capacity` | 17,800 mV | 16,800 mV |
| 均衡 | `balanced` | 17,000 mV | 16,800 mV |
| 工作站 | `stationary` | 16,200 mV | 16,200 mV |

## 支持范围

- 机型：仅 **GM5IX0A / MRO13**（目前在一台实机验证）。
- EC：**EC-V14.6**，262144 字节。
- 电池：**4S**，基础电压 17,800 mV。
- 不支持其他机型、其他 EC 版本或非 4S 电池。

## 仓库结构

```text
ecpatch/               Python 包：8051 汇编器、补丁生成、模拟器
tools/
  patch_v4.py          从自备原厂 EC 生成补丁 EC（带 SHA-256 校验）
  verify_offline.py    离线验证；不带参数也能用合成数据运行
  ec_verify_live.py    Linux 实机只读验证（tccd + /dev/mem）
  disasm8051.py        修正后的 MCS-51 反汇编器
  build_ecflash_img.py 从 local/ 输入构建 16 MiB FAT16 ECFLASH_V4.IMG
tests/                 仅依赖标准库的 unittest 测试
docs/                  安全、设计、刷写、验证、历史与脱敏日志
```

## 快速开始

需要 Python 3.10+，无第三方依赖。

```bash
# 1. 从自己的原厂 EC 生成补丁 EC
python3 tools/patch_v4.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin

# 2. 离线验证（提供原厂 EC 时执行完整检查）
python3 tools/verify_offline.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin

# 3. 跑单元测试（不需要任何固件）
python3 -m unittest discover -v
```

- 生成的补丁 EC（基于 EC-V14.6）的 SHA-256 应为
  `3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e`。
- 完整验证最后应输出 `ALL V4 CHECKS PASSED`。
- `python3 tools/verify_offline.py` 不带参数时只验证新代码区域，适合 CI。

## 本地完整构建

本地输入放在 `local/` 下：

```text
local/stock/EC_ITE_EC-V14.6_stock.bin
local/stock/image.bin
local/tools/IFUX64.EFI
local/tools/BOOTX64.EFI
local/legacy/*.bin              # 可选，额外备用 EC
```

构建补丁 EC、完整 BIOS 镜像和 Ventoy 可启动的 FAT16 镜像：

```bash
python3 tools/patch_v4.py \
  --stock local/stock/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin \
  --stock-image local/stock/image.bin \
  --out-image out/image-ageunlock-v4.bin

python3 tools/build_ecflash_img.py
```

- `build_ecflash_img.py` 需要 `mkfs.vfat`（dosfstools）以及 `mmd`/`mcopy`（mtools）
- 输出：`out/EC_ITE_EC-V14.6_ageunlock_v4.bin`、`out/image-ageunlock-v4.bin`、`out/ECFLASH_V4.IMG`

刷写和回滚步骤（需自备 `IFUX64.EFI` 和 UEFI Shell）见
[docs/flashing.md](docs/flashing.md)。**动手前请先读 [docs/safety.md](docs/safety.md)。**

## 参考哈希

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| 原厂 EC-V14.6 | 262144 B | `cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2` |
| 补丁后的 EC-V14.6 | 262144 B | `3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e` |
| 参考原厂 BIOS 镜像 | 24117248 B | `3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6` |
| 参考补丁 BIOS 镜像 | 24117248 B | `6ea870c0b76820b8bd326cda5e7473f2b91cac5b252c0d8b3093bc97bb72ade3` |
| 外部 `IFUX64.EFI` | 94784 B | `b013ddd898061a96bd10c8faffeb0b54300e5be4dcd933728b8a927b759f362d` |

BIOS 镜像哈希仅在原厂镜像与参考镜像一致时成立；镜像其他区域不同也不影响 EC 补丁，
只要 EC 切片一致即可。

## 文档

- [docs/safety.md](docs/safety.md)：安全、兼容范围、功能边界和未验证项
- [docs/design.md](docs/design.md)：寄存器、算法、字节账和关键指令
- [docs/flashing.md](docs/flashing.md)：生成、刷写、回滚、刷后验证
- [docs/verification.md](docs/verification.md)：离线和实机验证记录
- [docs/history.md](docs/history.md)：版本历史与 `0xB4`/`0xB5` 操作码教训
- [docs/logs/](docs/logs/)：脱敏后的验证日志

## 许可

- 源代码和测试：**MIT**，见 [LICENSE](LICENSE)。
- 文档和日志：除另有说明外为 **CC BY 4.0**，见 [NOTICE](NOTICE)。

所有产品名称和商标归各自所有者所有。本项目为非官方项目，不提供任何担保。
