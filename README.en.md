# sheetdiff

**Diff two spreadsheets by primary key.** Reordered rows, renamed columns, and numbers that were retyped as text are not data changes.

`sheetdiff` is a CLI, a Python library, and a GitHub Action. It answers one question — *what actually changed between these two versions of a table* — and answers it in a form a reviewer can read and a pipeline can gate on.

```bash
sheetdiff v1.xlsx v2.xlsx --key "Items:ID" --html diff.html --fail-on structural
```

Real output from the bundled demo (`examples/items_v1.xlsx` → `examples/items_v2.xlsx`):

```
sheetdiff  items_v1.xlsx → items_v2.xlsx
──────────────────────────────────────────────────────────────────
[有变更] 道具配置  行 +3 / -2 / ~14   列 +1 / -1 / ~1   单元格 14
    类型漂移 攻击力: number → text
[有变更] 关卡配置  行 +1 / -0 / ~2   列 +0 / -0 / ~0   单元格 2
──────────────────────────────────────────────────────────────────
合计: 2/2 个工作表有变更 · 单元格 16 · 行 +4/-2/~16
```

> Console and HTML labels are Chinese as of 0.2.0. Exit codes, JSON keys and the CLI flags are language-neutral, so scripts can depend on them.

## What it is for

**This compares tables, not spreadsheet files.** Between two commits of the same `.xlsx`, three different things usually happen, and lumping them together is why spreadsheet diffs are unreadable:

1. **Data changed.** A price was edited, an item was added, a row was deleted. This is a business change and must be reviewed.
2. **Shape changed.** Someone sorted by name, renamed `Price` to `Unit Cost`, stored `100` as `"100"`, or pasted text that carried full-width characters. None of this is a business change, but any tool that compares by row/column position reports a wall of red.
3. **Structure changed.** A column was dropped, a required column was added, a primary key became duplicated. These usually need to block a merge rather than be reviewed after the fact.

`sheetdiff` judges the three separately and lets you choose which class is allowed to fail the build.

## Install

```bash
# as a library, or for the CLI
pip install "git+https://github.com/AiLunSin/sheetdiff@v0.3.0"

# when you want to change the code
git clone https://github.com/AiLunSin/sheetdiff && cd sheetdiff && pip install -e .

python -m sheetdiff a.xlsx b.xlsx --key "Sheet1:ID"
```

Requires Python 3.11+. The only runtime dependency is `openpyxl`. Input: `.xlsx`, `.xlsm`, `.csv` (also `.tsv` / `.txt`, delimiter sniffed).

> **Not published to PyPI**, so there is no `pip install sheetdiff`. The reasoning is in
> [docs/releasing.md](docs/releasing.md) §6. In CI you are better off with the Action below — it installs the code at that tag and needs no package index.

## Usage

```bash
sheetdiff base.xlsx target.xlsx \
  --key "Items:ID" \
  --key "Levels:ID" \
  --ignore-column 更新时间 \
  --html diff.html --json diff.json --xlsx diff.xlsx --md diff.md \
  --fail-on structural
```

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
| `--config PATH` | Read `.sheetdiff.toml`; explicit flags win over the file |
| `--each BASE_DIR TARGET_DIR` | Pair same-named files in two directories; `--html/--json/--xlsx/--md` then mean output directories |
| `--html/--json/--xlsx/--md PATH` | Write a report; Markdown is the PR-comment shape |
| `--fail-on any\|structural\|none` | Which differences produce a non-zero exit |
| `--quiet` | No terminal summary |

Exit codes: `0` no difference · `1` difference (per `--fail-on`) · `2` usage, read, config or report-writing error.

Full flag reference, report formats, CI recipes and the FAQ live in [docs/usage.md](docs/usage.md).

### Project defaults and batch runs

Eight flags repeated on every invocation is how a CI config drifts out of sync with the repo, so the settings can also live in a file:

```toml
# .sheetdiff.toml
fail_on = "structural"
ignore_columns = ["更新时间"]

[[sheet]]
name = "Items"
key = ["ID"]
```

```bash
sheetdiff base.xlsx target.xlsx --config .sheetdiff.toml

# or a whole directory: items.xlsx <-> items.xlsx, reports become 01-items.html
sheetdiff --each config/base/ config/pr/ --config .sheetdiff.toml --html out/
```

Priority is explicit flags > `[[sheet]]` > top-level scalars > built-in defaults. Unknown keys are errors with a spelling suggestion, not silent no-ops — a typo in a gate is invisible until a bad table gets through. A file with no counterpart in a batch run is reported and fails the run rather than being skipped.

## As a library

The CLI is a thin shell over the engine; embedding it avoids shelling out:

```python
from sheetdiff import diff_files

result = diff_files("v1.xlsx", "v2.xlsx", keys={"道具表": ["ID"]}, case_sensitive=False)

if result.structural:
    raise SystemExit("config schema changed - needs a human")

for sheet in result.sheets:
    for cell in sheet.cells:
        print(sheet.name, cell.row_key, cell.column, cell.before, "->", cell.after)
```

`result.to_dict()` is the stable structure (it carries `schema_version`) — safe to store or feed downstream. Column matching, row alignment and value comparison are separately importable if you need to reuse a piece: see [docs/design.md](docs/design.md).

## As a CI gate

```yaml
- uses: AiLunSin/sheetdiff@main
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

`--fail-on structural` only blocks on column add/remove/rename/reorder, row add/remove, type drift and duplicate keys. Plain value edits are reported in the HTML/JSON report but do not fail the job.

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

Column renames are detected by **value-multiset overlap** (≥94%, same dominant storage kind), not by header similarity alone. That is why `售价` → `价格` is found even though the headers share no characters, while two unrelated boolean columns that both contain only 是/否 are not paired up by accident.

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

```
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
action.yml      GitHub Action wrapper
```

## Known limits

- A sheet is read as "one header row + a rectangular data block"; merged cells take the top-left value.
- Without a key, if the unpaired rows on both sides form more than 400,000 candidate pairs, fuzzy pairing is skipped and those rows are reported as added/removed. Pass `--key` for anything large.
- CSV cells are compared as text: no type inference, so `--tolerance` has no effect on CSV input.
- Legacy `.xls` is not supported — save as `.xlsx` first (or `libreoffice --headless --convert-to xlsx`).
- No three-way merge (`sheetmeld` covers that).
- Row reordering is only reported when both sides have the same row set; with added or removed rows the reorder flag stays off.

## Development

```bash
python -m unittest discover -s tests -v
python examples/make_demo.py
```

Contributions: see [CONTRIBUTING.md](CONTRIBUTING.md). Design rationale and thresholds: [docs/design.md](docs/design.md).

## License

Apache-2.0
