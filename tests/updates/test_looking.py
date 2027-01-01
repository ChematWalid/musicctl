"""`tarab update check`, `get`, `skip` and `seen`: what GitHub is asked, what is believed, and what is remembered."""

from __future__ import annotations

import urllib.request
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from tarab import __version__
from tarab.cli import main
from tarab.core.config import MusicConfig
from tarab.core.jobs import Job
from tarab.server.service import Service
from tarab.updates import kinds, memory, release, source, with_setup
from tarab.updates.release import Release
from tarab.updates.versions import is_newer, is_version
from tests.updates.conftest import Ask
from tests.updates.releases import GUI, NEW, SETUP, WHEEL, Computer, GitHub

FIELDS = {
    *("installed", "newest", "is_newer", "skipped", "notes", "url", "published", "size", "ready", "kind"),
    *("possible", "why_not", "checked", "looked", "mode", "failed", "installed_notes", "only_gui"),
}


def files(cfg: MusicConfig) -> list[str]:
    folder = memory.folder(cfg.state_dir) / NEW
    return sorted(it.name for it in folder.iterdir()) if folder.is_dir() else []


def looked_yesterday(cfg: MusicConfig) -> None:
    yesterday = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    memory.change(cfg.state_dir, lambda known: replace(known, checked=yesterday))


def test_it_tells_all_that_the_gui_needs(update: Ask, computer: Computer, github: GitHub) -> None:
    now = update("check")["data"]
    assert now.keys() == FIELDS
    assert (now["installed"], now["newest"], now["is_newer"]) == (__version__, NEW, True)
    assert now["notes"] == "## New\n\n- A **song**[31m"
    assert now["url"] == f"https://github.com/ChematWalid/musicctl/releases/tag/v{NEW}"
    assert (now["kind"], now["possible"], now["why_not"], now["ready"]) == ("uv", True, "", False)
    assert now["size"] == len(github.files[WHEEL]) + len(github.files[f"{GUI}.tar.gz"])
    assert (now["looked"], now["mode"], now["failed"]) == (True, "ask", "")


def test_github_learns_nothing_about_the_user(update: Ask, computer: Computer, github: GitHub) -> None:
    update("get")
    known = {"Host", "Connection", "Accept-Encoding", "User-Agent"}
    assert github.asked
    for _path, headers in github.asked:
        assert headers.keys() <= known and headers["User-Agent"] == "tarab"


def test_without_a_gui_only_the_command_is_needed(update: Ask, computer: Computer) -> None:
    computer.gui.unlink()
    assert update("check")["data"]["size"] == len(b"wheel")


def test_it_looks_once_a_day_and_never_when_turned_off(update: Ask, cfg: MusicConfig, github: GitHub) -> None:
    assert update("check", "--if-due")["data"]["looked"]
    again = update("check", "--if-due")["data"]
    assert (again["looked"], again["newest"], github.names) == (False, NEW, ["latest", f"v{__version__}"])
    looked_yesterday(cfg)
    assert main(["-c", str(cfg.path), "-q", "config", "set", "update.mode", "off"]) == 0
    now = update("check", "--if-due")["data"]
    assert (now["looked"], now["mode"], len(github.asked)) == (False, "off", 2)
    assert update("check")["data"]["looked"]
    assert main(["-c", str(cfg.path), "-q", "config", "unset", "update.mode"]) == 0
    looked_yesterday(cfg)
    assert update("check", "--if-due")["data"]["looked"]


