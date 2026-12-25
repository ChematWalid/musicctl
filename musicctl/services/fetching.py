"""Getting programs from their makers, where no package manager is."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from ..core import jobs
from ..platform.files import read_bytes
from ..platform.programs import DOWNLOADED, DOWNLOADS, find_program


def fetch(name: str) -> str:
    """Put one of `DOWNLOADS` into its folder, and return why that did not work ("" if it did)."""
    url, sha256 = DOWNLOADS[name]
    folder = Path(os.path.expandvars(DOWNLOADED)) / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="musicctl-") as work:
            archive = Path(work) / "archive.zip"
            if problem := _download(url, archive):
                return problem
            if hashlib.sha256(read_bytes(archive)).hexdigest() != sha256:
                return f"{url} is another file than it should be. Nothing was installed."
            _unpack(archive, name, folder)
    except (OSError, zipfile.BadZipFile) as exc:
        return f"{name} could not be unpacked: {getattr(exc, 'strerror', None) or exc}"
    return ""


def _download(url: str, target: Path) -> str:
    """With the curl of Windows: it knows the certificates that Windows does, also those that it gets when needed."""
    curl = find_program("curl")
    if curl is None:
        return f"curl is not there. See {url}"
    options = ["--fail", "--location", "--silent", "--show-error", "--retry", "3", "--output", str(target)]
    done = jobs.run([curl, *options, url], stdin=subprocess.DEVNULL, capture_output=True, errors="replace")
    said = done.stderr.strip().splitlines() or [f"curl ended with {done.returncode}"]
    return said[-1] if done.returncode else ""


def _unpack(archive: Path, name: str, folder: Path) -> None:
    """Write what is beside the program in `archive` to `folder`; the program itself last, as it tells that all is there."""
    with zipfile.ZipFile(archive) as zipped:
        files = [info for info in zipped.infolist() if not info.is_dir()]
        program = next((it for it in files if PurePosixPath(it.filename).name == f"{name}.exe"), None)
        if program is None:
            raise zipfile.BadZipFile(f"there is no {name}.exe in it")
        beside = PurePosixPath(program.filename).parent
        wanted = [it for it in files if PurePosixPath(it.filename).parent == beside and it is not program]
        for info in (*wanted, program):
            target = folder / PurePosixPath(info.filename).name
            part = target.with_name(f"{target.name}.part")
            with zipped.open(info) as source, part.open("wb") as copy:
                shutil.copyfileobj(source, copy, 1 << 20)
            part.replace(target)
