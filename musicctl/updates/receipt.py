"""What uv notes about a tool that it installed: `uv-receipt.toml` in the environment of the tool."""

from __future__ import annotations

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..platform.reading import read_if_there

RECEIPT = "uv-receipt.toml"
ITSELF = "musicctl"
KNOWN = {"requirements", "python", "entrypoints"}
SOURCES = {"url", "path", "directory", "editable"}
KNOWN_OF_ONE = SOURCES | {"name", "extras", "marker", "specifier"}


@dataclass(frozen=True)
class Receipt:
    """
    How musicctl was installed.

    Attributes:
        itself: What was asked for musicctl.
        others: The packages that came with it, by `--with`.
        python: The Python that was asked for ("": none).
        scripts: Where the commands are, by name.
        unknown: What is noted that musicctl cannot ask for again.
    """

    itself: dict[str, Any]
    others: tuple[dict[str, Any], ...]
    python: str
    scripts: dict[str, Path]
    unknown: tuple[str, ...]

    @property
    def clone(self) -> Path | None:
        """The folder that an editable installation runs from."""
        return Path(self.itself["editable"]) if "editable" in self.itself else None

    @property
    def is_of_a_file(self) -> bool:
        """Whether it was installed from a wheel, as a release has one."""
        return not {"url", "path"}.isdisjoint(self.itself)


def read(environment: Path) -> Receipt | None:
    """That of `environment` (None: uv did not install musicctl there, or it says something else)."""
    try:
        tool = tomllib.loads(read_if_there(environment / RECEIPT) or "")["tool"]
        wanted = [{"name": it} if isinstance(it, str) else it for it in tool["requirements"]]
        itself = next(it for it in wanted if it["name"] == ITSELF)
        others = tuple(it for it in wanted if it != itself)
        scripts = {it["name"]: Path(it["install-path"]) for it in tool["entrypoints"]}
        unknown = {name for name, value in tool.items() if value and name not in KNOWN}
        unknown |= {name for it in wanted for name in it if name not in KNOWN_OF_ONE}
        return Receipt(itself, others, str(tool.get("python") or ""), scripts, tuple(sorted(unknown)))
    except (ValueError, TypeError, LookupError, AttributeError, StopIteration):
        return None


def _requirement(about: dict[str, Any]) -> str:
    """As in `pip install`: `requests[socks]>=2 ; python_version > "3"`."""
    extras = f"[{','.join(about['extras'])}]" if about.get("extras") else ""
    place = about.get("url") or next(
        (Path(about[it]).as_uri() for it in ("path", "directory") if it in about), ""
    )
    what = f" @ {place}" if place else about.get("specifier", "")
    marker = f" ; {about['marker']}" if about.get("marker") else ""
    return f"{about['name']}{extras}{what}{marker}"


def options(receipt: Receipt, itself: Path) -> Iterator[str]:
    """What `uv tool install` is told to install the wheel or the clone `itself` as before."""
    if receipt.python:
        yield from ("--python", receipt.python)
    for other in receipt.others:
        yield from (
            ("--with-editable", other["editable"]) if "editable" in other else ("--with", _requirement(other))
        )
    if itself.is_dir():
        extras = f"[{','.join(receipt.itself['extras'])}]" if receipt.itself.get("extras") else ""
        yield from ("--editable", f"{itself}{extras}")
    else:
        yield _requirement({"name": ITSELF, "extras": receipt.itself.get("extras"), "path": str(itself)})
