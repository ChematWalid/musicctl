"""Logging in to YouTube Music with made-up headers, as each browser copies them. No network."""

from __future__ import annotations

import json
import os
import sys
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main
from musicctl.core.config import MusicConfig
from musicctl.download import spotdl_env
from musicctl.download.reasons import reason
from musicctl.download.spotdl_env import run_json_helper
from musicctl.errors import MusicctlError
from musicctl.helpers import HELPERS_DIR
from musicctl.services import ytmusic
from musicctl.services.ytm_login import KEPT, login_headers
from tests.conftest import private

COOKIE = 'YSC=a; odd={"a":1}; SAPISID=made/up; __Secure-3PAPISID=made/up; SID=b.c'
HEADERS = {
    "accept": "*/*",
    "accept-encoding": "gzip, deflate, br, zstd",
    "content-type": "application/json",
    "cookie": COOKIE,
    "origin": "https://music.youtube.com",
    "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "x-goog-authuser": "1",
}
PSEUDO = {
    ":authority": "music.youtube.com",
    ":method": "POST",
    ":path": "/youtubei/v1/browse?prettyPrint=false",
    ":scheme": "https",
}
REQUEST = "POST /youtubei/v1/browse?prettyPrint=false HTTP/{}\nHost: music.youtube.com\n"
URL = "https://music.youtube.com/youtubei/v1/browse?prettyPrint=false"


def pairs(headers: dict[str, str], between: str = ": ") -> str:
    return "\n".join(f"{name}{between}{value}" for name, value in headers.items())


def for_cmd(text: str) -> str:
    return text.replace('"', '\\^"').replace("%", "^%")


def curl(quote: str, end: str, change: Any = str) -> str:
    others = [f"-H {quote}{n}: {change(v)}{quote}" for n, v in HEADERS.items() if n != "cookie"]
    return end.join(
        [f"curl {quote}{URL}{quote}", *others, f"-b {quote}{change(COOKIE)}{quote}", "--data-raw x"]
    )


COPIED = {
    "Chrome, name and value in lines of their own": pairs(PSEUDO | HEADERS, "\n"),
    "Chrome, the same with a colon after the name": pairs(PSEUDO | HEADERS, ":\n"),
    "Chrome, in one line each": pairs(PSEUDO | HEADERS),
    "Edge, raw": REQUEST.format("1.1") + pairs({name.title(): value for name, value in HEADERS.items()}),
    "Firefox": REQUEST.format("2") + pairs(HEADERS) + "\nTE: trailers\nPriority: u=1",
    "with the ends of lines of Windows": pairs(PSEUDO | HEADERS, "\n").replace("\n", "\r\n"),
    "as cURL for bash": curl("'", " \\\n  "),
    "as cURL for cmd": curl('^"', " ^\n  ", for_cmd),
    "as fetch for Node.js": f"fetch({json.dumps(URL)}, {json.dumps({'headers': HEADERS}, indent=2)});",
}


@pytest.mark.parametrize("copied", COPIED.values(), ids=COPIED)
def test_the_login_of_every_browser(copied: str) -> None:
    """Python stops to read a cookie at the first odd one, and the one that signs must come before that."""
    found = login_headers(copied)
    assert found.keys() <= {*KEPT, "accept", "authorization", "origin"}
    assert (found["x-goog-authuser"], found["user-agent"]) == ("1", HEADERS["user-agent"])
    assert found["cookie"].endswith("; SAPISID=made/up; SID=b.c")
    assert found["cookie"].count("__Secure-3PAPISID=") == 1, (
        "YouTube takes it for a guest when it is there twice"
    )
    assert SimpleCookie(found["cookie"])["__Secure-3PAPISID"].value == "made/up"


