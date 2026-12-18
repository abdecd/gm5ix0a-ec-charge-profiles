# 生成、刷写与回滚指南

> 先阅读 [safety.md](safety.md)。刷 EC 有变砖风险。
> 开始前自行准备原厂 EC 镜像、`IFUX64.EFI` 和 UEFI Shell，并核对下面的 SHA-256。

## 1. 准备所需文件

| 文件 | 大小 | SHA-256（用于核对） |
|---|---:|---|
| 原厂 EC `EC_ITE_EC-V14.6_stock.bin` | 262144 B | `cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2` |
| `IFUX64.EFI`（外部工具） | 94784 B | `b013ddd898061a96bd10c8faffeb0b54300e5be4dcd933728b8a927b759f362d` |
| 可选：原厂完整 BIOS 镜像 `image.bin` | 24117248 B | `3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6` |
| 可选：UEFI Shell（测试用 `BOOTX64.EFI`） | 902080 B | `da5f4aa2008e6e26c3553b3dee4cf835ceac88820658693704cea35f62733ce3` |

- 如果原厂 EC 的 SHA-256 不一致，**不要**继续套用补丁；脚本会拒绝未知版本。
- `IFUX64.EFI` 通常来自同方/Uniwill 的官方 EC 更新包，或在官方支持页面获取。

## 2. 在 Linux/PC 上生成补丁 EC

前置：Python 3.10+，无需第三方包。

```bash
python3 tools/patch_v4.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --out-ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin
```

应看到：

```text
stock EC SHA-256   : cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2
patched EC SHA-256 : 3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e (matches expected)
EC size            : 262144 bytes
rewritten region   : 0x1C704..0x1C823 (288 bytes)
layout             : selector 131 B + pad 103 B + tail 43 B + pad 11 B
diff vs stock      : 282 bytes (0x1C704..0x1C823)
C824 RET           : preserved (0x22)
```

然后运行离线验证（可选但强烈建议）：

```bash
python3 tools/verify_offline.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec out/EC_ITE_EC-V14.6_ageunlock_v4.bin
```

预期最后一行：`ALL V4 CHECKS PASSED`。

> 只在需要保存完整 BIOS 镜像时使用 `--stock-image` / `--out-image`；仅刷 EC 不需要这一步。

## 3. 制作刷写镜像

### 3.1 直接生成完整 ECFLASH_V4.IMG

默认输入放在被忽略的 `local/`：

```text
local/stock/EC_ITE_EC-V14.6_stock.bin
local/stock/image.bin
local/tools/IFUX64.EFI
local/tools/BOOTX64.EFI
local/legacy/*.bin                 # 可选，备用 EC
```

```bash
python3 tools/build_ecflash_img.py
```

- 默认输出 `out/ECFLASH_V4.IMG`（16 MiB FAT16，卷标 `ECFLASH`），可直接作为 Ventoy 启动镜像。
- 需要 `mkfs.vfat`（dosfstools）以及 `mmd`/`mcopy`（mtools）。
- 输入路径可用 `--stock-ec`、`--ifux64`、`--uefi-shell`、`--legacy-dir`、`--out-img` 覆盖；
  `local/legacy/*.bin` 存在时会一并写入 `ECFLASH/` 并出现在镜像内 `README.txt` 中。
- 脚本会校验原厂 EC、生成的补丁 EC 和 `IFUX64.EFI` 的 SHA-256，并从生成后的 FAT 镜像中
  读回所有文件逐字节核对。

### 3.2 手动准备 FAT32 U 盘

FAT32 U 盘或 Ventoy 的 FAT 镜像中至少包含：

```text
EFI/BOOT/BOOTX64.EFI                       ← 自备 UEFI Shell
ECFLASH/
  IFUX64.EFI                               ← 自备官方工具
  EC_ITE_EC-V14.6_stock.bin                ← 原厂 EC（回滚用）
  EC_ITE_EC-V14.6_ageunlock_v4.bin         ← 刚生成的补丁 EC
```

在 UEFI Shell 里执行 `ls` 时确认：

- 两个 EC 文件均为 **262144 字节**；
- `IFUX64.EFI` 为 **94784 字节**。

## 4. 刷写步骤

1. 接好电源适配器，保持电量充足；备份原厂 EC。
2. 如机器启用了 Secure Boot，需临时关闭，以便运行无签名的 `IFUX64.EFI`。
3. 从 U 盘启动进入 UEFI Shell（例如开机启动菜单选择 U 盘/镜像）。
4. 在 Shell 中定位分区和目录，例如：

   ```text
   fs0:
   cd ECFLASH
   ls
   ```

   如果 `fs0:` 没有文件，尝试 `fs1:`、`fs2:` 等。
5. 执行刷写（`0` = 从偏移 0 开始，`1` = 刷完复位）：

   ```text
   IFUX64.efi EC_ITE_EC-V14.6_ageunlock_v4.bin 0 1
   ```

6. 等待工具依次完成写入/校验，直到出现 `Verify OK` 并自动复位。
   **过程中绝不能拔电源、拔 U 盘或强制关机。**

## 5. 回滚原厂 EC

出现异常时（只要能进 UEFI Shell）：

```text
IFUX64.efi EC_ITE_EC-V14.6_stock.bin 0 1
```

如果无法开机或无法进入 Shell，通常需要拆机用 SPI 编程器 restore 原厂 EC 备份。

## 6. 刷后验证

### Linux（测试环境：CachyOS + tccd + `/dev/mem`）

```bash
sudo python3 tools/ec_verify_live.py --log ec-verify-live.txt
```

脚本会依次切到 `high_capacity` / `balanced` / `stationary`，读取并核对：

| 模式 | 期望 `0x07A6` bits | 期望 `0x0522:0x0523` | 期望电压 |
|---|---:|---|---:|
| high_capacity | `0x00` | `88 45` | 17,800 mV |
| balanced | `0x10` | `68 42` | 17,000 mV |
| stationary | `0x20` | `48 3f` | 16,200 mV |

- 该脚本依赖 TUXEDO Control Center 的 DBus 服务 `com.tuxedocomputers.tccd` 以及
  `/dev/mem` 映射基址 `0xfe410000`（可用 `--base` / `--device` 调整）。
- 脚本不写 EC 固件，只切换充电模式并读取寄存器；结束时一定恢复 `high_capacity`。
- 其他 Linux 发行版或 Windows 需要自行用对应的只读 EC 寄存器工具核对。
- 显示 `RESULT: ALL OK` 即三档目标正确。

## 7. 刷后注意事项

- 官方 BIOS 更新会恢复原厂 EC；想保留补丁时不要运行官方 BIOS 更新。
- 完全断电冷启动（同时断适配器和电池排线）是否触发 BIOS SPI 镜像回灌尚未实测；
  若补丁在彻底断电后失效，通常是回灌到原厂行为。不要手动修改 EC 头部 `0x47` 标志位。
- 建议日常使用均衡（17.0 V）或工作站（16.2 V）档；高温、鼓包等异常时立即停用。
