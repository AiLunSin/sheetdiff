"""sheetdiff - key-aligned spreadsheet diff engine.

Public API::

    from sheetdiff import diff_files

    result = diff_files("v1.xlsx", "v2.xlsx", keys={"道具表": ["ID"]})
    print(result.summary())
"""

from ._version import __version__
from .types import Book, Sheet
from .normalize import CellOpts
from .loader import LoadError, load_book
from .diff import DiffError, DiffOptions, DiffResult, SheetDiff, diff_books
from .config import Config, ConfigError, load_config, merge_options
from .api import diff_files

__all__ = [
    "Book",
    "Sheet",
    "CellOpts",
    "Config",
    "ConfigError",
    "LoadError",
    "load_book",
    "load_config",
    "merge_options",
    "DiffError",
    "DiffOptions",
    "DiffResult",
    "SheetDiff",
    "diff_books",
    "diff_files",
    "__version__",
]
