# sheetdiff

**Structural diff for spreadsheets, aligned by primary key.** Reordered rows, renamed columns, and numbers retyped as text are not data changes.

[![CI](https://github.com/AiLunSin/sheetdiff/actions/workflows/ci.yml/badge.svg)](https://github.com/AiLunSin/sheetdiff/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AiLunSin/sheetdiff?display_name=tag&sort=semver)](https://github.com/AiLunSin/sheetdiff/releases)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)](https://github.com/AiLunSin/sheetdiff/blob/main/pyproject.toml)
[![License](https://img.shields.io/github/license/AiLunSin/sheetdiff)](LICENSE)
[![Marketplace](https://img.shields.io/badge/Marketplace-sheetdiff-0366d6?logo=github&logoColor=white)](https://github.com/marketplace/actions/sheetdiff)

```console
$ sheetdiff v1.xlsx v2.xlsx --key "Items:ID" --html diff.html --fail-on structural
sheetdiff  items_v1.xlsx → items_v2.xlsx
──────────────────────────────────────────────────────────────────
[有变更] 道具配置  行 +3 / -2 / ~14   列 +1 / -1 / ~1   单元格 14
    类型漂移 攻击力: number → text
[有变更] 关卡配置  行 +1 / -0 / ~2   列 +0 / -0 / ~0   单元格 2
──────────────────────────────────────────────────────────────────
合计: 2/2 个工作表有变更 · 单元格 16 · 行 +4/-2/~16
```

One engine, three shapes: a CLI, a Python library, and a GitHub Action. Exit codes `0/1/2` make it usable as a CI gate without parsing anything.

> Console and HTML labels are Chinese as of 0.2.0. Exit codes, JSON keys and CLI flags are language-neutral, so scripts can depend on them.

**Contents** · [Why](#why) · [Install](#install) · [Quickstart](#quickstart) · [Rules](#how-a-cell-is-judged) · [Flags](#flags) · [Reports](#reports) · [Batch & config](#batch-runs-and-project-defaults) · [As a library](#as-a-library) · [CI gate](#as-a-ci-gate) · [Performance](#performance) · [Similar projects](#relationship-to-similar-projects) · [Limits](#known-limits) · [Docs](#docs)

---

## Why

**This compares tables, not spreadsheet files.** Between two commits of the same `.xlsx`, three different things usually happen, and lumping them together is why spreadsheet diffs are unreadable:

1. **Data changed.** A price was edited, an item was added, a row was deleted. A business change, and it must be reviewed.
2. **Shape changed.** Someone sorted by name, renamed `Price` to `Unit Cost`, stored `100` as `"100"`, or pasted text that carried full-width characters. Not a business change — but any tool that compares by row/column position reports a wall of red.
3. **Structure changed.** A column was dropped, a required column was added, a primary key became duplicated. These usually need to block a merge rather than be reviewed after the fact.

`sheetdiff` judges the three separately and lets you choose which class is allowed to fail the build.

## Install

```bash
# pinned install (this project is not on PyPI, so there is no `pip install sheetdiff`)
pip install "git+https://github.com/AiLunSin/sheetdiff@v0.4.0"

# or work from a checkout
git clone https://github.com/AiLunSin/sheetdiff && cd sheetdiff && pip install -e .
```

Requires **Python 3.11+**. The only runtime dependency is `openpyxl`. Input: `.xlsx`, `.xlsm`, `.csv` (`.tsv` / `.txt` with delimiter sniffing).

> Why no PyPI: see [docs/releasing.md](docs/releasing.md) §6. In CI prefer the [Action](#as-a-ci-gate) — it installs the code at that tag and needs no package index.

## Quickstart

```bash
# 1. run the bundled demo (there are differences, so exit code is 1)
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID"

# 2. write all four report formats at once
python -m sheetdiff examples/items_v1.xlsx examples/items_v2.xlsx \
  --key "道具配置:ID" --key "关卡配置:ID" \
  --html out/report.html --json out/report.json \
  --xlsx out/report.xlsx --md out/report.md \
  --fail-on structural
```

Exit codes: `0` no difference · `1` differences · `2` usage or read error.

## How a cell is judged

| Situation | Verdict |
| --- | --- |
| Rows reordered | Not reported (aligned by key) |
| Column renamed, data untouched | Reported as a rename, 0 cell differences |
| Full-width `１２３`, trailing spaces, non-breaking spaces | Not reported (NFKC + whitespace folding) |
| `100` ↔ `"100"` | Reported as type drift, not as a value change |
| Numeric difference ≤ `--tolerance` | Not reported |
| Formula changed, result unchanged | Reported as a formula change (`--no-formulas` turns it off) |
| Duplicate primary key | Flagged separately, counts as structural |

Column renames are detected by **value-multiset overlap** (≥94%, same dominant storage kind), not by header similarity alone. That is why `售价` → `价格` is found even though the headers share no characters, while two unrelated boolean columns that both contain only 是/否 are not paired by accident.

## Flags

| Flag | Meaning |
| --- | --- |
| `--key [SHEET:]COL[,COL]` | Primary key, composite keys allowed, repeatable. Without `SHEET:` it applies to every sheet |
| `--ignore-column COL` | Skip a column (timestamps, exporter name, …) |
| `--ignore-sheet SHEET` | Skip a sheet |
| `--tolerance 1e-9` | Numeric comparison tolerance |
| `--case-sensitive` | Case-sensitive text comparison (case-insensitive by default on the CLI) |
| `--strict-types` | Treat text `"1"` and number `1` as different |
| `--min-similarity 0.6` | Row-pairing threshold when there is no key |
| `--header-row N` | 1-based header row; default is the first non-empty row |
| `--max-rows N` | Read at most N data rows per sheet (0 = unlimited) |
| `--no-formulas` | Do not compare formula text |
| `--html/--json/--xlsx/--md PATH` | Write a report; Markdown is the PR-comment shape |
| `--fail-on any\|structural\|none` | Which differences produce a non-zero exit |
| `--config PATH` | Read `.sheetdiff.toml`; explicit flags win over the file |
| `--each BASE_DIR TARGET_DIR` | Pair same-named files in two directories; the report flags then mean output directories |
| `--quiet` | No terminal summary |

Full flag reference, report fields and CI recipes: [docs/usage.md](docs/usage.md).

## Reports

| Format | Read by | Completeness |
| --- | --- | --- |
| Terminal summary | you, right now | one line per sheet plus structural highlights |
| HTML | reviewers, archives | self-contained single file (inline CSS/JS), auto-collapses when large |
| JSON | scripts | complete, carries `schema_version` |
| XLSX | business reviewers | five sheets: overview / cell changes / rows added / rows removed / structural |
| Markdown | PR comments, issues | truncated: 50 cells and 20 structural entries per sheet, with totals in the note |

All four file outputs can be requested at once. A write failure (unwritable directory, full disk) is an error, exit code `2`.

## Batch runs and project defaults

Diff a whole directory and keep the rules in a file:

```bash
sheetdiff --each config/v1 config/v2 --config .sheetdiff.toml \
  --html out/html --md out/md --fail-on structural
```

`--each` pairs by file name and numbers the reports (`01-items.html`) so a batch cannot overwrite itself. A file with no counterpart is listed and fails the run with exit code `2` — never silently skipped.

```toml
# .sheetdiff.toml — top-level scalars are the default for every sheet
fail_on = "structural"
ignore_columns = ["更新时间", "导出人"]

[[sheet]]
name = "Items"
key = ["ID"]
```

Priority is explicit flags > `[[sheet]]` > top-level scalars > built-in defaults. Unknown keys are errors with a spelling suggestion, not silent no-ops — a typo in a gate is invisible until a bad table gets through.

## As a library

The CLI is a thin shell over the engine:

```python
from sheetdiff import diff_files

result = diff_files("v1.xlsx", "v2.xlsx", keys={"道具表": ["ID"]}, case_sensitive=False)

if result.structural:
    raise SystemExit("config schema changed - needs a human")

for sheet in result.sheets:
    for cell in sheet.cells:
        print(sheet.name, cell.row_key, cell.column, cell.before, "->", cell.after)
```

`result.to_dict()` is the stable structure (it carries `schema_version`) — safe to store or feed downstream. `match_columns` / `align_rows` / `diff_sheets` are separately importable if you need one piece: see [docs/design.md](docs/design.md).

## As a CI gate

```yaml
- uses: AiLunSin/sheetdiff@v0.4.0
  with:
    base: config/base.xlsx
    target: config/pr.xlsx
    key: |
      道具表:ID
      关卡表:ID
    ignore-column: 更新时间
    fail-on: structural
```

Or call the CLI directly:

```yaml
- run: pip install -e .
- run: |
    sheetdiff config/base.xlsx config/pr.xlsx \
      --key "道具表:ID" --ignore-column 更新时间 \
      --html config-diff.html --fail-on structural
```

`--fail-on structural` only blocks on column add/remove/rename, row add/remove, type drift and duplicate keys. Plain value edits are reported but do not fail the job.

## Performance

`bench/run.py` generates 10k / 50k / 100k rows × 30 columns and exercises both alignment paths. Measured on a local SSD (`bench/results.csv`):

| Size | `.xlsx` per pair | Peak RSS | `.csv` per pair |
| --- | --- | --- | --- |
| 10k rows | 4.8 s | 26 MB | — |
| 50k rows | 23.3 s | 123 MB | — |
| 100k rows | 44.4 s (load 39.0 / diff 5.4) | 245 MB | 9.8 s |

Loading dominates; comparison itself is linear — `O(n)` with a key, and without one it goes "exact signature → single-column bucketing → in-bucket scoring → residual under a cost budget", correctly pairing 29908/30000 rows on a 100k-row table with 30% of rows edited. Memory is about **34 B/cell** (~97 MB for a 3M-cell file, single side), with no pandas dependency.

## Relationship to similar projects

This space already has mature implementations and the overlap is real. Listed honestly:

| Project | Shape | Relation to this one |
| --- | --- | --- |
| [Excel2TextDiff](https://github.com/focus-creative-games/Excel2TextDiff) | xlsx → text, handed to git diff | Text-level diff, not key-aligned; this one aligns by key |
| [diffxl](https://pypi.org/project/diffxl/) | Python CLI, UID alignment, HTML/XLSX reports | Substantial overlap |
| [rowcompare](https://www.npmjs.com/package/rowcompare) | npm, key/composite key + exit codes | Substantial overlap, JS ecosystem |
| [datacompy](https://pypi.org/project/datacompy/) | pandas DataFrame comparison | DataFrame-first; this one is file-first with CJK noise handling |
| [daff](https://pypi.org/project/daff/) | Table diff library | Generic diff algorithm; this one is shaped around config tables and handoffs |
| [xlCompare](https://xlcompare.com/) | Commercial desktop tool, composite keys | Commercial GUI; this one is built for pipelines |
| [ExcelCompare](https://github.com/na-ka-na/ExcelCompare) | Java CLI, positional | Positional comparison; unmaintained |

No exclusivity is claimed. The bet is on three engineering details:

1. **CJK spreadsheet noise is handled thoroughly** — full-width forms, thousands separators, numbers-as-text, whitespace — and covered by unit tests.
2. **Severity is part of the interface**, not just prose in a report: value / type / structure differences map onto exit codes.
3. **Engine and CLI are separate**, so it can be embedded into an existing pipeline instead of being another app someone has to open.

If you only need to eyeball two files occasionally, a desktop GUI will serve you better.

## Layout

```text
sheetdiff/
  normalize.py  value normalization and comparison rules (NFKC, tolerance, types)
  loader.py     .xlsx / .csv -> Book/Sheet
  align.py      column matching + row alignment
  diff.py       orchestration, result model, JSON serialization
  report.py     HTML / JSON / XLSX / Markdown rendering
  config.py     .sheetdiff.toml parsing and option layering
  batch.py      directory pairing for --each
  api.py        diff_files() convenience entry point
  cli.py        command line and exit codes
bench/          10k / 50k / 100k-row benchmarks and recorded results
action.yml      GitHub Action wrapper
```

## Known limits

- A sheet is read as "one header row + a rectangular data block"; merged cells take the top-left value.
- Without a key, rows are paired by content bucketing: near-unique columns behave almost like a key, but a wholesale rewrite or a skewed distribution degrades to added/removed rather than "everything modified". Pass `--key` for anything large.
- CSV cells are compared as text: no type inference, so `--tolerance` has no effect on CSV input.
- Legacy `.xls` is not supported — save as `.xlsx` first (or `libreoffice --headless --convert-to xlsx`).
- No three-way merge.

## Docs

| Document | Contents | Reader |
| --- | --- | --- |
| [docs/usage.md](docs/usage.md) | every flag, exit codes, the five outputs, JSON fields, CI recipes, FAQ | users |
| [docs/design.md](docs/design.md) | normalization rules, three-stage column matching, three alignment paths, complexity | anyone changing the algorithm |
| [docs/api-contract.md](docs/api-contract.md) | frozen library signatures, JSON `schema_version`, CLI semantics | integrators |
| [docs/releasing.md](docs/releasing.md) | release pipeline, tag policy, failure playbook, why no PyPI | maintainers |
| [docs/strategy.md](docs/strategy.md) | why this is an open-source project and not a product | anyone curious about positioning |
| [docs/workstreams.md](docs/workstreams.md) | file ownership and task cards for the parallel build (historical) | retrospective readers |

## Development

```bash
python -m pip install -e ".[dev]"
pre-commit install --install-hooks        # optional: ruff / mypy on commit

ruff check . && ruff format --check . && mypy sheetdiff
python -m unittest discover -s tests -v   # 128 tests
coverage run -m unittest discover -s tests && coverage report   # threshold 88%
```

Read [CONTRIBUTING.md](CONTRIBUTING.md) before sending a patch. Notes on changing a verdict rule live in [design.md](docs/design.md) §11.

## License

Apache-2.0 — see [LICENSE](LICENSE).
