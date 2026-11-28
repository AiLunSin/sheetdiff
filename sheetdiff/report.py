"""Report rendering: human HTML, PR Markdown, machine JSON, and a reviewable XLSX.

Nothing here knows about the command line: every renderer takes a
:class:`~sheetdiff.diff.DiffResult` and returns text (or writes a file).

Size policy for HTML
--------------------
A diff report is often attached to a CI run, so the file has to stay small
enough to open and upload. Three limits apply, in order:

1. per sheet, at most ``_HTML_CELL_LIMIT`` cell rows and ``_HTML_ROW_LIMIT``
   added/removed rows are rendered;
2. across the whole document, ``_HTML_CELLS_TOTAL`` / ``_HTML_ROWS_TOTAL``
   cap the total, so ten changed sheets cannot multiply the size;
3. if the assembled page still exceeds ``_HTML_SIZE_CAP`` bytes (pathological
   long values), it is re-rendered once with proportionally tighter budgets.

Every truncation is stated in the page itself -- a sheet header pill, a banner
above the table, and the footer -- because "no more differences" and "not
rendered here" must never look the same.
"""

from __future__ import annotations

import html
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ._version import __version__
from .diff import KIND_LABELS, DiffResult, SheetDiff, jsonable

# --- HTML limits -----------------------------------------------------------
_HTML_CELL_LIMIT = 3000
_HTML_ROW_LIMIT = 300
_HTML_CELLS_TOTAL = 9000
_HTML_ROWS_TOTAL = 1500
_HTML_SIZE_CAP = 2_000_000

# --- Markdown limits (PR comments are read, not paged) ---------------------
_MD_CELL_LIMIT = 50
_MD_STRUCT_LIMIT = 20
_MD_VALUE_LIMIT = 80

_SIZE_TOKEN = "<!--sheetdiff:bytes-->"

