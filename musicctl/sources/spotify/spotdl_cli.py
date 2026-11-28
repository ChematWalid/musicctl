"""spotDL command-line flags derived from the config."""

from __future__ import annotations

from ...core.config import MusicConfig


def common_args(cfg: MusicConfig) -> list[str]:
    """spotDL flags derived from `[spotify]` and `[download]`."""
    sp = cfg.section("spotify")
    dl = cfg.section("download")
    args: list[str] = []
    if sp.get("user_auth", False):
        args.append("--user-auth")
    if sp.get("client_id"):
        args += ["--client-id", str(sp["client_id"])]
    if sp.get("client_secret"):
        args += ["--client-secret", str(sp["client_secret"])]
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
    args += [str(extra) for extra in dl.get("extra_args", [])]
    return args
