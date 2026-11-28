"""Generate a realistic before/after pair of game config workbooks.

The mutations deliberately cover the failure modes that make naive spreadsheet
diffs unusable:

* a renamed column (售价 -> 价格)
* an inserted column and a dropped column
* reordered rows (must not be reported as data changes)
* a number that turned into text (type drift)
* a trailing space and full-width digits (must *not* be reported)
* genuine value edits, added rows, removed rows
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from openpyxl import Workbook

HEADERS_V1 = ["ID", "名称", "类型", "品质", "攻击力", "售价", "描述", "上架状态", "排序", "更新时间"]
HEADERS_V2 = ["ID", "名称", "类型", "品质", "稀有度", "攻击力", "价格", "描述", "上架状态", "更新时间"]

NAMES = [
    "生命药水",
    "魔法药水",
    "铁剑",
    "钢剑",
    "皮甲",
    "锁子甲",
    "火球术卷轴",
    "回城卷轴",
    "木盾",
    "铁盾",
    "短弓",
    "长弓",
    "魔法书",
    "护身符",
    "力量药剂",
    "敏捷药剂",
    "治疗药膏",
    "解毒剂",
    "炸弹",
    "烟雾弹",
    "狂暴之刃",
    "冰霜法杖",
    "龙鳞护腕",
    "幽魂斗篷",
]
TYPES = ["消耗品", "武器", "防具", "卷轴", "材料"]
QUALITY = ["普通", "精良", "稀有", "史诗"]

LEVEL_HEADERS = ["ID", "名称", "推荐等级", "奖励金币", "首通奖励"]
LEVELS = [
    ["L01", "新手村", 1, 100, "木剑"],
    ["L02", "幽暗森林", 5, 250, "皮甲"],
    ["L03", "废弃矿洞", 9, 420, "铁镐"],
    ["L04", "风蚀荒原", 14, 780, "疾风靴"],
    ["L05", "腐化沼泽", 18, 1100, "解毒剂x5"],
    ["L06", "冰封峡谷", 23, 1600, "冰霜法杖"],
    ["L07", "熔岩深渊", 28, 2400, "火焰护符"],
    ["L08", "天空神殿", 35, 3800, "天空之翼"],
]


def _fullwidth(text: str) -> str:
    return "".join(chr(ord(char) + 0xFEE0) if "0" <= char <= "9" else char for char in text)


def build_items(count: int = 300) -> list[list[Any]]:
    rng = random.Random(42)
    rows: list[list[Any]] = []
    for index in range(1, count + 1):
        base = NAMES[(index - 1) % len(NAMES)]
        name = base if index <= len(NAMES) else f"{base}·{index}"
        rows.append(
            [
                index,
                name,
                TYPES[index % len(TYPES)],
                QUALITY[rng.randrange(len(QUALITY))],
                rng.randrange(0, 400),
                round(rng.uniform(10, 999), 2),
                f"攻击+{rng.randrange(1, 90)}，持续{rng.randrange(1, 9)}秒",
                "是" if rng.random() > 0.2 else "否",
                index * 10,
                "2026-01-05",
            ]
        )
    return rows


def build_v2(items_v1: list[list[Any]], levels_v1: list[list[Any]]):
    # --- column-level changes ------------------------------------------------
    records: list[dict[str, Any]] = [
        {
            "ID": row[0],
            "名称": row[1],
            "类型": row[2],
            "品质": row[3],
            "攻击力": row[4],
            "价格": row[5],  # renamed from 售价
            "描述": row[6],
            "上架状态": row[7],
            # 排序 dropped on purpose
            "更新时间": row[9],
            "稀有度": QUALITY[row[0] % 4],  # new column
        }
        for row in items_v1
    ]
    by_id = {record["ID"]: record for record in records}

    # --- genuine edits -------------------------------------------------------
    for item_id in (3, 11, 24, 38, 57, 66, 91, 120, 148, 177, 205, 260):
        by_id[item_id]["价格"] = round(float(by_id[item_id]["价格"]) * 1.15, 2)
    by_id[60]["名称"] = "圣光·" + str(by_id[60]["名称"])

    # --- noise that must NOT be reported ------------------------------------
    by_id[15]["攻击力"] = "202"  # pure type drift: 202 -> "202"
    by_id[16]["攻击力"] = str(int(by_id[16]["攻击力"]) + 1)  # value + type change
    by_id[20]["名称"] = str(by_id[20]["名称"]) + " "  # trailing space
    by_id[25]["描述"] = _fullwidth(str(by_id[25]["描述"]))  # full-width digits

    rows = [record for record in records if record["ID"] not in (7, 42)]

    moved = next(record for record in rows if record["ID"] == 3)
    rows.remove(moved)
    rows.append(moved)  # reorder only

    for item_id in (301, 302, 303):
        base = NAMES[(item_id - 1) % len(NAMES)]
        rows.append(
            {
                "ID": item_id,
                "名称": f"{base}·限定",
                "类型": "消耗品",
                "品质": "史诗",
                "稀有度": "传说",
                "攻击力": random.Random(item_id).randrange(100, 500),
                "价格": round(random.Random(item_id).uniform(500, 1999), 2),
                "描述": "活动限定道具",
                "上架状态": "是",
            }
        )

    levels_v2 = [list(row) for row in levels_v1]
    levels_v2[2][3] = 520  # 废弃矿洞 reward changed
    levels_v2[6][2] = 30  # 熔岩深渊 recommended level changed
    levels_v2.append(["L09", "虚空回廊", 42, 5600, "虚空结晶"])
    return rows, levels_v2


def _write(path: Path, items: list[dict[str, Any]], levels: list[list[Any]], headers: list[str]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "道具配置"
    sheet.append(headers)
    for record in items:
        sheet.append([record.get(header) for header in headers])
    sheet.freeze_panes = "A2"

    level_sheet = workbook.create_sheet("关卡配置")
    level_sheet.append(LEVEL_HEADERS)
    for row in levels:
        level_sheet.append(row)
    level_sheet.freeze_panes = "A2"

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)


def main() -> None:
    out = Path(__file__).resolve().parent
    items_v1 = build_items()
    levels_v1 = [list(row) for row in LEVELS]

    records_v1 = [dict(zip(HEADERS_V1, row, strict=True)) for row in items_v1]
    v2_rows, levels_v2 = build_v2(items_v1, levels_v1)

    _write(out / "items_v1.xlsx", records_v1, levels_v1, HEADERS_V1)
    _write(out / "items_v2.xlsx", v2_rows, levels_v2, HEADERS_V2)
    print(f"wrote {out / 'items_v1.xlsx'}")
    print(f"wrote {out / 'items_v2.xlsx'}")


if __name__ == "__main__":
    main()