@pytest.mark.parametrize(
    ("copied", "why"),
    [
        ("", "no cookie"),
        ("hello", "no cookie"),
        (pairs(HEADERS | {"cookie": "YSC=a"}), "without a login"),
        (f"fetch({json.dumps(URL)}, {{}});", "no cookie"),
    ],
)
def test_what_has_no_login_is_refused(cfg: MusicConfig, copied: str, why: str) -> None:
    with pytest.raises(MusicctlError, match=why) as told:
        ytmusic.finish_auth(cfg, copied)
    assert told.value.action == "login_ytmusic" and COOKIE not in str(told.value)
    assert not ytmusic.auth_file(cfg).exists()


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What YouTube Music says of a login; nothing: it cannot be asked."""
    says: dict[str, Any] = {}

    def ask(script: Path, login: str, **_: object) -> dict[str, Any]:
        says["asked"] = json.loads(Path(login).read_text(encoding="utf-8"))
        if not says.keys() - {"asked"}:
            raise MusicctlError("no network")
        return says

    monkeypatch.setattr(ytmusic, "run_json_helper", ask)
    return says


def test_a_login_is_saved_unless_it_is_refused(cfg: MusicConfig, answer: dict[str, Any]) -> None:
    """The one before stays then."""
    file = ytmusic.auth_file(cfg)
    ytmusic.finish_auth(cfg, pairs(HEADERS))
    assert private(file)
    first = file.read_text(encoding="utf-8")
    answer["refused"] = "YouTube Music does not accept this login."
    with pytest.raises(MusicctlError, match="does not accept"):
        ytmusic.finish_auth(cfg, pairs(HEADERS | {"x-goog-authuser": "2"}))
    assert file.read_text(encoding="utf-8") == first
    assert [path.name for path in file.parent.iterdir()] == [file.name], "no cookie is left anywhere else"


def test_a_login_that_version_0_1_0_saved_wrongly_is_repaired(
    cfg: MusicConfig, answer: dict[str, Any]
) -> None:
    answer["account"] = "Mira"
    file = ytmusic.auth_file(cfg)
    file.parent.mkdir(parents=True)
    wrong = {"music.youtube.com": "POST", "/youtubei/v1/browse?prettyPrint=false": "https"}
    file.write_text(json.dumps(HEADERS | wrong), encoding="utf-8")
    assert ytmusic.check_auth(cfg)["account"] == "Mira"
    assert not wrong.keys() & answer["asked"].keys() and answer["asked"]["cookie"].endswith("SID=b.c")
    file.write_text(json.dumps(wrong), encoding="utf-8")
    assert ytmusic.check_auth(cfg) == {"refused": "The saved login is damaged."}


def test_a_login_from_a_file(cfg: MusicConfig, answer: dict[str, Any], tmp_path: Path) -> None:
    (tmp_path / "headers.txt").write_text(COPIED["Firefox"], encoding="utf-8")
    line = ["-c", str(cfg.path), "auth", "ytmusic", "--headers-file", str(tmp_path / "headers.txt")]
    assert main(line) == 0
    assert ytmusic.auth_file(cfg).is_file()


HELPERS = sorted(path.name for path in HELPERS_DIR.glob("*.py") if path.name != "__init__.py")


@pytest.mark.parametrize("helper", HELPERS)
def test_a_helper_that_breaks_says_it_in_one_line(
    helper: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for package in ("requests", "ytmusicapi", "spotapi", "spotdl"):
        (tmp_path / f"{package}.py").write_text("raise RuntimeError('it is broken')\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", f"{tmp_path}{os.pathsep}{os.environ.get('PYTHONPATH', '')}")
    monkeypatch.setattr(spotdl_env, "spotdl_python", lambda: sys.executable)
    with pytest.raises(MusicctlError) as told:
        run_json_helper(HELPERS_DIR / helper, "x", what="Asking", attempts=1)
    assert str(told.value) == "Asking failed: RuntimeError: it is broken"


FRAMED = """╭──── Traceback (most recent call last) ────╮
│ /spotdl/console.py:10 in entry_point      │
╰───────────────────────────────────────────╯
spotdl.providers.AudioProviderError: YT-DLP download error
"""


@pytest.mark.parametrize(
    ("printed", "said"),
    [
        ("", "nothing"),
        ("Searching\nERROR: no such song\n", "ERROR: no such song"),
        (FRAMED, "AudioProviderError: YT-DLP download error"),
        ("Traceback (most recent call last):\n  File x\n    ~~^^\nKeyError\n", "KeyError"),
        ("Traceback (most recent call last):\n  File x\n", "nothing"),
    ],
)
def test_the_reason_in_what_a_program_printed(printed: str, said: str) -> None:
    assert reason(printed, "nothing") == said