_CSS = """
:root{
  --bg:#ffffff; --fg:#16181d; --muted:#6b7280; --line:#e5e7eb; --panel:#fafbfc;
  --add:#0f7b3f; --add-bg:#e9f8ef; --del:#b42318; --del-bg:#fdecea;
  --mod:#9a5b00; --mod-bg:#fff5e6; --accent:#3b5bdb; --accent-soft:#eef1ff;
}
@media (prefers-color-scheme: dark){
  :root{ --bg:#121316; --fg:#e9ebee; --muted:#9aa0a6; --line:#2a2d33; --panel:#181a1e;
    --add:#6ee7a8; --add-bg:#10281b; --del:#ff9b92; --del-bg:#2c1614;
    --mod:#ffcf8a; --mod-bg:#2c2213; --accent:#8aa4ff; --accent-soft:#1b2033; }
}
*{box-sizing:border-box}
body{margin:0;padding:48px 24px 96px;background:var(--bg);color:var(--fg);
  font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto}
.kicker{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);font-weight:600}
h1{font-size:28px;line-height:1.25;margin:10px 0 14px;font-weight:680;letter-spacing:-.01em}
.paths{font-size:13px;color:var(--muted);word-break:break-all}
.paths code{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:2px 7px;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;color:var(--fg)}
.verdict{display:inline-flex;align-items:center;gap:8px;margin-top:18px;padding:7px 14px;border-radius:999px;
  font-weight:600;font-size:13px}
.verdict.ok{background:var(--add-bg);color:var(--add)}
.verdict.bad{background:var(--del-bg);color:var(--del)}
.dot{width:7px;height:7px;border-radius:50%;background:currentColor}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(158px,1fr));gap:12px;margin:28px 0 8px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.card .label{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);font-weight:600}
.card .value{font-size:24px;font-weight:680;margin-top:6px;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.card .value small{font-size:13px;font-weight:500;color:var(--muted)}
.sheet{border:1px solid var(--line);border-radius:14px;margin-top:22px;overflow:hidden;background:var(--bg)}
.sheet > header{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:16px 20px;
  background:var(--panel);border-bottom:1px solid var(--line)}
.sheet h2{font-size:15px;margin:0;font-weight:650}
.pill{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;letter-spacing:.04em}
.pill.modified{background:var(--mod-bg);color:var(--mod)}
.pill.added{background:var(--add-bg);color:var(--add)}
.pill.removed{background:var(--del-bg);color:var(--del)}
.pill.unchanged{background:var(--panel);color:var(--muted);border:1px solid var(--line)}
.pill.truncated{background:var(--mod-bg);color:var(--mod);border:1px solid color-mix(in srgb,var(--mod) 30%,var(--line))}
.metrics{margin-left:auto;display:flex;gap:16px;font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.metrics b{color:var(--fg);font-weight:650}
.body{padding:8px 20px 22px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 4px}
.chip{font-size:12px;padding:4px 10px;border-radius:8px;background:var(--panel);border:1px solid var(--line)}
.chip.add{color:var(--add);border-color:color-mix(in srgb,var(--add) 30%,var(--line))}
.chip.del{color:var(--del);border-color:color-mix(in srgb,var(--del) 30%,var(--line))}
.chip.mod{color:var(--mod);border-color:color-mix(in srgb,var(--mod) 30%,var(--line))}
.section-title{font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:22px 0 10px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th{text-align:left;font-weight:600;color:var(--muted);font-size:11px;letter-spacing:.05em;text-transform:uppercase;
  padding:8px 10px;border-bottom:1px solid var(--line);background:var(--bg);position:sticky;top:0}
td{padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top;
  font-variant-numeric:tabular-nums;word-break:break-word}
tr:last-child td{border-bottom:none}
td.num{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px}
.before{color:var(--del);background:var(--del-bg);border-radius:4px;padding:1px 5px;text-decoration:line-through;
  text-decoration-thickness:1px;text-decoration-color:color-mix(in srgb,var(--del) 45%,transparent)}
.after{color:var(--add);background:var(--add-bg);border-radius:4px;padding:1px 5px}
.empty{color:var(--muted);font-style:italic;padding:10px 0}
details{margin-top:10px}
summary{cursor:pointer;color:var(--accent);font-size:12.5px;font-weight:600;padding:6px 0;user-select:none}
.note{font-size:12px;color:var(--muted);margin-top:10px}
.truncate{display:flex;gap:8px;align-items:flex-start;margin:14px 0 6px;padding:9px 12px;border-radius:8px;
  background:var(--mod-bg);color:var(--mod);font-size:12.5px;line-height:1.55;
  border:1px solid color-mix(in srgb,var(--mod) 28%,var(--line))}
footer{margin-top:40px;padding-top:18px;border-top:1px solid var(--line);font-size:12px;color:var(--muted);
  display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
.search{width:100%;max-width:320px;padding:8px 12px;border-radius:8px;border:1px solid var(--line);
  background:var(--panel);color:var(--fg);font-size:13px;margin-bottom:12px;outline:none}
.search:focus{border-color:var(--accent)}
@media print{body{padding:0}.search{display:none}details{display:block}}
"""

# One filter box per sheet, scoped to that sheet's table: the previous version
# reused id="filter" for every sheet, so filtering silently worked on the first
# table only.
_JS = """
(function(){
  document.querySelectorAll('input.search').forEach(function(input){
    input.addEventListener('input', function(){
      var q = this.value.trim().toLowerCase();
      var scope = this.closest('.sheet') || document;
      scope.querySelectorAll('[data-row]').forEach(function(tr){
        tr.style.display = (!q || tr.textContent.toLowerCase().indexOf(q) >= 0) ? '' : 'none';
      });
    });
  });
})();
"""


def _esc(value: Any) -> str:
    if value is None:
        return '<span class="empty">空</span>'
    return html.escape(str(value))


