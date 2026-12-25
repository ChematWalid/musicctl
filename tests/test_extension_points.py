"""The extension points work as documented: registries, sinks, providers, commands."""

from __future__ import annotations

from pathlib import Path

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.commands import COMMANDS
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.models import PlaylistEntry
from musicctl.download.providers import provider_for
from musicctl.registry import Registry
from musicctl.sinks import SINKS


def test_registry_rejects_duplicates_and_lists_known_names() -> None:
    reg: Registry[int] = Registry("thing", "musicctl.tests.none")
    reg.register("a", 1)
    with pytest.raises(ValueError, match="Duplicate thing"):
        reg.register("a", 2)
    with pytest.raises(LookupError, match="known: a"):
        reg.get("b")


def test_every_builtin_command_is_registered() -> None:
    expected = {
        "activity",
        "add",
        "album",
        "albums",
        "artist",
        "artists",
        "auth",
        "backup",
        "batch",
        "browse",
        "completion",
        "config",
        "cover",
        "dedupe",
        "diff",
        "doctor",
        "duplicates",
        "export",
        "history",
        "home",
        "import",
        "library",
        "like",
        "liked",
        "list",
        "lyrics",
        "merge",
        "phone",
        "play",
        "player",
        "players",
        "playlist",
        "plugins",
        "pull",
        "push",
        "query",
        "recommend",
        "refresh",
        "remove",
        "restore",
        "reveal",
        "scrobble",
        "search",
        "serve",
        "setup",
        "show",
        "shuffle",
        "slice",
        "smart",
        "stats",
        "sync",
        "undo",
        "unlike",
        "tag",
        "theme",
        "timer",
        "unpin",
        "update",
        "watch",
        "wrapped",
    }
    assert set(COMMANDS.names()) == expected


def test_lock_free_commands_are_marked() -> None:
    lock_free = {n for n, spec in COMMANDS.items() if not spec.mutates}
    assert lock_free == {
        "activity",
        "album",
        "albums",
        "artist",
        "artists",
        "auth",
        "browse",
        "completion",
        "config",
        "cover",
        "diff",
        "doctor",
        "duplicates",
        "export",
        "history",
        "home",
        "library",
        "liked",
        "list",
        "lyrics",
        "phone",
        "play",
        "player",
        "players",
        "plugins",
        "push",
        "query",
        "recommend",
        "reveal",
        "scrobble",
        "search",
        "serve",
        "setup",
        "show",
        "smart",
        "stats",
        "theme",
        "timer",
        "update",
        "watch",
        "wrapped",
    }


@pytest.mark.parametrize(
    ("query", "provider"),
    [
        ("https://music.youtube.com/watch?v=x", "youtube"),
        ("https://youtu.be/x", "youtube"),
        ("https://open.spotify.com/track/x", "spotify"),
        ("Artist - Title", None),
    ],
)
def test_url_providers_claim_their_urls(query: str, provider: str | None) -> None:
    found = provider_for(query)
    assert (found.name if found else None) == provider


def test_sinks_can_be_disabled_in_config(sandbox: Path) -> None:
    cfg_path = sandbox / "config.toml"
    cfg_path.write_text(cfg_path.read_text() + "\n[sinks.mpd]\nenabled = false\n", encoding="utf-8")
    app = open_app(load_config(cfg_path))
    assert [s.name for s in app.sinks] == ["cliamp"]


class RecordingSink:
    """A third-party sink: receives every playlist write."""

    name = "recorder"
    description = "test sink"

    def __init__(self) -> None:
        self.exports: list[tuple[str, list[str]]] = []

    def default_enabled(self, cfg: MusicConfig) -> bool:
        return True

    def export(self, cfg: MusicConfig, playlist: str, entries: list[PlaylistEntry], dry_run: bool) -> None:
        self.exports.append((playlist, [e.filename for e in entries]))

    def refresh(self, cfg: MusicConfig, playlists: list[str], dry_run: bool) -> bool:
        return True

    def remove(self, cfg: MusicConfig, playlist: str, dry_run: bool) -> None:
        self.exports.append((playlist, []))


def test_new_sink_plugs_in_without_touching_commands(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sink = RecordingSink()
    monkeypatch.setitem(SINKS._items, sink.name, sink)
    track = sandbox / "Tracks" / "Alpha - One.mp3"
    assert main(["-c", str(sandbox / "config.toml"), "add", str(track), "-p", "Liked", "--no-refresh"]) == 0
    assert sink.exports == [("Liked", ["Alpha - One.mp3"])]


def test_add_without_query_is_a_usage_error(sandbox: Path) -> None:
    assert main(["-c", str(sandbox / "config.toml"), "add", "-p", "Liked"]) == 2