def test_the_notes_of_the_version_that_runs_are_kept_when_there_is_a_newer_one(
    update: Ask, cfg: MusicConfig, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As after an update: the newest release was {NEW}, and now that is what runs."""
    update("check")
    monkeypatch.setattr("tarab.updates.installed.__version__", NEW)
    brought = "## New\n\n- A **song**[31m"
    assert update("check", "--if-due")["data"]["installed_notes"] == brought
    github.about |= {"tag_name": "v99.0.1", "body": "Newer"}
    github.asked.clear()
    now = update("check")["data"]
    assert (now["newest"], now["notes"], now["installed_notes"]) == ("99.0.1", "Newer", brought)
    monkeypatch.setenv("TARAB_RELEASES", "http://127.0.0.1:9")
    assert update("check")["data"]["installed_notes"] == brought and github.names == ["latest"]


def test_after_an_installation_by_hand_the_notes_are_asked_for_once(
    update: Ask, cfg: MusicConfig, github: GitHub
) -> None:
    assert update("check", "--if-due")["data"]["installed_notes"] == "What this one\nbrought"
    update("check")
    assert github.names == ["latest", f"v{__version__}", "latest"]


def test_notes_that_github_does_not_have_are_asked_for_once_a_day_or_by_hand(
    update: Ask, cfg: MusicConfig, github: GitHub
) -> None:
    def asked() -> int:
        return github.names.count(f"v{__version__}")

    def a_day_later() -> None:
        yesterday = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        memory.change(cfg.state_dir, lambda known: replace(known, own=memory.Own(__version__, "", yesterday)))

    older, github.older = github.older, {}
    for _ in range(3):
        now = update("check", "--if-due")
        assert now["ok"] and now["data"]["installed_notes"] == ""
    assert asked() == 1
    a_day_later()
    update("check", "--if-due")
    assert asked() == 2
    a_day_later()
    assert main(["-c", str(cfg.path), "-q", "config", "set", "update.mode", "off"]) == 0
    update("check", "--if-due")
    assert asked() == 2
    github.older = older
    assert update("check")["data"]["installed_notes"] and asked() == 3


def test_without_a_network_only_a_look_by_hand_is_an_error(
    update: Ask, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TARAB_RELEASES", "http://127.0.0.1:9")
    never = update("check", "--if-due")
    assert never["ok"] and (never["data"]["newest"], never["data"]["checked"]) == (__version__, "")
    by_hand = update("check")
    assert by_hand["error"]["type"] == "NotReachedError" and "online?" in by_hand["error"]["message"]
    assert by_hand["data"].keys() == FIELDS


@pytest.mark.parametrize(
    "about",
    [
        {"draft": True},
        {"prerelease": True},
        {"tag_name": "v99.0.0-rc1"},
        {"tag_name": "v../../evil"},
        {"tag_name": "v\u0669.0.0"},
        {"assets": [{}]},
    ],
    ids=["draft", "prerelease", "candidate", "path", "other digits", "files without names"],
)
def test_what_is_no_release_is_refused(update: Ask, github: GitHub, about: dict[str, object]) -> None:
    github.about |= about
    refused = update("check")
    assert "no release of Tarab" in refused["error"]["message"] and not refused["data"]["is_newer"]


@pytest.mark.parametrize("answer", ["[" * 100_000, "half a name", "half a date"])
def test_an_answer_that_no_file_could_keep_is_no_release(
    update: Ask, github: GitHub, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    if answer == "half a name":
        github.files["\ud800"] = b"x"
    elif answer == "half a date":
        github.about["published_at"] = "2027-01-10\ud80008:00:00"
    else:
        monkeypatch.setattr(github, "answer", lambda path: answer.encode())
    said = update("check")
    if answer == "half a date":
        assert said["data"]["published"] == ""
    else:
        assert "no release of Tarab" in said["error"]["message"]


def test_an_older_release_is_none(update: Ask, computer: Computer, github: GitHub) -> None:
    github.about["tag_name"] = "v0.0.1"
    assert not update("check")["data"]["is_newer"]
    assert "no newer version" in update("install")["error"]["message"]
    assert computer.versions == ("old", "old")


def test_versions_are_compared_as_numbers() -> None:
    assert is_newer("0.10.0", than="0.9.9") and not is_newer("0.9.9", than="0.9.9")
    assert not any(map(is_version, ("1.0", "1.0.0.0", "01.0.0", "1.0.0\n", "", None)))


def test_notes_have_a_limit() -> None:
    assert len(release.plain("ü" * release.MOST_NOTES).encode()) == release.MOST_NOTES


@pytest.mark.parametrize(
    "place", ["https://example.org", "http://127.0.0.1:80@example.org", "http://127.0.0.2:80"]
)
def test_another_place_is_only_on_this_computer(
    update: Ask, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    monkeypatch.setenv("TARAB_RELEASES", place)
    assert update("check")["error"]["type"] == "UsageError"


@pytest.mark.parametrize("target", ["https://example.org/x", "http://github.com/x", "file:///etc/hostname"])
def test_no_answer_leads_away_from_github(update: Ask, github: GitHub, target: str) -> None:
    github.leads_to = target
    assert update("check")["error"]["type"] == "NotReachedError" and len(github.asked) == 1


def test_only_the_servers_of_github_are_followed() -> None:
    def leads(address: str) -> object:
        request = urllib.request.Request("https://github.com/a")
        return source.Redirects().redirect_request(request, None, 302, "", {}, address)  # type: ignore[arg-type]

    assert leads("https://release-assets.githubusercontent.com/a?b") and leads("https://github.com/b")
    with pytest.raises(OSError, match="away"):
        leads("https://evilgithubusercontent.com/")


def test_files_are_got_once_and_checked(
    update: Ask, computer: Computer, github: GitHub, cfg: MusicConfig
) -> None:
    assert update("get")["data"]["ready"]
    assert files(cfg) == sorted([WHEEL, f"{GUI}.tar.gz"])
    github.asked.clear()
    assert update("get")["data"]["ready"] and github.names == ["latest"]
    (memory.folder(cfg.state_dir) / NEW / WHEEL).write_bytes(b"whale")
    update("get")
    assert WHEEL in github.names and f"{GUI}.tar.gz" not in github.names


@pytest.mark.parametrize("wrong", ["content", "longer", "shorter", "sums", "no sum"])
def test_a_file_that_is_not_the_released_one_is_not_kept(
    update: Ask, computer: Computer, github: GitHub, cfg: MusicConfig, wrong: str
) -> None:
    if wrong in ("sums", "no sum"):
        github.sums = {WHEEL: "0" * 64 if wrong == "sums" else ""}
    else:
        github.sent = {WHEEL: {"content": b"whale", "longer": b"wheels", "shorter": b"whee"}[wrong]}
    assert not update("get")["ok"] and files(cfg) == []
    assert not update("check")["data"]["ready"]


def test_a_file_without_a_digest_cannot_be_installed(
    update: Ask, computer: Computer, github: GitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    without = [{**it, "digest": None} if it["name"] == WHEEL else it for it in github.assets()]
    monkeypatch.setattr(github, "assets", lambda: without)
    now = update("check")["data"]
    assert not now["possible"] and WHEEL in now["why_not"]
    assert not update("get")["ok"]


def test_getting_them_can_be_cancelled_and_tells_how_far_it_is(computer: Computer, cfg: MusicConfig) -> None:
    told: list[tuple[int, int, str]] = []
    job = Job()

    def cancel(done: int, total: int, detail: str) -> None:
        told.append((done, total, detail))
        job.cancel()

    job.on_progress = cancel
    with job.active():
        assert main(["-c", str(cfg.path), "-q", "update", "get"]) == 130
    assert told and told[0][1] == 100 and "MB" in told[0][2]
    assert files(cfg) == [WHEEL], "the first one was there in full"


def test_a_version_can_be_skipped_and_a_failure_is_told_until_it_was_seen(
    update: Ask, cfg: MusicConfig, github: GitHub
) -> None:
    update("check")
    assert update("skip", NEW)["data"]["skipped"] and update("check")["data"]["skipped"]
    github.about["tag_name"] = "v99.0.1"
    assert not update("check")["data"]["skipped"]
    assert not update("skip")["ok"] and not update("skip", "newest")["ok"]
    memory.change(cfg.state_dir, lambda known: replace(known, failed="No room."))
    assert update("check")["data"]["failed"] == update("check", "--if-due")["data"]["failed"] == "No room."
    assert update("seen")["data"]["failed"] == "" and update("check")["data"]["failed"] == ""


def test_a_dry_run_writes_nothing_and_a_damaged_memory_is_made_anew(
    update: Ask, cfg: MusicConfig, github: GitHub
) -> None:
    known = memory.folder(cfg.state_dir) / memory.FILENAME
    assert update("-n", "check")["data"]["is_newer"] and not known.exists()
    known.parent.mkdir(parents=True, exist_ok=True)
    for text in ("{", "[]", '{"release": {"version": "../x"}}'):
        known.write_text(text)
        assert update("check", "--if-due")["data"]["looked"]


def test_the_server_looks_and_gets_but_never_replaces_itself(cfg: MusicConfig, computer: Computer) -> None:
    service = Service(cfg.path)
    assert service.command(["update", "check"])["data"]["newest"] == NEW
    assert service.command(["update", "get"])["data"]["ready"]
    for words in (["update"], ["update", "install"]):
        assert "needs a terminal" in service.command(words)["error"]["message"]
    assert computer.versions == ("old", "old")


@pytest.mark.parametrize(
    "words", [["check", "--yes"], ["get", "--if-due"], ["now", "--after", "1"], ["seen", NEW]]
)
def test_options_of_another_action_are_refused(update: Ask, words: list[str]) -> None:
    assert update(*words)["error"]["type"] == "UsageError"


def test_what_another_program_installed_says_how(update: Ask, github: GitHub) -> None:
    """As in these tests: this Python has no receipt of uv."""
    now = update("check")["data"]
    assert (now["kind"], now["possible"], now["is_newer"]) == ("other", False, True)
    assert "pip" in now["why_not"] and update("install")["error"]["message"] == now["why_not"]


def test_windows_needs_only_the_installer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr(with_setup, "SETUP", "tarab-{}-windows-setup.exe")
    assert kinds.present().name == "windows" and kinds.present().files(Release(NEW)) == [SETUP]