def _short(value: Any, limit: int = 120) -> str:
    text = "" if value is None else str(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return _esc(text)


def _status_label(status: str) -> str:
    return {"modified": "有变更", "added": "新增工作表", "removed": "删除工作表", "unchanged": "无变更"}.get(
        status, status
    )


def _kind_label(kind: str) -> str:
    return {"type": "值/类型", "formula": "公式"}.get(kind, "值")


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _HtmlLimits:
    """How much of the diff one HTML document is allowed to render."""

    cells_per_sheet: int = _HTML_CELL_LIMIT
    cells_total: int = _HTML_CELLS_TOTAL
    rows_per_sheet: int = _HTML_ROW_LIMIT
    rows_total: int = _HTML_ROWS_TOTAL

    def scaled(self, factor: float) -> _HtmlLimits:
        factor = min(1.0, max(0.02, factor))
        return _HtmlLimits(
            cells_per_sheet=max(40, int(self.cells_per_sheet * factor)),
            cells_total=max(40, int(self.cells_total * factor)),
            rows_per_sheet=max(20, int(self.rows_per_sheet * factor)),
            rows_total=max(20, int(self.rows_total * factor)),
        )


class _Budget:
    """Shared allowance for one document; every sheet draws from it."""

    def __init__(self, limits: _HtmlLimits) -> None:
        self.limits = limits
        self._cells_left = limits.cells_total
        self._rows_left = limits.rows_total
        self.cells_shown = 0
        self.rows_shown = 0

    def take_cells(self, wanted: int) -> int:
        allowance = max(0, min(wanted, self.limits.cells_per_sheet, self._cells_left))
        self._cells_left -= allowance
        self.cells_shown += allowance
        return allowance

    def take_rows(self, wanted: int) -> int:
        allowance = max(0, min(wanted, self.limits.rows_per_sheet, self._rows_left))
        self._rows_left -= allowance
        self.rows_shown += allowance
        return allowance


def render_html(result: DiffResult, title: str | None = None) -> str:
    """Render a self-contained HTML report, shrinking it if it grows too large."""
    limits = _HtmlLimits()
    content = _render_html(result, title, limits)
    # Two attempts is enough: the first scale-down is proportional to the
    # overshoot, and per-cell text is already capped at 120 characters.
    for _ in range(2):
        size = len(content.encode("utf-8"))
        if size <= _HTML_SIZE_CAP:
            break
        limits = limits.scaled(_HTML_SIZE_CAP / size)
        content = _render_html(result, title, limits, capped=True)
    return content


def _render_html(result: DiffResult, title: str | None, limits: _HtmlLimits, capped: bool = False) -> str:
    summary = result.summary()
    heading = title or os.path.basename(result.target_path) or "差异报告"

    cards = "".join(
        [
            _card("工作表", f"{summary['sheets_changed']}<small> / {summary['sheets']} 有变更</small>"),
            _card(
                "行",
                f"+{summary['rows_added']} <small>-{summary['rows_removed']} ~{summary['rows_modified']}</small>",
            ),
            _card("单元格", str(summary["cells_changed"])),
            _card(
                "结构", f"{summary['columns_added']}<small> 增列 / {summary['columns_removed']} 删列</small>"
            ),
            _card("类型漂移", str(summary["type_drifts"])),
            _card("主键异常", str(summary["duplicate_keys"])),
        ]
    )

    verdict_class = "bad" if result.changed else "ok"
    verdict_text = "检测到差异" if result.changed else "两份文件一致"
    if result.changed and result.structural:
        verdict_text = "检测到差异（含结构/行级变更）"

    budget = _Budget(limits)
    sheet_blocks = "".join(_render_sheet(sheet, budget) for sheet in result.sheets)

    cells_total = summary["cells_changed"]
    if not cells_total:
        budget_note = "无单元格变更"
    elif budget.cells_shown < cells_total:
        budget_note = f"单元格变更渲染 {budget.cells_shown:,} / {cells_total:,} 条 · 完整清单见 JSON / XLSX"
    else:
        budget_note = f"单元格变更全部渲染（{budget.cells_shown:,} 条）"
    if capped:
        budget_note += " · 已按体积上限自动缩减"

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(heading)} · sheetdiff</title>
<style>{_CSS}</style>
</head>
<body>
<div class="wrap">
  <div class="kicker">sheetdiff · key-aligned spreadsheet diff</div>
  <h1>{_esc(heading)}</h1>
  <div class="paths"><code>{_esc(result.base_path)}</code> &nbsp;→&nbsp; <code>{_esc(result.target_path)}</code></div>
  <div class="verdict {verdict_class}"><span class="dot"></span>{verdict_text}</div>

  <section class="cards">{cards}</section>
  {sheet_blocks}
  <footer>
    <span>生成于 {_esc(result.generated_at.isoformat(timespec="seconds"))}</span>
    <span>{_esc(budget_note)} · 页面约 {_SIZE_TOKEN}</span>
    <span>sheetdiff v{_esc(__version__)} · 主键对齐 · NFKC 归一化 · 容差 {_esc(result.tolerance)}</span>
  </footer>
