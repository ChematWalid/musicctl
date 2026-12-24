"""The recommendation playlist of each day, and the timer that makes it: no network, no systemd."""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from musicctl.app import open_app
from musicctl.cli import main
from musicctl.commands import recommend_daily
from musicctl.core.activity import ActivityLog
from musicctl.core.config import MusicConfig, load_config
from musicctl.core.daily_names import daily_name, is_daily
from musicctl.core.models import TrackResult
from musicctl.core.snapshots import Snapshots
from musicctl.core.store import PlaylistStore
from musicctl.ops import tracks
from musicctl.platform.posix.timers import quoted
from musicctl.services import daily, daily_runs, recommend
from tests.conftest import TIMERS, executable, on_linux

MONDAY = datetime(2026, 12, 21, 23, 59)
URL = "https://music.youtube.com/watch?v="


def run(sandbox: Path, *args: str) -> int:
    return main(["-c", str(sandbox / "config.toml"), *args])


class Radio:
    """YouTube Music and the downloads. Every answer has the same `songs`."""

    def __init__(self, cfg: MusicConfig) -> None:
        self.cfg = cfg
        self.songs = [f"Song {i}" for i in range(30)]
        self.seeds: list[list[str]] = []
        self.downloads: list[str] = []
        self.offline = False
        self.now = MONDAY

    def ask(self, script: Path, text: str, what: str) -> list[dict[str, Any]]:
        self.seeds.append([seed["text"] for seed in json.loads(text)])
        return [
            {"artist": "New", "title": t, "video_id": "", "url": f"{URL}{i:011d}", "seed": "x"}
            for i, t in enumerate(self.songs)
        ]

    def download(self, cfg: MusicConfig, query: str, artist: str, title: str, **options: Any) -> TrackResult:
        assert query.startswith(URL)
        name = f"{artist} - {title}"
        if self.offline:
            raise RuntimeError("no network")
        self.downloads.append(name)
        path = self.cfg.tracks_dir / f"{name}.mp3"
        path.write_bytes(b"ID3")
        return TrackResult(path, name, 100)


