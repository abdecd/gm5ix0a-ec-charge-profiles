# GM5IX0A EC-V14.6 充电目标与容量估算补丁

**简体中文** | [English](README.en.md)

本项目源于机械革命耀世 15 Pro 电池充不满、续航不足、循环次数极低却被限制在 16.8 V、
三种充电模式无区别，以及更换高容量电池后系统仍按旧满充容量估算等问题。通过 EC 固件逆向分析，
定位到出厂写入的电池年龄、累计老化计数、循环次数三种降额机制，以及 EC 燃料计独立维护的
满充容量估算，即用户俗称的「电池锁容」。

面向机械革命 耀世 15 Pro / **GM5IX0A（MRO13）** 的 ITE EC 固件非官方研究项目，
包含补丁生成器、离线验证器、实机检查工具、测试和文档。构建和刷写时请自备原厂
EC-V14.6 镜像与刷写工具，并核对下方参考哈希。

> **警告：实验性固件修改。** 刷错镜像或刷写中断可能导致 EC 变砖（可能需要 SPI 编程器
> 救回）。对使用较久的电池提高充电电压可能增加发热和老化风险。本项目与机械革命、
> 同方/Uniwill、ITE、XMG/Schenker、TUXEDO 均无关联；使用风险自行承担，不提供任何担保。

## 本补丁做了什么

### 充电目标

- **不再因为电池年龄而降低充电电压**：EC 仍会记录电池年龄（`0x036C`/`0x039D`），
  但计算充电截止电压时不再参考它。
- **不再因为累计老化计数而降低充电电压**：`0x09C9`/`0x09CA` 不参与目标电压计算。
- **保留循环次数降额**：达到 150/250/350/450/550 次循环时，每节电池的目标电压分别降低
  50/100/150/200/250 mV。
- **保留充电模式降额**：
  - 最大容量：不降额，4S 目标 17,800 mV；
  - 均衡：每节降低 200 mV（4S 共 800 mV），目标 17,000 mV；
  - 工作站：每节降低 400 mV（4S 共 1,600 mV），目标 16,200 mV。
- 模式降额与循环降额同时存在时，**取两者中更大的降额值**，不叠加。
- 最终目标电压 = 电池请求的基础电压（本机 17,800 mV）减去上述降额，写入 EC 充电目标
  寄存器 `0x0522/0x0523`。
- 目标计算逻辑位于 EC 文件 `0x1C704–0x1C823`；前缀 `0x1C6E1–0x1C703` 与 `0x1C824`
  的 `RET` 保持原厂不变。

### 满充容量估算（`v5_reset_design`）

当前构建产物统一带 `_reset_design` 后缀，表示**刷入并启动后，EC 会把满充容量重置/固定为
设计容量，并冻结后续容量学习**。

- 满充容量估算跟随设计容量字段 XRAM `0x0312`（本机 6400 mAh），同步工作变量
  `0x0340 / 0x0342 / 0x03C0`、`XIF2 = 0x0404` 及镜像 `0x051C / 0x051E`。
- 新增 73 字节代码洞穴（EC 文件 `0x17372`，CPU `0xF372`）；相对原厂 EC 共 **395 字节**不同。
- 代价：若电池真实容量明显低于设计容量，低电量阶段的百分比会偏乐观，大负载或低温下
  可能出现提前掉电。BMS 低压保护仍然有效。

### 目标电压结果（4S，基础 17,800 mV）

| 模式 | TCCD profile | 当前测试机（循环 4 次） | 循环 ≥ 550 次 |
|---|---|---:|---:|
| 最大容量 | `high_capacity` | 17,800 mV | 16,800 mV |
| 均衡 | `balanced` | 17,000 mV | 16,800 mV |
| 工作站 | `stationary` | 16,200 mV | 16,200 mV |

## 支持范围

- 机型：仅 **GM5IX0A / MRO13**（目前在一台实机验证）。
- EC：**EC-V14.6**，262144 字节。
- 电池：**PHID1-00-18-4S1P-1**（电芯标识 **4ICP5/63/128**），4S，标称 15.48 V，充电限制电压 17.8 V；额定 6300 mAh / 97.5 Wh，典型 6450 mAh / 99.8 Wh；本机 EC 设计容量字段为 6400 mAh。
- 不支持其他机型、其他 EC 版本或非 4S 电池。

