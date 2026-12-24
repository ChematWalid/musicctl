"""Starting spotDL with what the config says."""

from __future__ import annotations

import logging
import os
import subprocess
from typing import Any

from ...core import jobs
from ...core.config import MusicConfig
from ...core.secrets import env_name, get_secret
from ...download.cookies import for_spotdl
from ...download.spotdl_env import loggable, resolve_spotdl_python
from ...errors import MusicctlError
from ...helpers import HELPERS_DIR

log = logging.getLogger("musicctl")

SECRET_VARIABLE = env_name("spotify.client_secret")
"""Where `helpers/spotdl_secret.py` finds it."""


def credentials(cfg: MusicConfig) -> tuple[str, str]:
    """Id and secret of the user's own Spotify app ("" when not set); the secret may be in secrets.toml."""
    sp = cfg.section("spotify")
    return str(sp.get("client_id") or ""), get_secret("spotify.client_secret") or str(
        sp.get("client_secret") or ""
    )


def spotdl_command(
    spotdl_bin: str, cfg: MusicConfig, args: list[str]
) -> tuple[list[str], dict[str, str] | None]:
    """
    The command for spotDL with `args`, and its environment (None: this one).

    The secret goes through the environment: other users can read command lines. Raises `MusicctlError` if there is
    one and spotDL is installed in a way that has no Python to take it.
    """
    cmd, env, secret = [spotdl_bin, *args], None, credentials(cfg)[1]
    if secret:
        if (python := resolve_spotdl_python(spotdl_bin)) is None:
            raise MusicctlError(
                f"{spotdl_bin} cannot get the secret of your Spotify app: install it with uv.",
                action="install_programs",
            )
        cmd = [python, str(HELPERS_DIR / "spotdl_secret.py"), *args]
        env = os.environ | {SECRET_VARIABLE: secret}
    log.debug("Running: %s", loggable(cmd))
    return cmd, env


def run_spotdl(
    spotdl_bin: str, cfg: MusicConfig, args: list[str], **options: Any
) -> subprocess.CompletedProcess[str]:
    """`jobs.run` for spotDL with `args`. Raises like `spotdl_command`."""
    cmd, env = spotdl_command(spotdl_bin, cfg, args)
    return jobs.run(cmd, env=env, **options)


def common_args(cfg: MusicConfig) -> list[str]:
    """spotDL flags derived from `[spotify]` and `[download]`."""
    sp = cfg.section("spotify")
    dl = cfg.section("download")
    args: list[str] = []
    if sp.get("user_auth", False):
        args.append("--user-auth")
    if client_id := credentials(cfg)[0]:
        args += ["--client-id", client_id]
    if dl.get("format"):
        args += ["--format", str(dl["format"])]
    if dl.get("bitrate"):
        args += ["--bitrate", str(dl["bitrate"])]
    if dl.get("threads"):
        args += ["--threads", str(dl["threads"])]
    if dl.get("restrict") and dl["restrict"] != "none":
        args += ["--restrict", str(dl["restrict"])]
    if dl.get("audio_providers"):
        args += ["--audio", *(str(p) for p in dl["audio_providers"])]
    if dl.get("lyrics_providers"):
        args += ["--lyrics", *(str(p) for p in dl["lyrics_providers"])]
    args += for_spotdl(cfg)
    args += [str(extra) for extra in dl.get("extra_args", [])]
    return args