</div>
<script>{_JS}</script>
</body>
</html>
"""
    size_kb = len(page.encode("utf-8")) / 1024
    return page.replace(_SIZE_TOKEN, f"{size_kb:.0f} KB")


def _card(label: str, value_html: str) -> str:
    return (
        f'<div class="card"><div class="label">{_esc(label)}</div><div class="value">{value_html}</div></div>'
    )


def _render_sheet(sheet: SheetDiff, budget: _Budget) -> str:
    cells_html, cells_shown, cells_total = _render_cells(sheet, budget)

    chips: list[str] = []
    for name in sheet.columns_added:
        chips.append(f'<span class="chip add">+ 列 {_esc(name)}</span>')
    for name in sheet.columns_removed:
        chips.append(f'<span class="chip del">− 列 {_esc(name)}</span>')
    for old, new in sheet.columns_renamed:
        chips.append(f'<span class="chip mod">列改名 {_esc(old)} → {_esc(new)}</span>')
    if sheet.columns_moved:
        chips.append('<span class="chip mod">列顺序调整</span>')
    if sheet.rows_reordered:
        chips.append('<span class="chip">行顺序调整（不影响数据）</span>')
    for key, left, right in sheet.duplicate_keys[:20]:
        chips.append(f'<span class="chip del">主键重复 {_esc(key)}（{left}/{right}）</span>')
    for column, before, after in sheet.type_drifts[:20]:
        chips.append(f'<span class="chip mod">类型漂移 {_esc(column)}：{_esc(before)} → {_esc(after)}</span>')

    chip_html = f'<div class="chips">{"".join(chips)}</div>' if chips else ""

    blocks = [chip_html, cells_html]
    blocks.append(_render_rows("新增行", sheet.rows_added, budget))
    blocks.append(_render_rows("删除行", sheet.rows_removed, budget))

    if not sheet.cells and not sheet.rows_added and not sheet.rows_removed and not chips:
        blocks.append('<div class="empty">该工作表没有差异。</div>')

    truncated = cells_shown < cells_total
    pill = (
        f'<span class="pill truncated">单元格仅显示 {cells_shown:,}/{cells_total:,}</span>'
        if truncated
        else ""
    )

    metrics = (
        f'<div class="metrics">'
        f"<span>行 <b>{sheet.row_count_before}</b> → <b>{sheet.row_count_after}</b></span>"
        f"<span>+{len(sheet.rows_added)} 行</span>"
        f"<span>-{len(sheet.rows_removed)} 行</span>"
        f"<span>~{sheet.rows_modified} 行</span>"
        f"</div>"
    )

    return f"""
  <article class="sheet">
    <header>
      <h2>{_esc(sheet.name)}</h2>
      <span class="pill {sheet.status}">{_status_label(sheet.status)}</span>
      {pill}
      {metrics}
    </header>
    <div class="body">{"".join(blocks)}</div>
  </article>"""


def _render_cells(sheet: SheetDiff, budget: _Budget) -> tuple[str, int, int]:
    """Return ``(html, shown, total)`` for one sheet's cell-changes block."""
    total = len(sheet.cells)
    if not total:
        return "", 0, 0

    allowance = budget.take_cells(total)
    shown = sheet.cells[:allowance]
    hidden = total - len(shown)

    if not shown:
        return (
            f'<div class="truncate">该工作表共 {total:,} 条单元格变更，'
            "本次报告的体积上限已用完，因此未在此页展开；完整清单见 JSON / XLSX。</div>",
            0,
            total,
        )

    rows = "".join(
        f'<tr data-row><td class="num">{_esc(cell.row_key)}</td>'
        f"<td>{_esc(cell.column)}</td>"
        f'<td class="num"><span class="before">{_short(cell.before)}</span></td>'
        f'<td class="num"><span class="after">{_short(cell.after)}</span></td>'
        f"<td>{_kind_label(cell.kind)}</td></tr>"
        for cell in shown
    )
    table = (
        f'<input class="search" type="search" aria-label="过滤单元格变更" '
        f'placeholder="过滤：行标识 / 列名 / 值">'
        f"<table><thead><tr><th>行</th><th>列</th><th>变更前</th><th>变更后</th><th>类型</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
    )

    banner = ""
    if hidden:
        banner = (
            f'<div class="truncate">该工作表共 {total:,} 条单元格变更，'
            f"此页只渲染前 {len(shown):,} 条，另有 {hidden:,} 条未显示。"
            "完整清单见 JSON / XLSX 输出。</div>"
        )
        table += (
            f'<div class="note">仅显示前 {len(shown):,} 条（共 {total:,} 条），'
            "其余未截入本页，不代表没有差异。</div>"
        )

    heading = f'<div class="section-title">单元格变更 · {total:,}</div>'
    if total > _HTML_CELL_LIMIT:
        # Heavy sheets start collapsed so the page stays navigable; the summary
        # carries the counts, so the truncation is visible while collapsed.
        body = (
            f"<details><summary>展开单元格变更 · 显示前 {len(shown):,} 条"
            f"（共 {total:,} 条）</summary>{table}</details>"
        )
        return f"{banner}{heading}{body}", len(shown), total

    return f"{banner}{heading}{table}", len(shown), total


