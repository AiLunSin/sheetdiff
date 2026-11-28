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
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

from .diff import DiffOptions
from .normalize import CellOpts

PathLike = Union[str, "os.PathLike[str]"]

FAIL_ON_CHOICES = ("any", "structural", "none")
WILDCARD_SHEET = "*"

_TOP_LEVEL_KEYS: Tuple[str, ...] = (
    "fail_on",
    "ignore_columns",
    "ignore_sheets",
    "tolerance",
    "min_similarity",
    "case_sensitive",
    "strict_types",
    "include_formulas",
)
_SHEET_ONLY_KEYS: Tuple[str, ...] = ("key",)
_SHEET_KEYS: Tuple[str, ...] = _TOP_LEVEL_KEYS + ("name",) + _SHEET_ONLY_KEYS

_LIST_KEYS = ("ignore_columns", "ignore_sheets", "key")
_BOOL_KEYS = ("case_sensitive", "strict_types", "include_formulas")
_NUMBER_KEYS = ("tolerance", "min_similarity")


class ConfigError(ValueError):
    """Raised for a missing, malformed or self-contradictory configuration."""


@dataclass
class Config:
    """Parsed configuration. ``sheets`` keeps file order, duplicates included."""

    defaults: Dict[str, Any] = field(default_factory=dict)
    sheets: List[Dict[str, Any]] = field(default_factory=list)

    def matched(self, sheet_name: str) -> List[Dict[str, Any]]:
        """Entries that apply to ``sheet_name``, wildcard first so exact wins."""
        wildcard = [entry for entry in self.sheets if entry["name"] == WILDCARD_SHEET]
        if sheet_name == WILDCARD_SHEET:
            return wildcard
        exact = [entry for entry in self.sheets if entry["name"] == sheet_name]
        return wildcard + exact

    def layer_for(self, sheet_name: str) -> Dict[str, Any]:
        """Flatten layers 2 and 3 into one dict for ``sheet_name``."""
        layer: Dict[str, Any] = dict(self.defaults)
        for entry in self.matched(sheet_name):
            for key, value in entry.items():
                if key == "name":
                    continue
                layer[key] = list(value) if isinstance(value, list) else value
        return layer

    def sheet_names(self) -> List[str]:
        """Configured sheet names, wildcard excluded."""
        names: List[str] = []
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

    defaults: Dict[str, Any] = {}
    for key, value in raw.items():
        if key == "sheet":
            continue
        if key not in _TOP_LEVEL_KEYS:
            allowed = ", ".join(_TOP_LEVEL_KEYS + ("sheet",))
            raise ConfigError(
                f"{source}: 顶层出现未知键 {key!r}{_suggest(key, _TOP_LEVEL_KEYS)}"
                f"（允许: {allowed}）"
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

    sheets: List[Dict[str, Any]] = []
    for position, entry in enumerate(sheets_raw, start=1):
        if not isinstance(entry, dict):
            raise ConfigError(f"{source}: 第 {position} 个 [[sheet]] 不是键值表")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ConfigError(f"{source}: 第 {position} 个 [[sheet]] 缺少 name（工作表名，或 \"*\" 表示全部）")
        clean: Dict[str, Any] = {"name": name.strip()}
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


def _as_text_list(key: str, value: Any, where: str, source: str) -> List[str]:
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


def _suggest(key: str, allowed: Tuple[str, ...]) -> str:
    close = difflib.get_close_matches(key, list(allowed), n=1, cutoff=0.6)
    return f"，是不是想写 {close[0]!r}？" if close else ""


def _read_text(path: PathLike) -> Tuple[str, str]:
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


def merge_options(
    config: Config, sheet_name: str, base: Optional[DiffOptions] = None
) -> DiffOptions:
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


def fail_on_from_config(config: Optional[Config]) -> Optional[str]:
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


def _toml_module() -> Any:
    """stdlib ``tomllib`` (3.11+), else ``tomli``, else ``None``."""
    try:
        import tomllib

        return tomllib
    except ImportError:
        pass
    try:
        import tomli

        return tomli
    except ImportError:
        return None


def _loads(text: str, source: str) -> Any:
    module = _toml_module()
    if module is None:
        return _loads_subset(text, source)
    try:
        return module.loads(text)
    except module.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: 不是合法的 TOML: {exc}") from exc


_NUMBER_RE = re.compile(r"[+-]?(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d+)?\Z")
_SIMPLE_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}


