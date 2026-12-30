"""
The former name of the package `tarab`, for what still says it: plugins of users, timers, and the command of a clone.

`musicctl.X` is `tarab.X` itself and no copy of it, so a plugin that says the former name adds to the same registries.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from importlib import import_module
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import ModuleSpec
from types import ModuleType

from tarab import __version__

__all__ = ["__version__"]

FORMER, PRESENT = "musicctl", "tarab"
STAYS = f"{FORMER}.__main__"
"""`python -m musicctl` runs the file that is here."""


class FormerName(MetaPathFinder, Loader):
    """Finds each module of `tarab` under the former name too."""

    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> ModuleSpec | None:
        """Nothing for other packages."""
        if not fullname.startswith(f"{FORMER}.") or fullname == STAYS:
            return None
        return ModuleSpec(fullname, self)

    def exec_module(self, module: ModuleType) -> None:
        """Python goes on with what is in `sys.modules` afterwards. Raises `ImportError` if `tarab` has no such module."""
        name = module.__name__
        sys.modules[name] = import_module(PRESENT + name.removeprefix(FORMER))


sys.meta_path.insert(0, FormerName())
"""Before the others: a clone that went forward still has folders of the former package, with nothing but caches."""
