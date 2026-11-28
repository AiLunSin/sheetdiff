"""Synthetic game-config workbooks for the benchmark.

The shape is deliberately boring: one header row, mostly low-cardinality
columns (类型/品质) mixed with a few high-cardinality ones (ID/名称/描述).
That mixture is what makes column matching and row blocking interesting, and
it is what real config tables look like.

Deterministic: same ``seed`` + ``rows`` -> byte-identical files.
"""

from __future__ import annotations

import csv
import random
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

COLUMNS: List[str] = [
    "ID",
    "名称",
    "类型",
    "品质",
    "等级",
    "攻击力",
    "防御力",
    "生命值",
    "售价",
    "描述",
    "来源",
    "图标",
    "音效",
    "特效",
    "掉落",
    "权重",
    "上限",
    "冷却",
    "持续时间",
    "消耗",
    "需求等级",
    "需求职业",
    "绑定",
    "可交易",
    "可叠加",
    "堆叠上限",
    "过期时间",
    "版本",
    "备注",
    "标签",
]

_KINDS = ["消耗品", "装备", "材料", "任务", "坐骑", "时装"]
_QUALITY = ["普通", "优秀", "精良", "史诗", "传说"]
_JOBS = ["战士", "法师", "射手", "辅助", "全职业"]
_SOURCES = ["商城", "副本", "活动", "任务", "合成"]
_TAGS = ["热销", "限时", "新手", "回归", "礼包"]


def build_rows(rows: int, cols: int = 30, seed: int = 7) -> List[List[Any]]:
    """Build ``rows`` data rows (header not included) with ``cols`` columns."""
    rng = random.Random(seed)
    width = max(1, min(cols, len(COLUMNS)))
    out: List[List[Any]] = []
    for index in range(rows):
        name = "道具%06d" % (index + 1)
        kind = rng.choice(_KINDS)
        quality = rng.choice(_QUALITY)
        values: List[Any] = [
            index + 1,
            name,
            kind,
            quality,
            rng.randint(1, 100),
            rng.randint(0, 999),
            rng.randint(0, 999),
            rng.randint(0, 99999),
            rng.randint(1, 9999),
            "%s：%s品质的%s，用于测试与合成。" % (name, quality, kind),
            rng.choice(_SOURCES),
            "icon_%04d" % rng.randint(0, 999),
            "se_%03d" % rng.randint(0, 199),
            "fx_%03d" % rng.randint(0, 149),
            rng.choice(_SOURCES),
            rng.randint(1, 100),
            rng.randint(1, 999),
            rng.randint(0, 3600),
            rng.randint(0, 7200),
            rng.randint(0, 500),
            rng.randint(1, 100),
            rng.choice(_JOBS),
            rng.choice(["是", "否"]),
            rng.choice(["是", "否"]),
            rng.choice(["是", "否"]),
            rng.randint(1, 9999),
            "2027-12-31",
            "1.%d.%d" % (rng.randint(0, 9), rng.randint(0, 20)),
            "",
            rng.choice(_TAGS),
        ]
        out.append(values[:width])
    return out


def mutate(
    rows: Sequence[Sequence[Any]],
    edit: float = 0.02,
    add: float = 0.01,
    remove: float = 0.01,
    shuffle: bool = False,
    seed: int = 11,
) -> List[List[Any]]:
    """Return a new table: some cells edited, some rows added / removed / moved."""
    rng = random.Random(seed)
    width = len(rows[0]) if rows else 0
    out: List[List[Any]] = [list(row) for row in rows]

    if remove > 0 and out:
        drop = int(len(out) * remove)
        for index in sorted(rng.sample(range(len(out)), min(drop, len(out))), reverse=True):
            out.pop(index)

    for row in out:
        if rng.random() < edit:
            column = rng.randrange(width)
            # Never touch ID: with a key the row must stay alignable, and without
            # a key the change has to be findable through the *other* columns.
            if column == 0 and width > 1:
                column = 1
            if isinstance(row[column], int):
                row[column] = row[column] + rng.randint(1, 9)
            else:
                row[column] = "%s改" % row[column]

    extra = int(len(rows) * add)
    for offset in range(extra):
        row = list(build_rows(1, cols=width, seed=seed + 1000 + offset)[0])
        row[0] = len(rows) + offset + 1
        row[1] = "新增道具%06d" % (offset + 1)
        out.append(row)

    if shuffle:
        rng.shuffle(out)
    return out


def write_table(path: str, name: str, columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    """Write ``rows`` to ``path`` (.xlsx or .csv), choosing the writer by suffix."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() in (".csv", ".tsv"):
        delimiter = "\t" if target.suffix.lower() == ".tsv" else ","
        with target.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle, delimiter=delimiter)
            writer.writerow(columns)
            writer.writerows(rows)
        return str(target)

    import openpyxl

    workbook = openpyxl.Workbook(write_only=True)
    sheet = workbook.create_sheet(name)
    sheet.append(list(columns))
    for row in rows:
        sheet.append(list(row))
    workbook.save(str(target))
    return str(target)


def generate_pair(
    workdir: str,
    rows: int,
    cols: int = 30,
    fmt: str = "xlsx",
    edit: float = 0.02,
    add: float = 0.01,
    remove: float = 0.01,
    shuffle: bool = False,
    seed: int = 7,
    name: str = "道具表",
) -> Tuple[str, str]:
    """Generate a base/target pair and return their paths."""
    base_rows = build_rows(rows, cols=cols, seed=seed)
    target_rows = mutate(base_rows, edit=edit, add=add, remove=remove, shuffle=shuffle, seed=seed + 1)
    width = len(base_rows[0])
    suffix = ".csv" if fmt == "csv" else ".xlsx"
    tag = "%d-%s" % (rows, fmt)
    base = write_table(str(Path(workdir) / ("base-%s%s" % (tag, suffix))), name, COLUMNS[:width], base_rows)
    target = write_table(
        str(Path(workdir) / ("target-%s%s" % (tag, suffix))), name, COLUMNS[:width], target_rows
    )
    return base, target


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="生成基准用的道具配置表")
    parser.add_argument("--rows", type=int, default=10000)
    parser.add_argument("--cols", type=int, default=30)
    parser.add_argument("--format", default="xlsx", choices=["xlsx", "csv"])
    parser.add_argument("--out", default="bench/data")
    parser.add_argument("--edit", type=float, default=0.02)
    parser.add_argument("--add", type=float, default=0.01)
    parser.add_argument("--remove", type=float, default=0.01)
    parser.add_argument("--shuffle", action="store_true")
    args = parser.parse_args(list(argv) if argv is not None else None)

    base, target = generate_pair(
        args.out,
        args.rows,
        cols=args.cols,
        fmt=args.format,
        edit=args.edit,
        add=args.add,
        remove=args.remove,
        shuffle=args.shuffle,
    )
    print("base  : %s" % base)
    print("target: %s" % target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
