"""
Golden test: a scripted session of every offline command, snapshotting all artifacts.

The snapshot (playlist files, folder links, MPD exports, manifest, JSON outputs) was
recorded against the pre-refactor code. Any behaviour change shows up as a diff.
Regenerate deliberately with `UPDATE_GOLDEN=1 pytest tests/test_golden.py`.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any

import pytest

from musicctl.cli import main

GOLDEN = Path(__file__).parent / "golden" / "session.json"


def _snapshot(sandbox: Path, outputs: list[Any]) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for root in ("Playlists", "mpd"):
        base = sandbox / root
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            rel = path.relative_to(sandbox).as_posix()
            if path.is_dir():
                files[rel] = "<dir>"
            elif path.suffix in (".m3u8", ".m3u"):
                files[rel] = (
                    path.read_text(encoding="utf-8").replace(str(sandbox), "<SANDBOX>").replace("\\", "/")
                )
            else:
                files[rel] = (
                    f"<link ino={path.stat().st_ino == (sandbox / 'Tracks' / path.name).stat().st_ino}>"
                )
    manifest_path = sandbox / "state" / "local_additions.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    for entries in manifest.values():
        for entry in entries:
            entry.pop("added_at", None)
    return {"files": files, "manifest": manifest, "outputs": outputs}


def test_full_session_matches_golden(
    sandbox: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The playlist was made just now."""
    random.seed(1234)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    cfg = str(sandbox / "config.toml")
    tracks = sandbox / "Tracks"
    batch_csv = sandbox / "batch.csv"
    batch_csv.write_text(
        f"url,playlist,position\n{tracks / 'Delta - Four.mp3'},Batch;Liked,start\n"
        f"{tracks / 'Gamma - Three.mp3'},,\n",
        encoding="utf-8",
    )
    script: list[list[str]] = [
        ["add", str(tracks / "Alpha - One.mp3"), "-p", "Liked"],
        ["add", str(tracks / "Beta - Two.mp3"), "-p", "Liked", "--at", "start"],
        ["add", str(tracks / "Gamma - Three.mp3"), "-p", "Liked", "YA"],
        ["add", str(tracks / "Delta - Four.mp3"), "-p", "ya", "--at", "1"],
        ["add", str(tracks / "Alpha - One.mp3"), "-p", "Liked", "--force"],
        ["dedupe", "Liked", "--keep", "last"],
        ["merge", "Liked", "-p", "Combined", "--no-dupes"],
        ["merge", "YA", "-p", "Combined", "--no-dupes", "--at", "start"],
        ["add", "--from-playlist", "YA", "-p", "Liked", "--move", "--at", "2"],
        ["slice", "Combined", "Sub", "--range", "1:3", "--sort", "title", "--reverse"],
        ["slice", "Combined", "--into", "Ex", "--exclude", "ya", "--no-pin"],
        ["slice", "Combined", "Rand", "--random", "2", "--artist", "a"],
        ["shuffle", "Combined", "-o", "Shuf"],
        ["batch", str(batch_csv), "-p", "Default", "--no-dupes"],
        ["remove", "Beta", "-p", "Liked"],
        ["rm", "YA", "1"],
        ["unpin", "Combined", "Alpha - One.mp3"],
        ["list", "--json"],
        ["list", "Liked", "--json"],
        ["diff", "Liked", "Combined", "--json"],
    ]
    outputs: list[Any] = []
    for argv in script:
        code = main(
            ["-c", cfg, "--json", *argv, *([] if argv[0] in ("list", "diff", "unpin") else ["--no-refresh"])]
        )
        out = capsys.readouterr().out.replace("\\\\", "/").replace(sandbox.as_posix(), "<SANDBOX>")
        shown_argv = [a.replace(str(sandbox), "<SANDBOX>").replace(os.sep, "/") for a in argv]
        data = json.loads(out)["data"] if out.strip() else None
        if argv == ["list", "--json"]:
            for playlist in data:
                assert playlist.pop("created") <= playlist.pop("updated")
        outputs.append({"argv": shown_argv, "code": code, "stdout": data})

    snapshot = _snapshot(sandbox, outputs)
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert snapshot == expected
