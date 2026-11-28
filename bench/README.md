# bench —— 引擎基准

只在 `align.py` / `loader.py` 改动时跑。目标是两个数字：**能不能在 10 万行上跑完**，以及**峰值内存多少**。

## 跑法

```bash
# CI 默认：2000 行，两个路径，约 20 秒
python bench/run.py

# 完整基线（本机 SSD 约 8 分钟，主要花在 openpyxl 生成 10 万行 xlsx 上）
python bench/run.py --rows 10000,50000,100000

# 只看时间，不测内存（tracemalloc 会让解释器慢 2–4 倍，所以时间与内存分开测）
python bench/run.py --rows 100000 --no-mem

# 用 CSV 排除 openpyxl 的影响，只看引擎
python bench/run.py --rows 100000 --format csv

# 当成 CI 门禁：任一用例超过 30 秒则退出码 1
python bench/run.py --rows 100000 --budget 30
```

常用参数：

| 参数 | 说明 |
| --- | --- |
| `--rows` | 行数，逗号分隔；默认 `2000` |
| `--cols` | 列数，上限 30 |
| `--format` | `xlsx` / `csv` / `xlsx,csv` |
| `--cases` | `both`（默认）/ `key` / `nokey` |
| `--edit` / `--add` / `--remove` | 目标表相对基准表的改动比例，默认 2% / 1% / 1% |
| `--shuffle` | 打乱目标表行序 |
| `--no-mem` | 跳过 tracemalloc 峰值测量 |
| `--keep` | 保留生成的表格（默认删掉，`bench/data/` 已 gitignore） |
| `--csv` | 结果 CSV 路径，默认 `bench/results.csv` |
| `--budget` | 总耗时上限（秒），超了退出码 1 |

## 测的两个路径

- `key`：`DiffOptions(keys={"*": ["ID"]})`，有主键的常规路径。
- `nokey`：不传主键，走内容对齐。分桶算法的质量与性能都看这条。

`key` 用 `"*"` 而不是工作表名，因为 CSV 的工作表名取自文件名。

## 输出

每个用例一行，末尾一张汇总表，另外写一份 CSV（`load_s` / `diff_s` / `total_s` / `peak_mb` / 单元格数 / 增删改行数），方便对比改动前后。

`peak_mb` 是 `load_book` + `diff_books` 的 `tracemalloc` 峰值，不含生成表格的开销。

`results.csv` 是 2026-11-28 的一轮参考基线（1 万 / 5 万 / 10 万行 × 30 列，两条路径，另加两组 10 万行 CSV）。
`load_s` 是**一对**文件（基准 + 目标）合计，单文件约为一半。

注意 `diff_s` 会随机波动 ±20%：并行会话抢 CPU 时同一份数据能测出 5.4s 和 7.6s。对比只看同一轮里的前后关系，别拿单次绝对值卡阈值。


## 注意

- 生成 10 万行 × 30 列 xlsx 约 45 秒，是脚本自己的开销，不计入测量。
- 并行跑别的会话会抢 CPU，绝对耗时会失真；对比只看同一台机器跑出的前后两组数。
- 回归基线在每次发版前重跑一次，数字记进 `CHANGELOG.md`。
