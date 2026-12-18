# 验证记录

## 1. 离线验证

工具：`tools/verify_offline.py`，内置针对该例程的 8051 子集解释器。
它精确解码本补丁用到的指令（包括 `0xB4 = CJNE A,#imm,rel` 与
`0xB5 = CJNE A,direct,rel` 的区别），同时记录每次 XRAM 读取地址。

运行方式：

```bash
# 不需要任何固件：只验证新代码区域（CI 使用这一模式）
python3 tools/verify_offline.py

# 提供用户自备的原厂 EC 和生成的补丁 EC：完整验证
python3 tools/verify_offline.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec /path/to/EC_ITE_EC-V14.6_ageunlock_v4.bin

# 额外核对 24 MiB BIOS 镜像中的 EC 切片与补丁镜像哈希
python3 tools/verify_offline.py \
  --stock /path/to/EC_ITE_EC-V14.6_stock.bin \
  --ec /path/to/EC_ITE_EC-V14.6_ageunlock_v4.bin \
  --image /path/to/image-ageunlock-v4.bin \
  --log docs/logs/v4-offline.txt
```

完整输出见 [logs/v4-offline.txt](logs/v4-offline.txt)，摘要：

- 补丁 EC：262144 字节，SHA-256
  `3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e`。
- 与原厂 EC 差异：**282 字节**，范围 `0x1C704–0x1C823`。
- 改写区域：288 字节（选择器 131 + 填充 103 + 尾段 43 + 填充 11）。
- `0xC824` 的 `RET` 保留；生成区域不含 `0xB5`。
- 完整镜像中的 EC 切片与独立 EC 逐字节一致；参考镜像哈希匹配
  `6ea870c0b76820b8bd326cda5e7473f2b91cac5b252c0d8b3093bc97bb72ade3`。

测试矩阵覆盖：

1. 最大容量模式循环降额：
   `0/149→0, 150/249→50, 250/349→100, 350/449→150, 450/549→200, ≥550→250 mV/节`，
   包含 `65535`。
2. 当前循环 3 次下三档及非法模式：`0x00/0x30→17800`、`0x10→17000`、`0x20→16200 mV`。
3. 模式 × 循环交互（`0..600`）：取较大者、不叠加；均衡在 ≥550 次时变为 16,800 mV，
   工作站在所有循环值恒为 16,200 mV。
4. 哨兵 `0xFF` 映射固定 1,600 mV（4S），普通档按 `step × cells` 缩放。
5. 全程不读取 `0x0A51`、`0x09C9`、`0x09CA`（电池年龄/累计老化计数）。
6. 目标寄存器 `0x0522/0x0523` 写入为小端；普通档读取 `0x0A46` 串数。
7. 完整模式（提供原厂 EC 时）：原厂前缀基础电压复制、<500 mV 保护路径
   （400 mV 基础 → 400 mV 目标）均正常。

结果：`ALL V4 CHECKS PASSED`。

## 2. 实机验证（2026-12-18 23:39）

实机刷入补丁后，通过原测试脚本读取 EC 寄存器并切换 TCCD 充电模式。
原始输出保存于 [logs/v4-live-2026-12-18.txt](logs/v4-live-2026-12-18.txt)。

> 日志首行仍写着 `EC v3 live verification`，因为当时脚本文件名为
> `ec_verify_v3.py`；该次验证的是修正后的补丁版本。仓库中已重命名为
> `tools/ec_verify_live.py`。

当时状态：基础电压 17,800 mV，循环次数 3，电池年龄 `0x036C/0x039D = 26`。

| 模式 | TCCD profile | `0x07A6` | 目标原始字节 `0x0522:0x0523` | 目标电压 | 结果 |
|---|---|---:|---|---:|---|
| 最大容量 | high_capacity | `0x00` | `88 45`（`0x4588`） | 17,800 mV | OK |
| 均衡 | balanced | `0x10` | `68 42`（`0x4268`） | 17,000 mV | OK |
| 工作站 | stationary | `0x20` | `48 3f`（`0x3F48`） | 16,200 mV | OK |

验证结束后已恢复 `high_capacity`（`0x07A6=0x00`，目标 17,800 mV）。
最终结果：`RESULT: ALL OK`。

## 3. 参考哈希

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| 原厂 EC | 262144 B | `cb4d245b2ac0ef423dfd1a9d877e46842f2c1733dd877898fb7e1081c8fca8e2` |
| 补丁输出 EC（基于 EC-V14.6） | 262144 B | `3a627ae099215b48c7b48526e6839dff33774a8f9e5e246d74b2fa9174505b0e` |
| 原厂参考 BIOS 镜像 | 24117248 B | `3cc510c265e1fbad76ede371b7ac846db304bd7cd9ca5168cdc7232b8a7f41c6` |
| 参考补丁 BIOS 镜像 | 24117248 B | `6ea870c0b76820b8bd326cda5e7473f2b91cac5b252c0d8b3093bc97bb72ade3` |
| 外部 `IFUX64.EFI` | 94784 B | `b013ddd898061a96bd10c8faffeb0b54300e5be4dcd933728b8a927b759f362d` |

BIOS 镜像哈希只在“原厂镜像与参考镜像完全一致”时成立；如果 BIOS 其他区域不同，
只需确认镜像中的 EC 切片与独立 EC 一致。

## 4. 仍未验证的内容

- 本补丁下三种模式的完整充放电曲线、温升和长期电池健康影响。
- 同时断开适配器和电池排线后的完全断电冷启动是否触发 SPI 镜像回灌。
- 其他机型、其他 EC 版本、非 4S 电池。
- 其他 Linux 发行版 / Windows 下的实机验证脚本适配。