def _render_rows(title: str, rows: Sequence[dict[str, Any]], budget: _Budget) -> str:
    if not rows:
        return ""
    allowance = budget.take_rows(len(rows))
    if allowance <= 0:
        return (
            f'<div class="truncate">{_esc(title)}共 {len(rows)} 行，'
            "本次报告的体积上限已用完，未在此页展开；完整清单见 JSON / XLSX。</div>"
        )

    shown = rows[:allowance]
    columns: list[str] = []
    for row in rows[:50]:
        for key in row:
            if key not in columns:
                columns.append(key)
    head = "".join(f"<th>{_esc(column)}</th>" for column in columns)
    body = ""
    for row in shown:
        cells = "".join(f'<td class="num">{_short(row.get(column))}</td>' for column in columns)
        body += f"<tr data-row>{cells}</tr>"
    note = ""
    if len(rows) > allowance:
        note = f'<div class="note">仅显示前 {len(shown)} 行（共 {len(rows)} 行），其余未截入本页。</div>'
    return (
        f"<details><summary>{_esc(title)} · {len(rows)} 行</summary>"
        f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{note}</details>"
    )


def write_html(result: DiffResult, path: str, title: str | None = None) -> str:
    content = render_html(result, title)
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return path


# --------------------------------------------------------------------------- #
# Markdown (pull-request comments)
# --------------------------------------------------------------------------- #


def _md_value(value: Any, limit: int = _MD_VALUE_LIMIT) -> str:
    """Escape one value for a Markdown table cell.

    Pipes would end the cell, newlines would end the row, and a backslash would
    let the next character escape. All three are neutralised; everything else is
    kept verbatim so reviewers can copy values back out.
    """
    if value is None:
        return "（空）"
    text = str(value)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\", "\\\\").replace("|", "\\|")
    text = text.replace("\n", "<br>")
    if not text.strip():
        return "（空）"
    return text


def _md_code(value: Any, limit: int = 60) -> str:
    text = _md_value(value, limit)
    return text if "`" in text else f"`{text}`"


