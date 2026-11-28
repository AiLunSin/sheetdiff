"""Single source of truth for the package version.

Kept in its own module so `report.py` can stamp the HTML footer without
importing the package root (which would be a circular import).
"""

__version__ = "0.4.0"
