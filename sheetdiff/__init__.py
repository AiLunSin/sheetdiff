"""sheetdiff - key-aligned spreadsheet diff engine.

Public API::

    from sheetdiff import diff_files

    result = diff_files("v1.xlsx", "v2.xlsx", keys={"道具表": ["ID"]})
    print(result.summary())
"""

from ._version import __version__
from .api import diff_files
from .config import Config, ConfigError, load_config, merge_options
from .diff import DiffError, DiffOptions, DiffResult, SheetDiff, diff_books
from .loader import LoadError, load_book
from .normalize import CellOpts
from .types import Book, Sheet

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