def _md_structure(result: DiffResult) -> list[str]:
    """``- sheet · change`` bullets, capped per sheet so a rename storm stays readable."""
    lines: list[str] = []
    for sheet in result.sheets:
        entries: list[str] = []
        for name in sheet.columns_added:
            entries.append(f"新增列 {_md_code(name)}")
        for name in sheet.columns_removed:
            entries.append(f"删除列 {_md_code(name)}")
        for old, new in sheet.columns_renamed:
            entries.append(f"列改名 {_md_code(old)} → {_md_code(new)}")
        if sheet.columns_moved:
            entries.append("列顺序调整")
        if sheet.rows_reordered:
            entries.append("行顺序调整（不影响数据）")
        for column, before, after in sheet.type_drifts:
            label_before = KIND_LABELS.get(before, before)
            label_after = KIND_LABELS.get(after, after)
            entries.append(f"类型漂移 {_md_code(column)}：{label_before} → {label_after}")
        for key, left, right in sheet.duplicate_keys:
            entries.append(f"主键重复 {_md_code(key)}（第 {left} / 第 {right} 行）")
        if not entries:
            continue

        head = f"**{_md_value(sheet.name, 60)}** · "
        for entry in entries[:_MD_STRUCT_LIMIT]:
            lines.append(f"- {head}{entry}")
        leftover = len(entries) - _MD_STRUCT_LIMIT
        if leftover > 0:
            lines.append(f"- {head}另有 {leftover} 项结构变更，见 JSON / XLSX")
    return lines


def render_markdown(result: DiffResult, cell_limit: int = _MD_CELL_LIMIT) -> str:
    """Render a PR-comment-sized Markdown report.

    Contents: an overview table, the structural changes, then per sheet the
    first ``cell_limit`` cell changes. Values are escaped so the table cannot
    collapse, and an empty diff produces a single ``无差异`` line instead of a
    header row with nothing under it.
    """
    summary = result.summary()
    cell_limit = max(0, cell_limit)
    lines: list[str] = [
        "## sheetdiff · 差异报告",
        "",
        f"`{_md_value(result.base_path, 160)}` → `{_md_value(result.target_path, 160)}`",
        "",
    ]

    if not result.changed:
        lines.append(f"**无差异**：{summary['sheets']} 个工作表逐一比对后没有发现差异。")
        lines.append("")
        lines.append(_md_footer(result))
        return "\n".join(lines).rstrip() + "\n"

    verdict = "**检测到差异（含结构变更）**" if result.structural else "**检测到差异**"
    lines.append(verdict)
    lines.append("")

    lines.append("| 工作表 | 状态 | 行 | 行变更 | 列变更 | 单元格 |")
    lines.append("| --- | --- | ---: | --- | --- | ---: |")
    for sheet in result.sheets:
        lines.append(
            "| {name} | {status} | {rows} | +{add} / -{remove} / ~{mod} | +{col_add} / -{col_remove} / ~{renamed} | {cells} |".format(
                name=_md_value(sheet.name, 60),
                status=_status_label(sheet.status),
                rows=f"{sheet.row_count_before} → {sheet.row_count_after}",
                add=len(sheet.rows_added),
                remove=len(sheet.rows_removed),
                mod=sheet.rows_modified,
                col_add=len(sheet.columns_added),
                col_remove=len(sheet.columns_removed),
                renamed=len(sheet.columns_renamed),
                cells=f"{len(sheet.cells):,}",
            )
        )
    lines.append("")
    lines.append(
        "**合计**：{changed}/{total} 个工作表有变更 · 行 +{rows_add} / -{rows_remove} / ~{rows_mod} · "
        "列 +{col_add} / -{col_remove} / ~{col_renamed} · 单元格 {cells}".format(
            changed=summary["sheets_changed"],
            total=summary["sheets"],
            rows_add=summary["rows_added"],
            rows_remove=summary["rows_removed"],
            rows_mod=summary["rows_modified"],
            col_add=summary["columns_added"],
            col_remove=summary["columns_removed"],
            col_renamed=summary["columns_renamed"],
            cells=f"{summary['cells_changed']:,}",
        )
    )
    lines.append("")

    structure = _md_structure(result)
    if structure:
        lines.append("### 结构变更")
        lines.append("")
        lines.extend(structure)
        lines.append("")

    for sheet in result.sheets:
        if not sheet.cells:
            continue
        lines.append(f"### {_md_value(sheet.name, 60)}")
        lines.append("")
        lines.append(
            f"行 {sheet.row_count_before} → {sheet.row_count_after} · "
            f"+{len(sheet.rows_added)} / -{len(sheet.rows_removed)} / ~{sheet.rows_modified} · "
            f"列 +{len(sheet.columns_added)} / -{len(sheet.columns_removed)} · "
            f"{len(sheet.cells):,} 条单元格变更"
        )
        lines.append("")
        lines.append("| 行 | 列 | 变更前 | 变更后 | 类型 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for cell in sheet.cells[: max(0, cell_limit)]:
            lines.append(
                f"| {_md_value(cell.row_key, 60)} | {_md_value(cell.column, 60)} | "
                f"{_md_value(cell.before)} | {_md_value(cell.after)} | {_kind_label(cell.kind)} |"
            )
        lines.append("")
        if len(sheet.cells) > cell_limit:
            lines.append(
                f"> 仅显示前 {cell_limit} 条，共 {len(sheet.cells):,} 条；完整清单见 JSON / XLSX 输出。"
            )
            lines.append("")

    lines.append(_md_footer(result))
    return "\n".join(lines).rstrip() + "\n"


def _md_footer(result: DiffResult) -> str:
    return (
        f"<sub>生成于 {result.generated_at.isoformat(timespec='seconds')} · "
        f"sheetdiff v{__version__} · 容差 {result.tolerance}</sub>"
    )


def write_markdown(result: DiffResult, path: str | None = None) -> str:
    """Write a Markdown report; with ``path=None`` return the text and write nothing."""
    content = render_markdown(result)
    if path is None:
        return content
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


def write_json(result: DiffResult, path: str) -> str:
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result.to_dict(), handle, ensure_ascii=False, indent=2)
    return path


