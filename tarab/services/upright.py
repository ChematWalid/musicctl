"""Pictures that everything can show: upright and not too large. ffmpeg makes a copy of the others."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from ..core import jobs
from ..core.pictures import MAX_SIDE, UPRIGHT, Shape, image_suffix, shape_of
from ..download.tools import find_bin
from ..errors import ProgramMissingError, UsageError
from ..platform.files import read_bytes

COPY_SIDE = 1024
"""The most pixels along one side of a copy. No cover is drawn larger."""
TURNS = {
    2: "hflip",
    3: "hflip,vflip",
    4: "vflip",
    5: "transpose=cclock_flip",
    6: "transpose=clock",
    7: "transpose=clock_flip",
    8: "transpose=cclock",
}
"""What makes a picture with this EXIF orientation upright."""
ENCODERS = {".jpg": ("mjpeg", "-q:v", "2", "-pix_fmt", "yuvj420p")}
WITH_TRANSPARENCY = ("png",)


def showable(data: bytes, name: str) -> bytes:
    """
    The picture `data` itself if it can be shown as it is, else an upright copy of at most `COPY_SIDE` pixels a side.

    Args:
        name: What the user calls it, for the errors.

    Raises:
        UsageError: If it is no picture, or a damaged one.
        ProgramMissingError: If it needs ffmpeg, and there is none.
    """
    shape = shape_of(data)
    if shape is None:
        raise UsageError(f"{name} is no picture that can be a cover: take a JPEG, PNG or WebP.")
    if max(shape.width, shape.height) <= MAX_SIDE and shape.orientation == UPRIGHT:
        return data
    try:
        ffmpeg = find_bin("ffmpeg")
    except ProgramMissingError as exc:
        raise ProgramMissingError(_why(name, shape), program=exc.program) from exc
    return _copy(ffmpeg, data, shape, name)


def _why(name: str, shape: Shape) -> str:
    if max(shape.width, shape.height) > MAX_SIDE:
        return (
            f"{name} is {shape.width} x {shape.height} pixels. At most {MAX_SIDE} are possible; "
            "ffmpeg would make it smaller, but it is not installed."
        )
    return f"{name} is stored lying on its side or mirrored. ffmpeg would turn it, but it is not installed."


def _copy(ffmpeg: str, data: bytes, shape: Shape, name: str) -> bytes:
    """ffmpeg is told how to turn it, as not every version reads that from the picture, and the copy says nothing of it."""
    kind = image_suffix(data)
    within = f"min({COPY_SIDE},iw)", f"min({COPY_SIDE},ih)"
    size = f"scale='{within[0]}':'{within[1]}':force_original_aspect_ratio=decrease"
    filters = ",".join(filter(None, (size, TURNS.get(shape.orientation, ""))))
    with TemporaryDirectory(prefix="tarab-") as folder:
        source, copy = Path(folder, f"picture{kind}"), Path(folder, "copy")
        source.write_bytes(data)
        options = ["-vf", filters, "-frames:v", "1", "-c:v", *ENCODERS.get(kind, WITH_TRANSPARENCY)]
        cmd = [ffmpeg, "-nostdin", "-v", "error", "-noautorotate", "-i", str(source), "-map_metadata", "-1"]
        done = jobs.run(
            [*cmd, *options, "-f", "image2pipe", str(copy)], capture_output=True, errors="replace"
        )
        made = read_bytes(copy) if done.returncode == 0 and copy.is_file() else b""
    if (now := shape_of(made)) is None or now.orientation != UPRIGHT:
        raise UsageError(f"{name} is damaged, or of a kind that ffmpeg cannot read.")
    return made
