"""Tests for the pin manifest and the shared library lock."""

from __future__ import annotations

from pathlib import Path

import pytest

from tarab.core.damaged import DamagedFileError
from tarab.core.lock import LibraryBusyError, library_lock
from tarab.core.manifest import load_manifest, pin_track, unpin_track
from tarab.platform.locks import take


def test_pin_unpin_roundtrip(tmp_path: Path) -> None:
    pin_track(tmp_path, "Liked", "a.mp3", "A", 10, position="start")
    assert load_manifest(tmp_path)["Liked"][0]["position"] == "start"
    assert unpin_track(tmp_path, "Liked", "a.mp3") is True
    assert load_manifest(tmp_path) == {}


def test_corrupt_manifest_raises_instead_of_being_wiped(tmp_path: Path) -> None:
    (tmp_path / "local_additions.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(DamagedFileError):
        pin_track(tmp_path, "Liked", "a.mp3", "A", 10, position="end")
    assert (tmp_path / "local_additions.json").read_text(encoding="utf-8") == "{not json"


def test_lock_times_out_when_held_elsewhere(tmp_path: Path) -> None:
    with (tmp_path / "sync.lock").open("a+") as other:
        take(other)
        with pytest.raises(LibraryBusyError), library_lock(tmp_path, timeout=0.3, poll=0.05):
            pass


def test_lock_can_be_reacquired_after_release(tmp_path: Path) -> None:
    with library_lock(tmp_path, timeout=0.1):
        pass
    with library_lock(tmp_path, timeout=0.1) as path:
        assert path.read_text(encoding="utf-8").strip().isdigit()