def write_xlsx(result: DiffResult, path: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="33383F")
    add_fill = PatternFill("solid", fgColor="E9F8EF")
    del_fill = PatternFill("solid", fgColor="FDECEA")

    def sheet_with(headers: Sequence[str], rows: Sequence[Sequence[Any]], name: str):
        worksheet = workbook.create_sheet(name)
        worksheet.append(list(headers))
        for cell in worksheet[1]:
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(vertical="center")
        for row in rows:
            worksheet.append([jsonable(value) for value in row])
        worksheet.freeze_panes = "A2"
        for index, header in enumerate(headers, start=1):
            width = max(12, min(46, len(str(header)) + 6))
            worksheet.column_dimensions[get_column_letter(index)].width = width
        return worksheet

    overview = workbook.active
    overview.title = "概览"
    overview.append(
        ["工作表", "状态", "行数(前)", "行数(后)", "+行", "-行", "~行", "+列", "-列", "单元格变更"]
    )
    for cell in overview[1]:
        cell.font = header_font
        cell.fill = header_fill
    for sheet in result.sheets:
        overview.append(
            [
                sheet.name,
                _status_label(sheet.status),
                sheet.row_count_before,
                sheet.row_count_after,
                len(sheet.rows_added),
                len(sheet.rows_removed),
                sheet.rows_modified,
                len(sheet.columns_added),
                len(sheet.columns_removed),
                len(sheet.cells),
            ]
        )
    overview.freeze_panes = "A2"
    for index, width in enumerate([26, 12, 10, 10, 8, 8, 8, 8, 8, 12], start=1):
        overview.column_dimensions[get_column_letter(index)].width = width

    cell_rows = [
        [sheet.name, cell.row_key, cell.column, cell.before, cell.after, cell.kind]
        for sheet in result.sheets
        for cell in sheet.cells
    ]
    changes = sheet_with(["工作表", "行标识", "列", "变更前", "变更后", "类型"], cell_rows, "单元格变更")
    for row in changes.iter_rows(min_row=2):
        row[3].fill = del_fill
        row[4].fill = add_fill

    added_columns: list[str] = []
    for sheet in result.sheets:
        for row in sheet.rows_added:
            for key in row:
                if key not in added_columns:
                    added_columns.append(key)
    if any(sheet.rows_added for sheet in result.sheets):
        normalized = [
            [sheet.name] + [row.get(column) for column in added_columns]
            for sheet in result.sheets
            for row in sheet.rows_added
        ]
        added_sheet = sheet_with(["工作表"] + added_columns, normalized, "新增行")
        added_sheet.sheet_properties.tabColor = "0F7B3F"

    removed_columns: list[str] = []
    for sheet in result.sheets:
        for row in sheet.rows_removed:
            for key in row:
                if key not in removed_columns:
                    removed_columns.append(key)
    if any(sheet.rows_removed for sheet in result.sheets):
        normalized = [
            [sheet.name] + [row.get(column) for column in removed_columns]
            for sheet in result.sheets
            for row in sheet.rows_removed
        ]
        removed_sheet = sheet_with(["工作表"] + removed_columns, normalized, "删除行")
        removed_sheet.sheet_properties.tabColor = "B42318"

    structure = (
        [[sheet.name, "新增列", name] for sheet in result.sheets for name in sheet.columns_added]
        + [[sheet.name, "删除列", name] for sheet in result.sheets for name in sheet.columns_removed]
        + [
            [sheet.name, "列改名", f"{old} → {new}"]
            for sheet in result.sheets
            for old, new in sheet.columns_renamed
        ]
        + [
            [sheet.name, "类型漂移", f"{column}: {before} → {after}"]
            for sheet in result.sheets
            for column, before, after in sheet.type_drifts
        ]
        + [
            [sheet.name, "主键重复", f"{key} ({left}/{right})"]
            for sheet in result.sheets
            for key, left, right in sheet.duplicate_keys
        ]
    )
    if structure:
        sheet_with(["工作表", "类型", "详情"], structure, "结构变更")

    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    workbook.save(path)
    return path


