"""XSPF ("spiff") XML playlists: VLC, Strawberry, Clementine, Audacious, Foobar2000."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import FORMATS, TrackRef
from .uri import from_uri, to_uri

NS = "http://xspf.org/ns/0/"


def _text(node: ET.Element, tag: str) -> str:
    child = node.find(f"{{{NS}}}{tag}")
    return (child.text or "").strip() if child is not None else ""


class XSPFFormat:
    """XSPF version 1 (durations in milliseconds, locations as URIs)."""

    name = "xspf"
    extensions: tuple[str, ...] = (".xspf",)
    description = "XSPF (VLC, Strawberry, Clementine, Foobar2000)"

    def parse(self, text: str) -> list[TrackRef]:
        """Tracks of `<trackList>` in order."""
        root = ET.fromstring(text)
        tracks = []
        for node in root.iter(f"{{{NS}}}track"):
            ms = _text(node, "duration")
            tracks.append(
                TrackRef(
                    location=from_uri(_text(node, "location")),
                    title=_text(node, "title"),
                    artist=_text(node, "creator"),
                    album=_text(node, "album"),
                    duration=int(ms) // 1000 if ms.isdigit() else 0,
                )
            )
        return tracks

    def render(self, title: str, tracks: list[TrackRef]) -> str:
        """XSPF document with UTF-8 declaration."""
        ET.register_namespace("", NS)
        root = ET.Element(f"{{{NS}}}playlist", version="1")
        ET.SubElement(root, f"{{{NS}}}title").text = title
        track_list = ET.SubElement(root, f"{{{NS}}}trackList")
        for t in tracks:
            node = ET.SubElement(track_list, f"{{{NS}}}track")
            if t.location:
                ET.SubElement(node, f"{{{NS}}}location").text = to_uri(t.location)
            for tag, value in (("title", t.title or t.label), ("creator", t.artist), ("album", t.album)):
                if value:
                    ET.SubElement(node, f"{{{NS}}}{tag}").text = value
            if t.duration:
                ET.SubElement(node, f"{{{NS}}}duration").text = str(t.duration * 1000)
        ET.indent(root)
        return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


FORMATS.register("xspf", XSPFFormat())
