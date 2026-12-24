"""spotDL command-line flags derived from the config."""

from __future__ import annotations

from ...core.config import MusicConfig
from ...core.secrets import get_secret
from ...download.cookies import for_spotdl


def credentials(cfg: MusicConfig) -> tuple[str, str]:
    """Id and secret of the user's own Spotify app ("" when not set); the secret may be in secrets.toml."""
    sp = cfg.section("spotify")
    return str(sp.get("client_id") or ""), get_secret("spotify.client_secret") or str(
        sp.get("client_secret") or ""
    )


def common_args(cfg: MusicConfig) -> list[str]:
    """spotDL flags derived from `[spotify]` and `[download]`."""
    sp = cfg.section("spotify")
    dl = cfg.section("download")
    args: list[str] = []
    if sp.get("user_auth", False):
        args.append("--user-auth")
    client_id, client_secret = credentials(cfg)
    if client_id:
        args += ["--client-id", client_id]
    if client_secret:
        args += ["--client-secret", client_secret]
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
