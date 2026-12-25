"""What the real trials of an update stand on, which only run on GitHub: the stand-in for its releases, and the versions."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "packaging"))

import releases  # noqa: E402
import set_version  # noqa: E402

LATEST = "/repos/ChematWalid/musicctl/releases/latest"
DOWNLOAD = "/ChematWalid/musicctl/releases/download/v9.0.0/"
WHEEL = "musicctl-9.0.0-py3-none-any.whl"


@contextmanager
def served(release: releases.Release) -> Iterator[str]:
    """The address of a stand-in with `release`."""
    with releases.server(release) as stand_in:
        threading.Thread(target=stand_in.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{stand_in.server_port}"
        stand_in.shutdown()


def get(address: str) -> bytes:
    with urllib.request.urlopen(address) as answer:
        return bytes(answer.read())


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The files of two versions."""
    for name in (WHEEL, WHEEL.replace("9.0.0", "8.0.0")):
        (tmp_path / name).write_bytes(name.encode())
    return tmp_path


def test_a_release_has_its_files_with_their_checksums_twice(folder: Path) -> None:
    with served(releases.Release(folder, "9.0.0")) as address:
        told = json.loads(get(address + LATEST))
        assert told == json.loads(get(address + LATEST.replace("latest", "tags/v9.0.0")))
        files = {it["name"]: (it, get(it["browser_download_url"])) for it in told["assets"]}
        assert files[WHEEL][1] == get(address + DOWNLOAD + WHEEL) == WHEEL.encode()
    assert told["tag_name"] == "v9.0.0" and not told["draft"] and not told["prerelease"]
    assert files.keys() == {WHEEL, "SHA256SUMS"}, "nothing of the other version"
    for asset, data in files.values():
        assert asset["digest"] == f"sha256:{hashlib.sha256(data).hexdigest()}"
        assert asset["size"] == len(data)
    assert files["SHA256SUMS"][1].decode() == f"{hashlib.sha256(WHEEL.encode()).hexdigest()}  {WHEEL}\n"


def test_a_broken_file_has_the_size_but_not_the_checksum(folder: Path) -> None:
    with served(releases.Release(folder, "9.0.0", broken=True)) as address:
        data = get(address + DOWNLOAD + WHEEL)
        sums = get(address + DOWNLOAD + "SHA256SUMS").decode()
    assert len(data) == len(WHEEL)
    assert hashlib.sha256(data).hexdigest() not in sums


@pytest.mark.parametrize(
    "path",
    [
        "/",
        LATEST.replace("latest", "tags/v8.0.0"),
        DOWNLOAD,
        DOWNLOAD + "../" + WHEEL,
        DOWNLOAD.replace("9", "8") + WHEEL,
    ],
)
def test_there_is_nothing_else(folder: Path, path: str) -> None:
    with (
        served(releases.Release(folder, "9.0.0")) as address,
        pytest.raises(urllib.error.HTTPError, match="404"),
    ):
        get(address + path)


def test_a_folder_without_the_version_is_an_error(folder: Path) -> None:
    with pytest.raises(FileNotFoundError, match=r"no file of musicctl 7\.0\.0"):
        _ = releases.Release(folder, "7.0.0").files


def test_the_next_version_is_in_every_file_that_has_one(tmp_path: Path) -> None:
    for name in set_version.PLACES:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    before = set_version.version_of(ROOT)
    set_version.set_version("99.0.0", tmp_path)
    assert set_version.version_of(tmp_path) == "99.0.0"
    for name in set_version.PLACES:
        old, new = ((root / name).read_text(encoding="utf-8").splitlines() for root in (ROOT, tmp_path))
        changed = [(was, now) for was, now in zip(old, new, strict=True) if was != now]
        assert [(was.replace(before, "99.0.0"), now) for was, now in changed] == [(changed[0][1],) * 2], name


def test_a_file_without_a_version_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project]\n")
    with pytest.raises(ValueError, match=r"pyproject\.toml has the version 0 times"):
        set_version.set_version("99.0.0", tmp_path)
