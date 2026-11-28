"""``.sheetdiff.toml``: project defaults and per-sheet overrides.

Priority, highest first (see ``docs/api-contract.md`` §1.2 and §4):

1. options typed on the command line
2. the matching ``[[sheet]]`` entry
3. top level scalars
4. built-in defaults

:func:`merge_options` implements layers 2 and 3 on top of a base
:class:`~sheetdiff.diff.DiffOptions`; the command line applies layer 1
afterwards (``sheetdiff/cli.py``).

Example::

    fail_on = "structural"
    ignore_columns = ["更新时间"]

    [[sheet]]
    name = "道具表"
    key = ["ID"]

    [[sheet]]
    name = "*"          # every sheet, exact names still win
    key = ["ID"]

Only the documented keys are accepted: an unknown key is an error rather than
a silent no-op, because a typo in a CI gate is invisible until it lets a bad
table through.
"""

from __future__ import annotations

import copy
import difflib
import os
import tomllib
from dataclasses import dataclass, field
from typing import Any, Union

from .diff import DiffOptions
from .normalize import CellOpts

PathLike = Union[str, "os.PathLike[str]"]

FAIL_ON_CHOICES = ("any", "structural", "none")
WILDCARD_SHEET = "*"

_TOP_LEVEL_KEYS: tuple[str, ...] = (
    "fail_on",
    "ignore_columns",
    "ignore_sheets",
    "tolerance",
    "min_similarity",
    "case_sensitive",
    "strict_types",
    "include_formulas",
)
_SHEET_ONLY_KEYS: tuple[str, ...] = ("key",)
_SHEET_KEYS: tuple[str, ...] = _TOP_LEVEL_KEYS + ("name",) + _SHEET_ONLY_KEYS

_LIST_KEYS = ("ignore_columns", "ignore_sheets", "key")
_BOOL_KEYS = ("case_sensitive", "strict_types", "include_formulas")
_NUMBER_KEYS = ("tolerance", "min_similarity")


class ConfigError(ValueError):
    """Raised for a missing, malformed or self-contradictory configuration."""


@dataclass
class Config:
    """Parsed configuration. ``sheets`` keeps file order, duplicates included."""

    defaults: dict[str, Any] = field(default_factory=dict)
    sheets: list[dict[str, Any]] = field(default_factory=list)

    def matched(self, sheet_name: str) -> list[dict[str, Any]]:
        """Entries that apply to ``sheet_name``, wildcard first so exact wins."""
        wildcard = [entry for entry in self.sheets if entry["name"] == WILDCARD_SHEET]
        if sheet_name == WILDCARD_SHEET:
            return wildcard
        exact = [entry for entry in self.sheets if entry["name"] == sheet_name]
        return wildcard + exact

    def layer_for(self, sheet_name: str) -> dict[str, Any]:
        """Flatten layers 2 and 3 into one dict for ``sheet_name``."""
        layer: dict[str, Any] = dict(self.defaults)
        for entry in self.matched(sheet_name):
            for key, value in entry.items():
                if key == "name":
                    continue
                layer[key] = list(value) if isinstance(value, list) else value
        return layer

    def sheet_names(self) -> list[str]:
        """Configured sheet names, wildcard excluded."""
        names: list[str] = []
        for entry in self.sheets:
            name = entry["name"]
            if name != WILDCARD_SHEET and name not in names:
                names.append(name)
        return names


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #


def load_config(path: PathLike) -> Config:
    """Read and validate ``path``.

    Raises :class:`ConfigError` when the file is missing, is not valid TOML,
    or contains a key/value outside the documented schema.
    """
    text, source = _read_text(path)
    return validate(_loads(text, source), source)


def validate(raw: Any, source: str = "<config>") -> Config:
    """Turn an already-parsed mapping into a :class:`Config`."""
    if not isinstance(raw, dict):
        raise ConfigError(f"{source}: 顶层必须是一张表（键值对），收到 {type(raw).__name__}")

    defaults: dict[str, Any] = {}
    for key, value in raw.items():
        if key == "sheet":
            continue
        if key not in _TOP_LEVEL_KEYS:
            allowed = ", ".join(_TOP_LEVEL_KEYS + ("sheet",))
            raise ConfigError(
                f"{source}: 顶层出现未知键 {key!r}{_suggest(key, _TOP_LEVEL_KEYS)}（允许: {allowed}）"
            )
        defaults[key] = _coerce(key, value, "顶层", source)

    sheets_raw = raw.get("sheet", [])
    if isinstance(sheets_raw, dict):
        raise ConfigError(
            f"{source}: [[sheet]] 必须写成数组表，即 `[[sheet]]`；"
            "`[sheet]` 这种单表写法只能表达一条覆盖，容易漏配置"
        )
    if not isinstance(sheets_raw, list):
        raise ConfigError(f"{source}: sheet 需要数组表（[[sheet]]），收到 {type(sheets_raw).__name__}")

    sheets: list[dict[str, Any]] = []
    for position, entry in enumerate(sheets_raw, start=1):
        if not isinstance(entry, dict):
            raise ConfigError(f"{source}: 第 {position} 个 [[sheet]] 不是键值表")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f'{source}: 第 {position} 个 [[sheet]] 缺少 name（工作表名，或 "*" 表示全部）')
        clean: dict[str, Any] = {"name": name.strip()}
        where = f"[[sheet]] {clean['name']!r}"
        for key, value in entry.items():
            if key == "name":
                continue
            if key not in _SHEET_KEYS:
                allowed = ", ".join(_SHEET_KEYS)
                raise ConfigError(
                    f"{source}: {where} 出现未知键 {key!r}{_suggest(key, _SHEET_KEYS)}（允许: {allowed}）"
                )
            clean[key] = _coerce(key, value, where, source)
        sheets.append(clean)

    return Config(defaults=defaults, sheets=sheets)


