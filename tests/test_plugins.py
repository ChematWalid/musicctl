"""User plugin directory: loading, refusing, undoing, switching off, and the documented example."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import musicctl
from musicctl import plugins
from musicctl.cli import main
from musicctl.commands.extension_points import FIELDS, GENRE_PROVIDERS, REGISTRIES
from musicctl.core.config import load_config
from musicctl.tagging.genres import tag_genres
from tests.conftest import MODES, on_linux

REPO = Path(__file__).parent.parent
FIELD = "from musicctl.query.expr import FIELDS, Field\nFIELDS.register({!r}, Field('flag', lambda c, ctx: True, 'x'))\n"


@pytest.fixture(autouse=True)
def fresh_process(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test loads plugins as a new process would, and leaves the registries as they were."""
    before = [(registry, dict(registry.items())) for registry, _type in REGISTRIES]
    monkeypatch.setattr(plugins, "_plugins", None)
    yield
    for registry, items in before:
        registry.restore(items)


@pytest.fixture
def directory() -> Path:
    """The (isolated) plugin directory."""
    path = plugins.plugins_dir()
    path.mkdir(mode=0o755)
    return path


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o644)
    return path


def listing(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict]:
    code = main(["-c", str(sandbox / "config.toml"), "--json", "plugins"])
    return code, json.loads(capsys.readouterr().out)


def test_every_registry_is_open_to_plugins() -> None:
    source = "\n".join(p.read_text(encoding="utf-8") for p in Path(musicctl.__file__).parent.rglob("*.py"))
    groups = set(re.findall(r'= Registry\(\s*"[^"]+", "(musicctl\.\w+)"', source))
    assert len(groups) >= 11
    assert {registry.entry_point_group for registry, _type in REGISTRIES} == groups


def test_builtins_match_the_type_their_registry_requires() -> None:
    for registry, wanted in REGISTRIES:
        assert all(isinstance(item, wanted) for _name, item in registry.items()), registry.kind


