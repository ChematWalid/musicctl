"""
Answers of the Subsonic API as XML and as JSON.

Both are made from the same data. In XML, a plain value is an attribute, a dict is an element, and a list is one
element for each of its items; `TEXT` is what stands inside of an element.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree

from .. import __version__
from .refusal import Refusal

API_VERSION = "1.16.1"
NAMESPACE = "http://subsonic.org/restapi"
ROOT = "subsonic-response"
TEXT = "value"
NOT_IN_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")

type Data = Mapping[str, Any]


@dataclass(frozen=True)
class Answer:
    """A body, and what it is."""

    kind: str
    body: bytes


def _about(status: str) -> dict[str, Any]:
    return {
        "status": status,
        "version": API_VERSION,
        "type": "musicctl",
        "serverVersion": __version__,
        "openSubsonic": True,
    }


def _plain(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    return NOT_IN_XML.sub("", str(value))


def _fill(element: ElementTree.Element, data: Data) -> None:
    for name, value in data.items():
        if value is None:
            continue
        if name == TEXT:
            element.text = _plain(value)
        elif isinstance(value, Mapping | list | tuple):
            for item in [value] if isinstance(value, Mapping) else value:
                child = ElementTree.SubElement(element, name)
                _fill(child, item if isinstance(item, Mapping) else {TEXT: item})
        else:
            element.set(name, _plain(value))


def _xml(data: Data) -> Answer:
    root = ElementTree.Element(ROOT, {"xmlns": NAMESPACE})
    _fill(root, data)
    return Answer("text/xml; charset=utf-8", ElementTree.tostring(root, "utf-8", xml_declaration=True))


def _known(data: Any) -> Any:
    """`data` without what is None, which XML does not have either."""
    if isinstance(data, Mapping):
        return {name: _known(value) for name, value in data.items() if value is not None}
    return [_known(item) for item in data] if isinstance(data, list | tuple) else data


def _json(data: Data) -> Answer:
    text = json.dumps({ROOT: _known(data)}, ensure_ascii=False)
    return Answer("application/json; charset=utf-8", text.encode("utf-8", "replace"))


FORMATS: dict[str, Callable[[Data], Answer]] = {"xml": _xml, "json": _json}
DEFAULT_FORMAT = "xml"


def answer(form: str, data: Data) -> Answer:
    """What was asked for, in the format `form`; one that musicctl does not know is XML."""
    return FORMATS.get(form, _xml)(_about("ok") | dict(data))


def refused(form: str, why: Refusal) -> Answer:
    """The same for a request that is not carried out."""
    error = {"code": why.code, "message": why.message}
    return FORMATS.get(form, _xml)(_about("failed") | {"error": error})
