"""Rebuild lyrics.wasm: `python musicctl/lyrics/wasm/build.py` (CI checks that the committed file matches).

Same steps as `cliamp plugins build`, with a pinned Go so that the result is the same everywhere.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
GO = "go1.27.5"


def _varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    return bytes([*out, value])


def build() -> None:
    """Compile the plugin and append plugin.json as the custom section cliamp reads."""
    flags = ["-buildmode=c-shared", "-buildvcs=false", "-trimpath", "-ldflags=-s -w"]
    env = {"GOOS": "wasip1", "GOARCH": "wasm", "CGO_ENABLED": "0", "GOTOOLCHAIN": GO, "GOFLAGS": ""}
    name = b"cliamp"
    section = _varint(len(name)) + name + (HERE / "plugin.json").read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        module = Path(tmp) / "module.wasm"
        subprocess.run(
            ["go", "build", *flags, "-o", str(module), "."], cwd=HERE, env={**os.environ, **env}, check=True
        )
        (HERE / "lyrics.wasm").write_bytes(module.read_bytes() + b"\0" + _varint(len(section)) + section)


if __name__ == "__main__":
    build()
