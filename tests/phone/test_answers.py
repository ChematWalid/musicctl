"""The same data as XML and as JSON."""

from __future__ import annotations

import json
from typing import Any
from xml.etree import ElementTree

import pytest

from musicctl.phone.answers import answer
from musicctl.phone.params import MAX_FIELDS, Params
from musicctl.phone.refusal import Refusal
from tests.phone.asking import XML

SONGS = {
    "playlist": {"name": 'A & "B" <c>', "public": False, "entry": [{"id": "1"}, {"id": "2", "year": None}]}
}


def in_xml(data: dict[str, Any]) -> ElementTree.Element:
    return ElementTree.fromstring(answer("xml", data).body)


def in_json(data: dict[str, Any]) -> Any:
    return json.loads(answer("json", data).body)["subsonic-response"]


def test_a_list_is_one_element_for_each_and_what_is_unknown_is_left_out() -> None:
    [playlist] = in_xml(SONGS)
    assert playlist.attrib == {"name": 'A & "B" <c>', "public": "false"}
    assert [entry.attrib for entry in playlist] == [{"id": "1"}, {"id": "2"}]
    assert in_json(SONGS)["playlist"]["entry"] == [{"id": "1"}, {"id": "2"}]


def test_a_text_stands_inside_of_its_element() -> None:
    data = {"lyrics": {"title": "One", "value": "First\nSecond"}, "ignoredArticles": ["The", "El"]}
    root = in_xml(data)
    assert root.findtext(f"{XML}lyrics") == "First\nSecond"
    assert [e.text for e in root.findall(f"{XML}ignoredArticles")] == ["The", "El"]
    assert in_json(data)["lyrics"]["value"] == "First\nSecond"


@pytest.mark.parametrize("name", ["\x00a\x0b", "\ufffea", "\udcffa", "\x1ba"])
def test_what_xml_cannot_hold_does_not_break_it(name: str) -> None:
    [song] = in_xml({"song": {"title": name}})
    assert song.get("title") == "a"
    assert in_json({"song": {"title": name}})


@pytest.mark.parametrize("form", ["", "jsonp", "XML"])
def test_an_unknown_form_is_xml(form: str) -> None:
    assert answer(form, {}).kind.startswith("text/xml")


def test_numbers_that_are_none_or_too_large() -> None:
    params = Params("a=7&b=-1&c=99999999999999999999&d=x&e=²&f=900&g=&n=500000")
    assert [params.number(name, 3, 500) for name in "abcdefghn"] == [7, 3, 3, 3, 3, 500, 3, 3, 3]


def test_a_request_with_too_many_parameters_is_refused() -> None:
    with pytest.raises(Refusal):
        Params("&".join("id=1" for _ in range(MAX_FIELDS + 1)))