@pytest.fixture
def radio(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> Radio:
    radio = Radio(cfg)

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return radio.now

    monkeypatch.setattr(recommend, "run_json_helper", radio.ask)
    monkeypatch.setattr(tracks, "resolve_and_download", radio.download)
    monkeypatch.setattr(recommend_daily, "datetime", Clock)
    return radio


@pytest.fixture
def store(sandbox: Path, cfg: MusicConfig) -> PlaylistStore:
    """The library with the playlist Mix, whose songs are the seeds."""
    for name in ("Alpha - One", "Beta - Two", "Gamma - Three", "Delta - Four"):
        assert run(sandbox, "-q", "add", str(cfg.tracks_dir / f"{name}.mp3"), "-p", "Mix") == 0
    return open_app(cfg).store


def days(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> Any:
    capsys.readouterr()
    assert run(sandbox, "--json", "recommend", "days") == 0
    return json.loads(capsys.readouterr().out)["data"]


def test_a_playlist_for_today_says_when_and_why(
    sandbox: Path, cfg: MusicConfig, store: PlaylistStore, radio: Radio, capsys: pytest.CaptureFixture[str]
) -> None:
    """Midnight comes with the window open."""
    before = days(sandbox, capsys)
    assert (before["due"], before["mode"], before["size"], before["days"]) == (True, "ask", 20, [])
    assert run(sandbox, "--json", "recommend", "--daily") == 0
    made = json.loads(capsys.readouterr().out)["data"]
    assert made["downloaded"] == 20 and made["playlists"] == ["Monday Recommendation"]
    assert made["daily"]["made_on"] == "2026-12-21" and made["daily"]["today"] is True
    assert made["daily"]["reason"].startswith("Based on ") and len(made["daily"]["seeds"]) == 4
    after = days(sandbox, capsys)
    assert after["due"] is False and after["days"] == [made["daily"]]
    assert after["last_run"]["state"] == "done"
    radio.now += timedelta(minutes=2)
    after = days(sandbox, capsys)
    assert after["due"] is True and after["days"][0]["today"] is False


def test_last_weeks_monday_is_not_todays(store: PlaylistStore) -> None:
    """An older musicctl made the playlist without noting it."""
    store.save("Monday Recommendation", store.load("Mix"))
    file = store.index_path("Monday Recommendation")
    for made, due in ((MONDAY, False), (MONDAY - timedelta(days=7), True)):
        os.utime(file, (made.timestamp(), made.timestamp()))
        assert daily.is_due(store, MONDAY) is due
        [found] = daily.daily_playlists(store)
        assert (found.made_on, found.reason, found.tracks) == (made.date(), "", 4)
    assert daily.is_due(store, MONDAY + timedelta(days=1))


def test_a_playlist_that_was_changed_later_keeps_its_weekday(
    sandbox: Path, store: PlaylistStore, radio: Radio, capsys: pytest.CaptureFixture[str]
) -> None:
    store.save("Monday Recommendation", store.load("Mix"))
    changed = (MONDAY + timedelta(days=1)).timestamp()
    os.utime(store.index_path("Monday Recommendation"), (changed, changed))
    [day] = days(sandbox, capsys)["days"]
    assert (day["weekday"], day["made_on"]) == ("Monday", "2026-12-21")


def test_if_due_downloads_once(sandbox: Path, store: PlaylistStore, radio: Radio) -> None:
    assert run(sandbox, "-q", "recommend", "--daily", "--if-due") == 0
    assert run(sandbox, "-q", "recommend", "--daily", "--if-due") == 0
    assert len(radio.downloads) == 20 and len(radio.seeds) == 1
    assert run(sandbox, "-q", "recommend", "--daily") == 0
    assert len(radio.seeds) == 2


def test_two_runs_at_once_download_once(sandbox: Path, store: PlaylistStore, radio: Radio) -> None:
    """The fixture undoes the change."""
    barrier, ask = threading.Barrier(2, timeout=10), radio.ask

    def together(*args: Any, **options: Any) -> Any:
        """Both have seen that it is due before one goes on."""
        found = ask(*args, **options)
        barrier.wait()
        return found

    recommend.run_json_helper = together  # type: ignore[assignment]
    codes: list[int] = []
    command = ("-q", "--lock-timeout", "30", "recommend", "--daily", "--if-due")
    threads = [threading.Thread(target=lambda: codes.append(run(sandbox, *command))) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert codes == [0, 0] and len(radio.downloads) == 20


def test_songs_and_seeds_change_from_day_to_day(
    sandbox: Path, cfg: MusicConfig, store: PlaylistStore, radio: Radio
) -> None:
    """
    A song may be recommended this week and not be in the library any more. What was recommended long ago
    may come again.
    """
    for i in range(12):
        (cfg.tracks_dir / f"Seed{i} - S.mp3").write_bytes(b"ID3")
        assert run(sandbox, "-q", "add", str(cfg.tracks_dir / f"Seed{i} - S.mp3"), "-p", "Mix") == 0
    assert run(sandbox, "-q", "recommend", "--daily", "--size", "10") == 0
    for file in cfg.tracks_dir.glob("New - *"):
        file.unlink()
    radio.now += timedelta(days=1)
    assert run(sandbox, "-q", "recommend", "--daily", "--size", "10") == 0
    assert len(set(radio.downloads)) == 20
    assert not set(radio.seeds[0]) & set(radio.seeds[1])
    radio.now += timedelta(days=8)
    assert run(sandbox, "-q", "recommend", "--daily", "--size", "30") == 0
    assert "New - Song 0" in radio.downloads[20:]


def test_a_renamed_playlist_is_the_users(sandbox: Path, store: PlaylistStore, radio: Radio) -> None:
    assert run(sandbox, "-q", "recommend", "--daily") == 0
    songs = store.load("Monday Recommendation")
    assert run(sandbox, "-q", "playlist", "rename", "Monday Recommendation", "Best of Monday") == 0
    radio.now += timedelta(days=7)
    radio.songs = ["Other"]
    assert run(sandbox, "-q", "recommend", "--daily") == 0
    assert store.load("Best of Monday") == songs and len(store.load("Monday Recommendation")) == 1


def test_last_weeks_playlist_can_be_brought_back(sandbox: Path, store: PlaylistStore, radio: Radio) -> None:
    assert run(sandbox, "-q", "recommend", "--daily") == 0
    songs = store.load("Monday Recommendation")
    radio.now, radio.songs = radio.now + timedelta(days=7), ["Other"]
    assert run(sandbox, "-q", "recommend", "--daily") == 0
    assert run(sandbox, "-q", "undo", "Monday Recommendation") == 0
    assert store.load("Monday Recommendation") == songs


def test_only_as_many_as_wanted_stay(
    sandbox: Path, cfg: MusicConfig, store: PlaylistStore, radio: Radio
) -> None:
    """`undo` brings the old one back."""
    with (sandbox / "config.toml").open("a") as file:
        file.write("\n[recommend]\ndaily_keep = 2\ndaily_size = 3\n")
    for _ in range(3):
        assert run(sandbox, "-q", "recommend", "--daily") == 0
        radio.now += timedelta(days=1)
    assert [d.weekday for d in daily.daily_playlists(store)] == ["Wednesday", "Tuesday"]
    assert Snapshots(cfg.state_dir).list("Monday Recommendation")


def test_a_failed_run_leaves_the_reason(
    sandbox: Path, store: PlaylistStore, radio: Radio, capsys: pytest.CaptureFixture[str]
) -> None:
    radio.offline = True
    assert run(sandbox, "-q", "recommend", "--daily") == 1
    found = days(sandbox, capsys)
    assert found["due"] and found["days"] == []
    assert found["last_run"]["state"] == "failed"
    assert found["last_run"]["error"] == "None of the 20 songs could be downloaded."


def test_without_any_music_it_says_what_to_do(
    sandbox: Path, radio: Radio, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sandbox, "recommend", "--daily") == 1
    assert "Say what you like, or play some music" in capsys.readouterr().err


def test_a_dry_run_downloads_nothing(
    sandbox: Path, cfg: MusicConfig, store: PlaylistStore, radio: Radio
) -> None:
    """The fixture undoes the change."""

    def download(cfg: MusicConfig, title: str, dry_run: bool, **options: Any) -> TrackResult:
        assert dry_run
        return TrackResult(cfg.tracks_dir / f"{title}.mp3", title, 0)

    tracks.resolve_and_download = download  # type: ignore[assignment]
    assert run(sandbox, "-q", "-n", "recommend", "--daily") == 0
    assert daily.daily_playlists(store) == [] and not (cfg.state_dir / daily_runs.FILENAME).exists()


@pytest.mark.parametrize("line", ['daily = "yes"', "daily_keep = 0", "daily_keep = 8", "daily_size = 0"])
def test_settings_that_mean_nothing(sandbox: Path, line: str) -> None:
    with (sandbox / "config.toml").open("a") as file:
        file.write(f"\n[recommend]\n{line}\n")
    with pytest.raises(ValueError, match="Config key recommend"):
        daily.settings(load_config(sandbox / "config.toml"))
    assert run(sandbox, "recommend", "days") != 0


def test_names_do_not_depend_on_the_language() -> None:
    assert daily_name(MONDAY.date()) == "Monday Recommendation"
    assert is_daily("Monday Recommendation")
    assert not is_daily("Monday Recommendation (2)") and not is_daily("Recommendation")
    assert "strftime" not in Path(daily.__file__).read_text()


SYSTEMCTL = """#!{python}
import pathlib, sys
folder = pathlib.Path("{folder}")
args = [a for a in sys.argv[1:] if a != "--user"]
with (folder / "asked").open("a") as f:
    f.write(" ".join(args) + "\\n")
state = folder / "on"
if (folder / "gone").exists():
    sys.exit("Failed to get properties: Process org.freedesktop.systemd1 exited with status 1")
if (folder / "refuse").exists() and "--property=Version" not in args:
    sys.exit("Unit is masked")
if args[0] == "enable":
    state.touch()
elif args[0] == "disable":
    state.unlink(missing_ok=True)
elif args[0] == "show" and args[1].endswith(".timer"):
    print("UnitFileState=" + ("enabled" if state.exists() else "disabled"))
    print("NextElapseUSecRealtime=" + ("@1790000000" if state.exists() else ""))
    print("LastTriggerUSec=" + ("@1780000000" if state.exists() else "n/a"))
elif args[0] == "show":
    done = (folder / "worked").exists()
    print("Result=success\\nActiveState=inactive" if done else "Result=exit-code\\nActiveState=failed")
"""


@pytest.fixture
def systemctl(sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with a fake `systemctl` in PATH, what it was `asked`, and whether the timer is `on`."""
    if sys.platform == "win32":
        pytest.skip(TIMERS)
    folder = sandbox / "bin"
    folder.mkdir()
    program = folder / "systemctl"
    program.write_text(SYSTEMCTL.format(python=sys.executable, folder=folder))
    executable(program)
    monkeypatch.setenv("PATH", str(folder))
    return folder


def units() -> dict[str, str]:
    folder = Path("~/.config/systemd/user").expanduser()
    return {str(path.relative_to(folder)): path.read_text() for path in folder.rglob("*") if path.is_file()}


def test_the_timer_is_written_turned_on_and_removed(
    sandbox: Path, systemctl: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nothing is written before somebody asks for it. It keeps its time."""
    assert run(sandbox, "--json", "timer", "status", "daily") == 0
    assert json.loads(capsys.readouterr().out)["data"]["enabled"] is False
    assert units() == {}
    assert run(sandbox, "--json", "timer", "enable", "daily", "--at", "07:30") == 0
    now = json.loads(capsys.readouterr().out)["data"]
    assert (now["enabled"], now["own"], now["at"], now["ok"]) == (True, False, "07:30", False)
    assert datetime.fromisoformat(now["next"]).timestamp() == 1790000000
    written = units()
    assert written.keys() == {"musicctl-daily-recommend.service", "musicctl-daily-recommend.timer"}
    service, timer = written["musicctl-daily-recommend.service"], written["musicctl-daily-recommend.timer"]
    assert "recommend --daily --if-due" in service and f'"-c" "{sandbox}/config.toml"' in service
    assert "OnCalendar=*-*-* 07:30:00" in timer and "Persistent=true" in timer
    assert run(sandbox, "-q", "timer", "enable", "daily") == 0
    assert units() == written
    asked = (systemctl / "asked").read_text()
    assert asked.index("daemon-reload") < asked.index("enable --now musicctl-daily-recommend.timer")
    assert run(sandbox, "-q", "timer", "disable", "daily") == 0
    assert units() == {} and not (systemctl / "on").exists()


@pytest.mark.parametrize("missing", [0, 1, 20])
def test_the_timer_and_the_log_agree_about_missing_songs(
    sandbox: Path,
    store: PlaylistStore,
    radio: Radio,
    systemctl: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing: int,
) -> None:
    calls = iter(range(100))

    def download(*args: Any, **options: Any) -> TrackResult:
        radio.offline = next(calls) < missing
        return radio.download(*args, **options)

    monkeypatch.setattr(tracks, "resolve_and_download", download)
    assert run(sandbox, "-q", "timer", "enable", "daily") == 0
    if run(sandbox, "-q", "recommend", "--daily") == 0:
        (systemctl / "worked").touch()
    state = days(sandbox, capsys)["last_run"]["state"]
    assert run(sandbox, "--json", "timer", "status", "daily") == 0
    ok = json.loads(capsys.readouterr().out)["data"]["ok"]
    assert (state, ok) == (("failed", False) if missing == 20 else ("done", True))


@pytest.mark.parametrize("broken", [True, False])
def test_the_timer_and_the_log_agree_about_a_new_user_and_a_broken_setting(
    sandbox: Path,
    radio: Radio,
    systemctl: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    broken: bool,
) -> None:
    """The system only knows that neither ended with 0. A later run of the user is not that of the timer."""
    assert run(sandbox, "-q", "timer", "enable", "daily") == 0
    if broken:
        with (sandbox / "config.toml").open("a") as file:
            file.write("\n[recommend]\ndaily_size = 0\n")
    monkeypatch.setenv("SYSTEMD_EXEC_PID", str(os.getpid()))
    assert run(sandbox, "-q", "recommend", "--daily") != 0
    monkeypatch.delenv("SYSTEMD_EXEC_PID")
    entry = ActivityLog(load_config(sandbox / "config.toml").state_dir).entries()[0]
    assert entry.command.endswith("recommend --daily")
    assert (entry.origin, entry.state) == ("timer", "failed" if broken else "done")
    assert run(sandbox, "-q", "recommend", "--daily") != 0
    capsys.readouterr()
    assert run(sandbox, "--json", "timer", "status", "daily") == 0
    now = json.loads(capsys.readouterr().out)["data"]
    assert (now["ok"], now["nothing_yet"]) == ((False, None) if broken else (None, entry.summary))
    assert run(sandbox, "timer", "status", "daily") == 0
    assert capsys.readouterr().out.rstrip().endswith("failed" if broken else "or play some music.")
    assert radio.seeds == []


def test_settings_win_over_units_of_the_user_which_are_never_changed(
    sandbox: Path, systemctl: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The empty line takes back their command, which may have a fixed number of songs."""
    folder = Path("~/.config/systemd/user").expanduser()
    folder.mkdir(parents=True)
    contrib = Path(__file__).parent.parent / "contrib" / "systemd"
    for name in ("musicctl-daily-recommend.service", "musicctl-daily-recommend.timer"):
        (folder / name).write_text((contrib / name).read_text())
    mine = units()
    service, timer = (f"musicctl-daily-recommend.{kind}.d/musicctl.conf" for kind in ("service", "timer"))
    assert run(sandbox, "--json", "timer", "enable", "daily") == 0
    assert json.loads(capsys.readouterr().out)["data"]["own"] is True
    added = units()
    assert added.keys() - mine.keys() == {service}, "their schedule stays until a time is chosen"
    assert "[Service]\nExecStart=\nExecStart=" in added[service] and "--daily --if-due\n" in added[service]
    for at in ("07:30", "21:05"):
        assert run(sandbox, "--json", "timer", "enable", "daily", "--at", at) == 0
        assert json.loads(capsys.readouterr().out)["data"]["at"] == at
        assert f"[Timer]\nOnCalendar=\nRandomizedDelaySec=0\nOnCalendar=*-*-* {at}:00\n" in units()[timer]
    assert {name: text for name, text in units().items() if name in mine} == mine
    assert run(sandbox, "-q", "timer", "disable", "daily") == 0
    assert units() == mine and not (systemctl / "on").exists()
    assert not list(folder.glob("*.d"))


def test_other_additions_of_the_user_stay(sandbox: Path, systemctl: Path) -> None:
    folder = Path("~/.config/systemd/user").expanduser()
    theirs = folder / "musicctl-daily-recommend.timer.d" / "mine.conf"
    theirs.parent.mkdir(parents=True)
    theirs.write_text("[Timer]\nPersistent=false\n")
    (folder / "musicctl-daily-recommend.timer").write_text("[Timer]\nOnCalendar=06:15\n")
    mine = units()
    assert run(sandbox, "-q", "timer", "enable", "daily", "--at", "07:30") == 0
    assert run(sandbox, "-q", "timer", "disable", "daily") == 0
    assert units() == mine


@on_linux(TIMERS)
def test_what_goes_wrong_with_systemd_is_said(
    sandbox: Path, systemctl: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for at in ("7:30", "24:00", "07:30\nExecStart=x"):
        assert run(sandbox, "timer", "enable", "daily", "--at", at) == 2
    assert run(sandbox, "timer", "disable", "daily", "--at", "07:30") == 2
    (systemctl / "refuse").touch()
    assert run(sandbox, "timer", "enable", "daily") == 1
    assert "systemd refused: Unit is masked" in capsys.readouterr().err


@on_linux(TIMERS)
@pytest.mark.parametrize("missing", ["systemd does not run", "there is no systemctl"])
@pytest.mark.parametrize(
    ("name", "instead"),
    [
        ("daily", "`musicctl recommend --daily` makes"),
        ("watch", "`musicctl watch` counts as long as it runs."),
    ],
)
def test_where_no_systemd_runs_that_is_said_and_what_to_do(
    sandbox: Path,
    systemctl: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing: str,
    name: str,
    instead: str,
) -> None:
    """As in a container or WSL. What systemctl said is only told with `-v`, and nothing is written."""
    (systemctl / "gone").touch()
    if missing == "there is no systemctl":
        monkeypatch.setenv("PATH", "/nonexistent")
    for action in ("status", "enable"):
        capsys.readouterr()
        assert run(sandbox, "--json", "-v", "timer", action, name) == 1
        shown = capsys.readouterr()
        answer = json.loads(shown.out)
        message = answer["error"]["message"]
        assert message.startswith(f"This needs systemd, which does not run here. {instead}")
        assert "freedesktop" not in shown.out
        told = [line for line in shown.err.splitlines() if "freedesktop" in line]
        assert bool(told) is (missing == "systemd does not run")
        assert all(line.startswith("DEBUG: ") for line in told)
        if action == "status":
            assert (answer["data"]["possible"], answer["data"]["enabled"]) == (False, False)
    assert units() == {}


def test_paths_are_one_word_for_systemd() -> None:
    assert quoted('/a b/50% "x"$') == '"/a b/50%% \\"x\\"$$"'