def _coerce(key: str, value: Any, where: str, source: str) -> Any:
    if key == "fail_on":
        if not isinstance(value, str) or value not in FAIL_ON_CHOICES:
            raise ConfigError(
                f"{source}: {where}的 fail_on 只能是 {' / '.join(FAIL_ON_CHOICES)}，收到 {value!r}"
            )
        return value
    if key in _LIST_KEYS:
        return _as_text_list(key, value, where, source)
    if key in _BOOL_KEYS:
        if not isinstance(value, bool):
            raise ConfigError(f"{source}: {where}的 {key} 需要 true / false，收到 {value!r}")
        return value
    if key in _NUMBER_KEYS:
        number = _as_number(key, value, where, source)
        if number < 0:
            raise ConfigError(f"{source}: {where}的 {key} 不能为负，收到 {value!r}")
        if key == "min_similarity" and number > 1:
            raise ConfigError(f"{source}: {where}的 min_similarity 需要在 0 和 1 之间，收到 {value!r}")
        return number
    raise ConfigError(f"{source}: 未支持的配置键 {key!r}")  # pragma: no cover - 由白名单挡住


def _as_text_list(key: str, value: Any, where: str, source: str) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ConfigError(f"{source}: {where}的 {key} 需要字符串或字符串数组，收到 {value!r}")
    items = [item.strip() for item in value if item.strip()]
    # An empty list is meaningful: it lets a [[sheet]] entry clear a top level
    # default. Only `key` is rejected when empty, because "key = []" silently
    # degrades to content alignment, which is never what the author meant.
    if not items and key == "key":
        raise ConfigError(f"{source}: {where}的 key 不能为空")
    return items


def _as_number(key: str, value: Any, where: str, source: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{source}: {where}的 {key} 需要数字（不要加引号），收到 {value!r}")
    return float(value)


def _suggest(key: str, allowed: tuple[str, ...]) -> str:
    close = difflib.get_close_matches(key, list(allowed), n=1, cutoff=0.6)
    return f"，是不是想写 {close[0]!r}？" if close else ""


def _read_text(path: PathLike) -> tuple[str, str]:
    try:
        source = os.fspath(path)
    except TypeError as exc:  # pragma: no cover - 类型已在签名里约束
        raise ConfigError(f"配置文件路径无效: {path!r}") from exc
    if not os.path.exists(source):
        raise ConfigError(f"配置文件不存在: {source}")
    if os.path.isdir(source):
        raise ConfigError(f"配置文件是一个目录: {source}")
    try:
        with open(source, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise ConfigError(f"读取配置文件失败: {source}: {exc}") from exc
    try:
        return data.decode("utf-8-sig"), source
    except UnicodeDecodeError as exc:
        raise ConfigError(f"配置文件需要 UTF-8 编码: {source}: {exc}") from exc


# --------------------------------------------------------------------------- #
# Merging into DiffOptions
# --------------------------------------------------------------------------- #


def merge_options(config: Config, sheet_name: str, base: DiffOptions | None = None) -> DiffOptions:
    """Apply ``config`` layers 2 and 3 on top of ``base``.

    ``base`` is copied, never mutated: callers keep their own defaults object.
    Matching a ``[[sheet]]`` entry named ``"*"`` applies to any sheet, but an
    entry with the exact sheet name wins over it.

    A ``key`` from any entry -- wildcard included -- is stored under
    ``options.keys[sheet_name]``, so the returned options describe exactly the
    sheet that was asked for. The CLI places wildcard keys under ``"*"`` itself
    when it needs them to cover a whole workbook.
    """
    options = copy.deepcopy(base) if base is not None else DiffOptions()
    layer = config.layer_for(sheet_name)
    if not layer:
        return options

    if "key" in layer:
        options.keys[sheet_name] = list(layer["key"])
    if "ignore_columns" in layer:
        options.ignore_columns = list(layer["ignore_columns"])
    if "ignore_sheets" in layer:
        options.ignore_sheets = list(layer["ignore_sheets"])
    if "min_similarity" in layer:
        options.min_similarity = float(layer["min_similarity"])
    if "include_formulas" in layer:
        options.include_formulas = bool(layer["include_formulas"])
    if any(key in layer for key in ("tolerance", "case_sensitive", "strict_types")):
        options.cell = CellOpts(
            case_sensitive=bool(layer.get("case_sensitive", options.cell.case_sensitive)),
            collapse_ws=options.cell.collapse_ws,
            tolerance=float(layer.get("tolerance", options.cell.tolerance)),
            strict_types=bool(layer.get("strict_types", options.cell.strict_types)),
        )
    return options


def fail_on_from_config(config: Config | None) -> str | None:
    """Exit policy declared by the config, or ``None``.

    ``fail_on`` only makes sense once per run: the top level value is used, and
    a value written inside ``[[sheet]]`` is honoured only as a fallback.
    """
    if config is None:
        return None
    if "fail_on" in config.defaults:
        return str(config.defaults["fail_on"])
    for entry in config.sheets:
        if "fail_on" in entry:
            return str(entry["fail_on"])
    return None


# --------------------------------------------------------------------------- #
# TOML loading
# --------------------------------------------------------------------------- #


def _loads(text: str, source: str) -> Any:
    """Parse TOML with the stdlib reader (``tomllib`` ships with 3.11+, our floor)."""
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: 不是合法的 TOML: {exc}") from exc
