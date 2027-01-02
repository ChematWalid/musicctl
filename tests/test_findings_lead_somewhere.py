"""Each finding of `tarab doctor` has a next step: an action, a repair, a song with its ways, or a sentence."""

from __future__ import annotations

import ast
import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.lock import library_lock
from tarab.health import binaries, playlist_links
from tarab.settings.table import find
from tarab.ui.plural import some

HEALTH = Path(__file__).parent.parent / "tarab" / "health"
WAYS = {"action", "advice", "song", "fixable"}
FIXABLE_AT = 4
"""Where `fixable` is among the arguments without a name."""

type Doctor = Callable[..., Any]


def dead_ends(source: str) -> Iterator[str]:
    """The findings that are made without a way on."""
    for call in ast.walk(ast.parse(source)):
        if not isinstance(call, ast.Call) or ast.unparse(call.func) != "Finding":
            continue
        given = [k.value for k in call.keywords if k.arg in WAYS] + call.args[FIXABLE_AT : FIXABLE_AT + 1]
        if not any(not isinstance(it, ast.Constant) or it.value for it in given):
            yield ast.unparse(call)


def test_no_check_makes_a_finding_without_a_next_step() -> None:
    found = {
        f"{path.name}: {call}" for path in HEALTH.glob("*.py") for call in dead_ends(path.read_text("utf-8"))
    }
    assert found == set(), (
        "Give it an `action` (tarab/actions.py), or `advice`: a sentence with the next step."
    )


def test_a_dead_end_is_noticed() -> None:
    assert list(dead_ends("Finding(self.name, 'info', 'Odd.')"))
    assert list(dead_ends("Finding(self.name, 'info', 'Odd.', 'x', False, action='')"))
    assert not list(dead_ends("Finding(self.name, 'info', 'Odd.', 'x', True)"))
    assert not list(dead_ends("Finding(self.name, 'info', 'Odd.', advice=ADVICE)"))


@pytest.fixture
def doctor(cfg: MusicConfig, capsys: pytest.CaptureFixture[str]) -> Doctor:
    """Runs one check, and returns its only finding, or with `text` what a terminal shows."""

    def run(check: str, text: bool = False) -> Any:
        capsys.readouterr()
        main(["-c", str(cfg.path), *([] if text else ["--json"]), "doctor", "--only", check])
        shown = capsys.readouterr().out
        if text:
            return shown
        [finding] = json.loads(shown)["data"]["findings"]
        return finding

    return run


def test_duplicates_lead_to_their_comparison(cfg: MusicConfig, doctor: Doctor) -> None:
    (cfg.tracks_dir / "Alpha - One (1).mp3").write_bytes(b"again")
    found = doctor("duplicates")
    assert found["action"] == "find_duplicates" and found["advice"]
    shown = doctor("duplicates", text=True).splitlines()
    assert shown[1:3] == [f"  {found['advice']}", "  tarab duplicates"]


def test_a_held_library_leads_to_what_runs(cfg: MusicConfig, doctor: Doctor) -> None:
    with library_lock(cfg.state_dir, timeout=0):
        assert doctor("lock")["action"] == "show_activity"


def test_a_folder_that_is_gone_leads_to_its_disk(cfg: MusicConfig, doctor: Doctor) -> None:
    for song in cfg.tracks_dir.iterdir():
        song.unlink()
    cfg.tracks_dir.rmdir()
    assert doctor("playlist-entries")["action"] == "connect_disk"


def test_a_setting_that_is_wrong_is_named(
    cfg: MusicConfig, doctor: Doctor, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its key is one that the settings know."""
    assert cfg.path is not None
    text = cfg.path.read_text(encoding="utf-8").replace('"hardlink"', '"hardlnk"')
    cfg.path.write_text(f"{text}\n[sinks.mpd]\nenabled = true\n", encoding="utf-8")
    monkeypatch.setattr(binaries, "find_program", lambda _name: None)
    monkeypatch.setattr(binaries, "PROGRAMS", {})
    for check, key in (("playlist-links", "sync.link_mode"), ("binaries", "sinks.mpd.enabled")):
        found = doctor(check)
        assert (found["action"], found["setting"]) == ("edit_settings", key)
        assert find(key) is not None


def test_findings_are_told_in_plain_sentences(cfg: MusicConfig, doctor: Doctor) -> None:
    (cfg.tracks_dir / "Alpha - One (1).mp3").write_bytes(b"again")
    names = "Alpha - One (1).mp3 | Alpha - One.mp3"
    found = doctor("duplicates")
    assert (found["message"], found["subject"]) == (f"These files may be the same song: {names}", names)
    assert doctor("orphans")["message"].startswith("5 songs are in no playlist: ")
    with library_lock(cfg.state_dir, timeout=0):
        told = doctor("lock")["message"]
    assert (
        told == f"Something is changing the library now (process {os.getpid()}). Check again when it is done."
    )


def test_what_is_wrong_with_the_folder_of_a_playlist_is_counted() -> None:
    told = playlist_links._told
    assert told({"a"}, {"b", "c"}, {"d"}) == "1 link is missing, 2 do not belong there, 1 leads nowhere"
    assert told(set(), set(), {"d", "e"}) == "2 links lead nowhere"
    assert some(["a", "b", "c"]) == "a, b, c" and some(["a", "b", "c", "d", "e"]) == "a, b, c and 2 more"