def _loads_subset(text: str, source: str) -> Any:
    """Fallback TOML reader for Python 3.9/3.10 without ``tomli``.

    Deliberately narrow: scalars, arrays (multi-line allowed) and ``[table]`` /
    ``[[array.table]]`` headers — enough for every documented config key, and
    documented as a subset so a config that needs more says so instead of being
    silently misread. Install ``tomli`` (or use Python 3.11+) for full TOML.
    """
    return _SubsetParser(text, source).parse()


class _SubsetParser:
    def __init__(self, text: str, source: str) -> None:
        self.text = text
        self.source = source
        self.pos = 0
        self.length = len(text)

    # -- errors ------------------------------------------------------------
    def _line(self) -> int:
        return self.text.count("\n", 0, self.pos) + 1

    def error(self, message: str) -> ConfigError:
        return ConfigError(f"{self.source}: 第 {self._line()} 行 {message}")

    def unsupported(self, feature: str) -> ConfigError:
        return self.error(
            f"不支持 {feature}。当前 Python 没有 tomllib/tomli，只能用配置文件的常用子集；"
            "`pip install tomli`（或升级到 Python 3.11+）后用完整 TOML"
        )

    # -- scanning primitives ----------------------------------------------
    def _skip_spaces(self) -> None:
        while self.pos < self.length and self.text[self.pos] in " \t":
            self.pos += 1

    def _skip_gap(self) -> None:
        """Whitespace, newlines and comments — everything allowed between tokens."""
        while self.pos < self.length:
            char = self.text[self.pos]
            if char in " \t\r\n":
                self.pos += 1
                continue
            if char == "#":
                while self.pos < self.length and self.text[self.pos] != "\n":
                    self.pos += 1
                continue
            return

    def _end_of_line(self) -> None:
        self._skip_spaces()
        if self.pos < self.length and self.text[self.pos] == "#":
            while self.pos < self.length and self.text[self.pos] != "\n":
                self.pos += 1
        if self.pos >= self.length:
            return
        if self.text[self.pos] not in "\r\n":
            raise self.error(f"行尾多出字符 {self.text[self.pos]!r}")
        if self.text[self.pos] == "\r":
            self.pos += 1
        if self.pos < self.length and self.text[self.pos] == "\n":
            self.pos += 1

    # -- grammar -----------------------------------------------------------
    def parse(self) -> Dict[str, Any]:
        root: Dict[str, Any] = {}
        current: Dict[str, Any] = root
        while True:
            self._skip_gap()
            if self.pos >= self.length:
                return root
            if self.text[self.pos] == "[":
                current = self._parse_header(root)
            else:
                self._parse_key_value(current)
            self._end_of_line()

    def _parse_header(self, root: Dict[str, Any]) -> Dict[str, Any]:
        self.pos += 1  # '['
        is_array = self.text.startswith("[", self.pos)
        if is_array:
            self.pos += 1
        name = self._parse_key()
        self._skip_spaces()
        if not self.text.startswith("]", self.pos):
            raise self.error(f"表头 {name!r} 缺少 ']'")
        self.pos += 1
        if not is_array:
            table = root.setdefault(name, {})
            if not isinstance(table, dict):
                raise self.error(f"{name!r} 同时被写成 [表] 和 [[数组表]]")
            return table
        if not self.text.startswith("]", self.pos):
            raise self.error(f"数组表头 {name!r} 缺少 ']]'")
        self.pos += 1
        bucket = root.setdefault(name, [])
        if not isinstance(bucket, list):
            raise self.error(f"{name!r} 同时被写成 [表] 和 [[数组表]]")
        entry: Dict[str, Any] = {}
        bucket.append(entry)
        return entry

    def _parse_key_value(self, table: Dict[str, Any]) -> None:
        key = self._parse_key()
        self._skip_spaces()
        if not self.text.startswith("=", self.pos):
            raise self.error(f"键 {key!r} 后面缺少 '='")
        self.pos += 1
        self._skip_spaces()
        value = self._parse_value()
        if key in table:
            raise self.error(f"键 {key!r} 重复定义")
        table[key] = value

    def _parse_key(self) -> str:
        self._skip_spaces()
        if self.pos >= self.length:
            raise self.error("缺少键名")
        char = self.text[self.pos]
        if char == '"':
            return self._basic_string()
        if char == "'":
            return self._literal_string()
        start = self.pos
        while self.pos < self.length and (self.text[self.pos].isalnum() or self.text[self.pos] in "_-"):
            self.pos += 1
        if start == self.pos:
            raise self.error(f"无法解析键名（位置 {self.pos}）")
        if self.text.startswith(".", self.pos):
            raise self.unsupported("点号分隔的表名（如 [a.b]）")
        return self.text[start:self.pos]

    def _parse_value(self) -> Any:
        if self.pos >= self.length:
            raise self.error("缺少值")
        char = self.text[self.pos]
        if char == '"':
            return self._basic_string()
        if char == "'":
            return self._literal_string()
        if char == "[":
            return self._array()
        if char == "{":
            raise self.unsupported("内联表 { ... }")
        start = self.pos
        while self.pos < self.length and self.text[self.pos] not in " \t\r\n,#]":
            self.pos += 1
        token = self.text[start:self.pos]
        if not token:
            raise self.error("缺少值")
        if token == "true":
            return True
        if token == "false":
            return False
        if token in ("inf", "+inf", "-inf", "nan", "+nan", "-nan"):
            return float(token)
        if _NUMBER_RE.match(token):
            raw = token.replace("_", "")
            return float(raw) if any(flag in raw for flag in ".eE") else int(raw)
        raise self.error(f"无法解析的值 {token!r}")

    def _basic_string(self) -> str:
        if self.text.startswith('"""', self.pos):
            raise self.unsupported("多行字符串 \"\"\"...\"\"\"")
        self.pos += 1
        out: List[str] = []
        while True:
            if self.pos >= self.length:
                raise self.error("字符串没有闭合")
            char = self.text[self.pos]
            if char == '"':
                self.pos += 1
                return "".join(out)
            if char in "\r\n":
                raise self.error("字符串里不能直接换行（多行字符串请安装 tomli）")
            if char != "\\":
                out.append(char)
                self.pos += 1
                continue
            self.pos += 1
            if self.pos >= self.length:
                raise self.error("字符串以反斜杠结尾")
            escape = self.text[self.pos]
            if escape in _SIMPLE_ESCAPES:
                out.append(_SIMPLE_ESCAPES[escape])
                self.pos += 1
                continue
            if escape in ("u", "U"):
                width = 4 if escape == "u" else 8
                digits = self.text[self.pos + 1 : self.pos + 1 + width]
                if len(digits) != width or any(digit not in "0123456789abcdefABCDEF" for digit in digits):
                    raise self.error(f"非法转义 \\{escape}{digits}")
                out.append(chr(int(digits, 16)))
                self.pos += 1 + width
                continue
            raise self.error(f"不支持的转义 \\{escape}")

    def _literal_string(self) -> str:
        if self.text.startswith("'''", self.pos):
            raise self.unsupported("多行字面量字符串 '''...'''")
        self.pos += 1
        start = self.pos
        while self.pos < self.length and self.text[self.pos] != "'":
            if self.text[self.pos] in "\r\n":
                raise self.error("字符串里不能直接换行")
            self.pos += 1
        if self.pos >= self.length:
            raise self.error("字符串没有闭合")
        value = self.text[start:self.pos]
        self.pos += 1
        return value

    def _array(self) -> List[Any]:
        self.pos += 1  # '['
        items: List[Any] = []
        while True:
            self._skip_gap()
            if self.pos >= self.length:
                raise self.error("数组没有闭合")
            if self.text[self.pos] == "]":
                self.pos += 1
                return items
            items.append(self._parse_value())
            self._skip_gap()
            if self.pos < self.length and self.text[self.pos] == ",":
                self.pos += 1
                continue
            if self.pos < self.length and self.text[self.pos] == "]":
                self.pos += 1
                return items
            raise self.error("数组元素之间缺少 ','")