def render_console(result: DiffResult, color: bool = True) -> str:
    def paint(text: str, code: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if color else text

    summary = result.summary()
    lines: list[str] = []
    lines.append(
        paint("sheetdiff", "1")
        + f"  {os.path.basename(result.base_path)} → {os.path.basename(result.target_path)}"
    )
    lines.append("─" * 66)

    for sheet in result.sheets:
        if sheet.status == "unchanged":
            continue
        tone = {"added": "32", "removed": "31"}.get(sheet.status, "33")
        lines.append(
            f"{paint('[' + _status_label(sheet.status) + ']', tone)} {sheet.name}  "
            f"行 +{len(sheet.rows_added)} / -{len(sheet.rows_removed)} / ~{sheet.rows_modified}   "
            f"列 +{len(sheet.columns_added)} / -{len(sheet.columns_removed)} / ~{len(sheet.columns_renamed)}   "
            f"单元格 {len(sheet.cells)}"
        )
        for column, before, after in sheet.type_drifts[:5]:
            lines.append(f"    {paint('类型漂移', '33')} {column}: {before} → {after}")
        for key, left, right in sheet.duplicate_keys[:5]:
            lines.append(f"    {paint('主键重复', '31')} {key} ({left}/{right})")

    if not result.changed:
        lines.append(paint("两份文件没有差异。", "32"))
        return "\n".join(lines)

    lines.append("─" * 66)
    lines.append(
        f"合计: {summary['sheets_changed']}/{summary['sheets']} 个工作表有变更 · "
        f"单元格 {summary['cells_changed']} · 行 +{summary['rows_added']}/-{summary['rows_removed']}/~{summary['rows_modified']}"
    )
    return "\n".join(lines)