## 仓库结构

```text
ecpatch/               Python 包：8051 汇编器、补丁生成、模拟器
  v5.py                满充容量估算补丁、代码洞穴与 v5 镜像生成
  v4.py                充电目标电压计算（选择器与尾段）
tools/
  patch_v5.py          从原厂 EC 生成 v5_reset_design EC 与 BIOS 镜像
  verify_v5.py         v5 离线验证与容量洞穴自检
  patch_v4.py          生成仅含充电目标修改的 EC（历史/回滚用）
  verify_offline.py    充电目标补丁离线验证
  ec_verify_live.py    Linux 实机只读验证（tccd + /dev/mem）
  disasm8051.py        MCS-51 反汇编器
  build_ecflash_img.py 构建 16 MiB FAT16 ECFLASH_V4.IMG（回滚/兼容用）
tests/                 仅依赖标准库的 unittest 测试
docs/                  安全、设计、刷写、验证、历史与脱敏日志
```

## 快速开始

需要 Python 3.10+，无第三方依赖。

```bash
# 1. 从自己的原厂 EC 生成 v5_reset_design EC
python3 tools/patch_v5.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin

# 2. 离线验证（提供原厂 EC 时执行完整检查）
python3 tools/verify_v5.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin

# 3. 跑单元测试（不需要任何固件）
python3 -m unittest discover -v
```

- 生成的 `v5_reset_design` EC（基于 EC-V14.6）SHA-256 应为
  `96b9cbcf69023c1266f1bebda526a54452ff266f0e845d0e7a28b559ad1674e8`。
- 完整验证最后应输出 `RESULT: ALL V5 OFFLINE CHECKS PASSED`。
- `python3 tools/verify_v5.py` 不带参数时运行容量洞穴和补丁区域自检，适合 CI。

## 本地完整构建

本地输入放在 `local/` 下：

```text
local/stock/EC_ITE_EC-V14.6_stock.bin
local/stock/image.bin
local/tools/IFUX64.EFI
local/tools/BOOTX64.EFI
local/legacy/*.bin              # 可选，额外备用 EC
```

构建 `v5_reset_design` EC 与完整 BIOS 镜像：

```bash
python3 tools/patch_v5.py \
  --stock local/stock/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin \
  --stock-image local/stock/image.bin \
  --out-image out/image-ageunlock-v5_reset_design.bin
```

- 输出：`out/EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin`、
  `out/image-ageunlock-v5_reset_design.bin`
- Ventoy 可启动镜像沿用相同的 FAT16 目录布局；本机构建产物为
  `out/ECFLASH_V5_reset_design.IMG`，`ECFLASH/` 目录内包含 `v5_reset_design` EC、
  原厂 EC、回滚 EC、`IFUX64.EFI` 与说明文件。
- `tools/build_ecflash_img.py` 目前仍用于构建 `ECFLASH_V4.IMG`。

刷写步骤（需自备 `IFUX64.EFI` 和 UEFI Shell）：

```text
fs0:
cd ECFLASH
ls
IFUX64.efi EC_ITE_EC-V14.6_ageunlock_v5_reset_design.bin 0 1
```

回滚可在同一目录执行原厂镜像或 `EC_ITE_EC-V14.6_ageunlock_v4.bin`。更完整的刷写、
回滚和实机检查说明见 [docs/flashing.md](docs/flashing.md)。**动手前请先读
[docs/safety.md](docs/safety.md)。**

## 参考哈希

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| 原厂 EC-V14.6 | 262144 B | `cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2` |
| `v5_reset_design` EC-V14.6 | 262144 B | `96b9cbcf69023c1266f1bebda526a54452ff266f0e845d0e7a28b559ad1674e8` |
| 参考原厂 BIOS 镜像 | 24117248 B | `3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6` |
| 参考 `v5_reset_design` BIOS 镜像 | 24117248 B | `78b046a2a79e0e5193079528ab819eb9b852af976d07cd8915d4af138a2c0f59` |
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