def test_documented_example_works(sandbox: Path) -> None:
    """Runs the exact code block of docs/GUIDE.md in a real process."""
    guide = (REPO / "docs" / "GUIDE.md").read_text(encoding="utf-8")
    [example] = re.findall(r"plugins/mine\.py`:\n\n```python\n(.*?)```", guide, re.DOTALL)
    home = sandbox / "home"
    plugin_dir = home / (".config" if sys.platform != "win32" else "AppData/Roaming") / "musicctl/plugins"
    plugin_dir.mkdir(parents=True, mode=0o755)
    write(plugin_dir / "mine.py", example)
    for name in ("Alpha - Two (Live)", "Alpha - Three"):
        (sandbox / "Tracks" / f"{name}.mp3").write_bytes(b"ID3fake")
    (sandbox / "Tracks" / "Beta - Two.mp3").write_bytes(b"\xff\xfb fake audio")
    (home / "Lyrics").mkdir()
    write(home / "Lyrics" / "Beta - Two.lrc", "[00:01.00]from the folder\n")
    with (sandbox / "config.toml").open("a", encoding="utf-8") as f:
        f.write('\n[lyrics]\nline_sources = ["folder"]\nword_sources = []\n')

    def run(*args: str) -> dict:
        done = subprocess.run(
            [sys.executable, "-m", "musicctl", "-c", str(sandbox / "config.toml"), "--json", *args],
            env={
                **os.environ,
                "HOME": str(home),
                "USERPROFILE": str(home),
                "APPDATA": str(home / "AppData/Roaming"),
            },
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    assert run("plugins")["data"]["files"] == [
        {
            "file": "mine.py",
            "problem": "",
            "adds": {
                "filter field": ["live"],
                "pipeline stage": ["one-per-artist"],
                "lyric source": ["folder"],
            },
        }
    ]
    live = run("library | where live:yes")["data"]["tracks"]
    assert [t["title"] for t in live] == ["Two (Live)"]
    run("library | one-per-artist | add Sampler")
    sampler = (sandbox / "Playlists" / "Sampler.m3u8").read_text(encoding="utf-8")
    assert sampler.count("../Tracks/") == 4 and sampler.count("../Tracks/Alpha") == 1
    assert run("lyrics", "fix")["data"]["fetched"] == 1
    assert b"from the folder" in (sandbox / "Tracks" / "Beta - Two.mp3").read_bytes().replace(b"\0", b"")
    assert not (plugin_dir / "__pycache__").exists()


def test_plugin_command_runs(sandbox: Path, directory: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write(
        directory / "hello.py",
        "from musicctl.commands import CommandSpec\n"
        "from musicctl.commands.base import register\n"
        "def run(ctx):\n    ctx.out.emit({}, 'hello')\n    return 0\n"
        "register(CommandSpec('hello', 'Say hello', lambda p: None, run, mutates=False))\n",
    )
    assert main(["-c", str(sandbox / "config.toml"), "hello"]) == 0
    assert capsys.readouterr().out == "hello\n"


def test_configured_genre_provider_is_used_by_default(
    sandbox: Path, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(
        directory / "genres.py",
        "from musicctl.tagging import GENRE_PROVIDERS\n"
        "class Mine:\n"
        "    name, min_interval = 'mine', 0.0\n"
        "    def configured(self, cfg): return True\n"
        "    def artist_genres(self, cfg, artist): return ['plugin genre']\n"
        "GENRE_PROVIDERS.register('mine', Mine())\n",
    )
    assert not plugins.load_user_plugins(None, check=lambda: None).problems
    off = type("Off", (), {"configured": lambda self, cfg: False})()
    monkeypatch.setitem(GENRE_PROVIDERS._items, "musicbrainz", off)
    report = tag_genres(load_config(sandbox / "config.toml"), dry_run=True)
    assert report.tagged == 4


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        ("\nraise RuntimeError('boom')\n", "line 4: RuntimeError: boom"),
        ("\nimport sys; sys.exit(3)\n", "SystemExit: 3"),
        ("\ndef broken(:\n", "SyntaxError"),
        ("FIELDS.register('artist', None)\n", "Duplicate filter field name: 'artist'"),
        ("FIELDS.register('other', 'text')\n", "'other' must be an instance of Field"),
        (
            "from musicctl.sinks import SINKS\nclass S:\n    name = 's'\nSINKS.register('s', S())\n",
            "sink 's' must be an instance of Sink",
        ),
        (
            "from musicctl.commands import COMMANDS, CommandSpec\n"
            "COMMANDS.register('x', CommandSpec('x', 'x', lambda p: None, print, aliases=('q',)))\n",
            "conflicting subparser",
        ),
        (
            "from musicctl.commands import COMMANDS, CommandSpec\n"
            "COMMANDS.register('x', CommandSpec('x', '100% broken', lambda p: None, print))\n",
            "",
        ),
    ],
)
def test_broken_plugin_is_undone_and_only_warns(
    sandbox: Path, directory: Path, capsys: pytest.CaptureFixture[str], code: str, reason: str
) -> None:
    write(directory / "a_broken.py", FIELD.format("halfway") + code)
    write(directory / "b_good.py", FIELD.format("fine"))
    exit_code, out = listing(sandbox, capsys)
    broken, good = out["data"]["files"]
    assert exit_code == 1
    assert reason in broken["problem"] and broken["problem"]
    assert broken["adds"] == {} and good["adds"] == {"filter field": ["fine"]}
    assert out["meta"]["warnings"] == [f"Plugin {directory / 'a_broken.py'} not loaded: {broken['problem']}"]
    assert "halfway" not in FIELDS.names()
    assert main(["-c", str(sandbox / "config.toml"), "list"]) == 0


def test_unknown_command_still_reports_the_broken_plugin(
    directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(directory / "cmd.py", "raise RuntimeError('boom')\n")
    with pytest.raises(SystemExit):
        main(["mine"])
    assert "cmd.py not loaded: line 1: RuntimeError: boom" in capsys.readouterr().err


@on_linux(MODES)
@pytest.mark.parametrize("mode", [0o775, 0o757, 0o1777])
def test_directory_writable_by_others_is_refused(
    sandbox: Path, directory: Path, capsys: pytest.CaptureFixture[str], mode: int
) -> None:
    write(directory / "a.py", FIELD.format("never"))
    directory.chmod(mode)
    code, out = listing(sandbox, capsys)
    assert code == 1 and out["data"]["state"] == "refused"
    assert "writable by other users" in out["meta"]["warnings"][0]
    assert "never" not in FIELDS.names()


@on_linux(MODES)
def test_writable_parent_or_link_target_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "shared" / "plugins"
    real.mkdir(parents=True)
    (tmp_path / "link").symlink_to(real)
    assert plugins.untrusted(tmp_path / "link") == ""
    real.parent.chmod(0o777)
    assert "shared is writable" in plugins.untrusted(real)
    assert "shared is writable" in plugins.untrusted(tmp_path / "link")


@on_linux(MODES)
def test_file_writable_by_others_is_refused(
    sandbox: Path, directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(directory / "a.py", FIELD.format("never")).chmod(0o664)
    write(directory / "b.py", FIELD.format("fine"))
    _code, out = listing(sandbox, capsys)
    bad, good = out["data"]["files"]
    assert "writable by other users" in bad["problem"] and good["adds"]
    assert "never" not in FIELDS.names()


@on_linux(MODES)
def test_file_of_another_user_is_refused(directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(directory / "a.py", "")
    if os.geteuid() == 0:
        os.chown(path, 12345, 12345)
    else:
        monkeypatch.setattr(os, "geteuid", lambda: 12345)
    assert "belongs to another user" in plugins.untrusted(path)


@pytest.mark.parametrize(
    ("setting", "state"),
    [("enabled = false", "off"), ("enabled = 'false'", "refused"), ("enabled = ", "refused")],
)
def test_config_switches_plugins_off(sandbox: Path, directory: Path, setting: str, state: str) -> None:
    write(directory / "a.py", FIELD.format("never"))
    with (sandbox / "config.toml").open("a", encoding="utf-8") as f:
        f.write(f"\n[plugins]\n{setting}\n")
    main(["plugins", "-c", str(sandbox / "config.toml")])
    assert plugins.loaded_plugins().state == state
    assert "never" not in FIELDS.names()


def test_nothing_is_loaded_from_the_current_or_config_directory(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (sandbox / "plugins").mkdir()
    write(sandbox / "plugins" / "a.py", FIELD.format("never"))
    write(sandbox / "b.py", FIELD.format("never"))
    monkeypatch.chdir(sandbox)
    assert main(["-c", "config.toml", "plugins"]) == 0
    assert plugins.loaded_plugins().state == "missing"
    assert "never" not in FIELDS.names()


def test_files_run_once_and_hidden_ones_never(sandbox: Path, directory: Path) -> None:
    runs = sandbox / "runs"
    code = f"with open({str(runs)!r}, 'a') as f: f.write(__file__ + '\\n')\n"
    for name in ("a.py", "_off.py", ".a.py", "notes.txt"):
        write(directory / name, code)
    for _ in range(2):
        assert main(["-c", str(sandbox / "config.toml"), "list"]) == 0
    assert runs.read_text(encoding="utf-8") == f"{directory / 'a.py'}\n"


def test_plugins_do_not_run_when_the_given_config_is_missing(directory: Path, tmp_path: Path) -> None:
    ran = tmp_path / "ran"
    write(directory / "p.py", f"open({str(ran)!r}, 'w').close()\n")
    assert main(["-c", str(tmp_path / "typo.toml"), "list"]) == 2
    assert not ran.exists()
