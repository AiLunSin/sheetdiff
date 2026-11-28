# Changelog

## 0.2.0 — 2026-11-28

### Changed

- 包名与命令名 `xdiff` → `sheetdiff`。PyPI 上 `xdiff` 已被 2017 年的同名 CLI 占用，
  `pip install xdiff` 会装到不相干的包，无法作为项目名分发。
- 项目定位从「产品」改为「开源组件」：库 + CLI + GitHub Action，不设付费层。
  决策依据见 [docs/strategy.md](docs/strategy.md)。

### Added

- `sheetdiff.diff_files()`：库入口，不必 shell out 就能做完整比对。
- `action.yml`：GitHub Action 封装，输入走环境变量，输出 `changed`。
- `LICENSE`（Apache-2.0 全文）。
- CI：三平台 × Python 3.9/3.12/3.13 跑单测，外加一个 demo 端到端作业（断言退出码 0/1）。
- README 增加「与同类项目的关系」，如实列出功能重叠的 `diffxl`、`rowcompare`、`Excel2TextDiff` 等。

### Fixed

- HTML 页脚版本号原先硬编码为 `v0.1`，改为读取包版本。

## 0.1.0 — 2026-11-28

首个可用版本：

- 主键 / 复合键行对齐，行序变化不计为变更
- 列改名识别（表头相似度 + 值多重集重合度）
- 类型漂移检测（数字 ↔ 文本）
- NFKC 归一化、空白折叠、数字容差
- 行/单元格/结构三级差异模型
- HTML（自包含）、JSON（带 `schema_version`）、XLSX 三种报告
- CLI 退出码 `0/1/2`，支持 `--fail-on any|structural|none`
- 17 个单元测试
