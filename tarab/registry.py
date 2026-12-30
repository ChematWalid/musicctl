"""
Generic name -> implementation registry with plugin discovery.

Every extension point (commands, sinks, playlist formats, download providers) is a
`Registry`. Built-ins register themselves on import; third-party packages can add more
through Python entry points in the registry's group (e.g. `tarab.sinks`), and users
through files in their plugin directory (`plugins.py`), without touching this codebase.
"""

from __future__ import annotations

import difflib
import logging
from collections.abc import Callable, Iterable, Iterator, Mapping
from importlib import import_module
from typing import TypeVar

from .errors import UnknownNameError

log = logging.getLogger("tarab")

PRESENT, FORMER = "tarab", "musicctl"
"""A package that was made for musicctl names its entry points `musicctl.sinks` and so on."""

T = TypeVar("T")


def nearest(name: str, names: Iterable[str]) -> str:
    """
    ", did you mean 'x'?" for the most similar of `names` ("" when none is).

    The dashes of two options say nothing about how alike they are.
    """
    bare = {n.lstrip("-"): n for n in names}
    close = difflib.get_close_matches(name.lstrip("-").lower(), bare, 1, cutoff=0.65)
    return f", did you mean {bare[close[0]]!r}?" if close else ""


class Registry[T]:
    """Ordered mapping of unique names to implementations of one extension point."""

    def __init__(
        self, kind: str, entry_point_group: str, built_in: Mapping[str, tuple[str, ...]] | None = None
    ) -> None:
        """
        Args:
            kind: Human-readable name used in error messages (e.g. "sink").
            entry_point_group: Entry-point group scanned by `load_plugins()`.
            built_in: The modules in the package of that name that register the built-ins, each with the names
                of these. They are imported when they are needed.
        """
        self.kind = kind
        self.entry_point_group = entry_point_group
        self._items: dict[str, T] = {}
        self._plugins_loaded = False
        self._modules = {name: module for module, names in (built_in or {}).items() for name in names}

    def register(self, name: str, item: T) -> T:
        """Register `item` under `name`. Raises `ValueError` on duplicate names."""
        if name in self._items:
            raise ValueError(f"Duplicate {self.kind} name: {name!r}")
        self._items[name] = item
        return item

    def add(self, name: str) -> Callable[[T], T]:
        """Decorator form of `register`."""

        def decorator(item: T) -> T:
            return self.register(name, item)

        return decorator

    def get(self, name: str) -> T:
        """Return the implementation for `name`. Raises `UnknownNameError` with known names."""
        if self.is_built_in(name):
            self._import(self._modules[name])
        else:
            self.load_plugins()
        try:
            return self._items[name]
        except KeyError:
            known = ", ".join(sorted(self._items)) or "none"
            hint = nearest(name, self._items)
            raise UnknownNameError(f"Unknown {self.kind} {name!r}{hint} (known: {known})") from None

    def is_built_in(self, name: str) -> bool:
        """Whether `name` is one that `built_in` named, which can be had without the others."""
        return name in self._modules

    def _import(self, module: str) -> None:
        import_module(f"{self.entry_point_group}.{module}")

    def names(self) -> list[str]:
        """Registered names in registration order."""
        self.load_plugins()
        return list(self._items)

    def items(self) -> Iterator[tuple[str, T]]:
        """Iterate `(name, implementation)` pairs in registration order."""
        self.load_plugins()
        return iter(list(self._items.items()))

    def restore(self, items: dict[str, T]) -> None:
        """Go back to an earlier `dict(registry.items())` (undoes a broken plugin's registrations)."""
        self._items = dict(items)

    def load_plugins(self) -> None:
        """
        Import what is built in, then every entry point in `entry_point_group` once, also under the former name; plugins register on import.

        A broken plugin must not break the command line: it is reported.
        """
        if self._plugins_loaded:
            return
        for module in dict.fromkeys(self._modules.values()):
            self._import(module)
        self._plugins_loaded = True
        from importlib.metadata import entry_points

        former = self.entry_point_group.replace(PRESENT, FORMER, 1)
        found = entry_points()
        for ep in (*found.select(group=self.entry_point_group), *found.select(group=former)):
            try:
                ep.load()
            except Exception as exc:  # noqa: BLE001
                log.warning("Failed to load %s plugin %r: %s", self.kind, ep.name, exc)
