"""`tarab cover`: extraction from every format, the cache and its limits."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import pytest
from mutagen.id3 import APIC, ID3

from tarab.core.config import MusicConfig
from tarab.core.pictures import image_suffix
from tarab.core.tag_writing import write_cover
from tarab.server import Service
from tarab.services import covers as module
from tarab.services.covers import covers
from tests.conftest import private
from tests.test_tag_fill import JPEG, every_format, needs_ffmpeg, tone

PNG = b"\x89PNG\r\n\x1a\n" + b"fake png" * 20
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"fake" * 20


def embed(path: Path, *pictures: tuple[int, bytes]) -> None:
    """Replace the pictures of an MP3."""
    path.write_bytes(b"")
    tags = ID3()
    for i, (kind, data) in enumerate(pictures):
        tags.add(APIC(encoding=3, mime="image/jpeg", type=kind, desc=str(i), data=data))
    tags.save(path)


@needs_ffmpeg
@every_format
def test_the_picture_of_every_format_comes_out_as_it_is(cfg: MusicConfig, ext: str) -> None:
    """FLAC has padding, so its size stays the same, and the time must tell."""
    path = tone(cfg.tracks_dir / f"Alpha - Song.{ext}", seconds=1)
    assert covers(cfg, [path.name]) == [None]
    for image, suffix in ((JPEG, ".jpg"), (PNG, ".png")):
        path.unlink()
        write_cover(tone(path, seconds=1), image)
        os.utime(path, ns=(0, len(image) * 1000))
        [found] = covers(cfg, [path.name])
        assert found is not None and found.is_absolute()
        assert found.read_bytes() == image and found.suffix == suffix


def test_one_private_file_per_picture_in_the_order_asked_for(sandbox: Path, cfg: MusicConfig) -> None:
    """The back cover comes first in the file. The index is one of the files."""
    one, two, three = (cfg.tracks_dir / f"{n}.mp3" for n in ("Alpha - One", "Beta - Two", "Gamma - Three"))
    embed(one, (4, PNG), (3, JPEG))
    embed(two, (3, JPEG))
    embed(three, (0, WEBP))
    names = [three.name, "missing.mp3", two.name, one.name, "Delta - Four.mp3", two.name]
    answer = Service(sandbox / "config.toml").command(["cover", *names])
    assert answer["ok"] and [row["file"] for row in answer["data"]] == names
    found = [row["cover"] for row in answer["data"]]
    assert found[1] is found[4] is None and found[2] == found[3] == found[5]
    assert Path(found[2]).read_bytes() == JPEG and Path(found[0]).read_bytes() == WEBP
    folder = Path(found[0]).parent
    assert len(list(folder.iterdir())) == 3
    assert private(folder) and all(map(private, folder.iterdir()))


def test_files_are_read_again_only_after_a_change(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pictures that nothing uses any more go. Somebody may empty the cache."""
    read: list[str] = []
    real = module.read_cover
    monkeypatch.setattr(module, "read_cover", lambda path: read.append(path.name) or real(path))
    one, two = cfg.tracks_dir / "Alpha - One.mp3", cfg.tracks_dir / "Beta - Two.mp3"
    embed(one, (3, JPEG))
    embed(two)
    names = [one.name, two.name]
    [first, nothing] = covers(cfg, names)
    assert first is not None and nothing is None
    assert covers(cfg, names) == [first, None] and read == names
    embed(one, (3, PNG))
    os.utime(one, ns=(0, 5))
    [second] = covers(cfg, [one.name])
    assert second is not None and second.read_bytes() == PNG and not first.exists()
    second.unlink()
    assert covers(cfg, names) == [second, None] and second.exists()
    (cfg.state_dir / "covers/index.json").write_text("{damaged")
    assert covers(cfg, names) == [second, None]


@pytest.mark.parametrize("data", [b"", b"<svg/>", b"GIF89a" + b"x" * 50, JPEG + b"x" * 2000])
def test_other_or_huge_pictures_are_ignored(
    cfg: MusicConfig, data: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MAX_IMAGE_BYTES", 1000)
    embed(cfg.tracks_dir / "Alpha - One.mp3", (3, data))
    assert covers(cfg, ["Alpha - One.mp3"]) == [None]
    assert image_suffix(b"RIFF\x00\x00\x00\x00WAVE") == ""


@pytest.mark.parametrize("name", ["../secret.mp3", "/etc/secret.mp3", "..", ".", "", "a\0.mp3"])
def test_only_names_in_tracks_are_accepted(sandbox: Path, name: str) -> None:
    embed(sandbox / "secret.mp3", (3, JPEG))
    answer = Service(sandbox / "config.toml").command(["cover", "Alpha - One.mp3", name])
    assert answer["error"]["exit_code"] == 2 and answer["data"] is None


def test_the_cache_stays_bounded(cfg: MusicConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "MAX_CACHE_BYTES", 3 * len(JPEG))
    names = [f"T{i}.mp3" for i in range(6)]
    for i, name in enumerate(names):
        embed(cfg.tracks_dir / name, (3, JPEG[:-1] + bytes([i])))
        [found] = covers(cfg, [name])
        assert found is not None and found.is_file()
    assert 1 <= len(list((cfg.state_dir / "covers").glob("*.jpg"))) <= 3
    [again] = covers(cfg, names[:1])
    assert again is not None and again.is_file()


def test_parallel_requests_lose_nothing(cfg: MusicConfig) -> None:
    names = [f"T{i}.mp3" for i in range(16)]
    for i, name in enumerate(names):
        embed(cfg.tracks_dir / name, (3, JPEG + bytes([i])))
    results: list[Any] = []
    threads = [threading.Thread(target=lambda n=n: results.extend(covers(cfg, [n]))) for n in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 16 and all(p is not None and p.is_file() for p in results)
    assert len(module._load_index(cfg.state_dir / "covers")) == 16
