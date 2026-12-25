"""`musicctl sync`: mirror remote playlists (Spotify, ...) into the library."""

from __future__ import annotations

import argparse
import logging
from contextlib import nullcontext
from dataclasses import asdict
from typing import Any

from ..actions import login
from ..app import App, open_app
from ..core.config import MusicConfig, with_overrides
from ..core.naming import AUDIO_EXTENSIONS
from ..core.service_names import NAMES
from ..download import tell_left
from ..download.spotdl_env import find_spotdl
from ..errors import EXIT_PARTIAL, UsageError
from ..lyrics.fix import FixOptions, lyrics_after_sync
from ..lyrics.fix import fix as lyrics_fix
from ..platform.timers import print_old_timer
from ..services.ytmusic import auth_file
from ..smart.refresh import refresh_rules, refreshes_after_sync
from ..smart.rules import configured_rules
from ..sources import SOURCES
from ..sources.base import FetchRequest
from ..sources.spotify.auth import run_auth
from ..sync.engine import SyncEngine, SyncOptions
from ..sync.logfile import sync_log
from ..sync.missing import SyncReport
from ..tagging.genres import genres_per_song, tag_genres
from ..ui.planned import Planned, planned
from ..ui.plural import count
from .args import add_no_refresh
from .base import CommandSpec, Context, register
from .none_got import tell_none_got

log = logging.getLogger("musicctl")


def configure(p: argparse.ArgumentParser) -> None:
    """Arguments for `sync` (the flags of the former `spotify-sync` script)."""
    p.add_argument(
        "sources", nargs="*", metavar="SOURCE", help="Sources to sync (default: every configured source)"
    )
    p.add_argument("--auth", action="store_true", help="Run interactive Spotify OAuth login and exit")
    p.add_argument("--status", action="store_true", help="Show library & systemd timer status and exit")
    p.add_argument("--playlist", nargs="+", default=[], metavar="URL", help="Sync only these playlist URLs")
    p.add_argument("--include-liked", action="store_true", help="Also sync Liked Songs (needs --auth once)")
    p.add_argument(
        "--format", choices=["mp3", "opus", "flac", "m4a", "ogg", "wav"], help="Override audio format"
    )
    p.add_argument("--bitrate", help="Override audio bitrate (e.g. 320k, auto)")
    p.add_argument("--link-mode", choices=["hardlink", "symlink", "m3u"], help="Override playlist link mode")
    p.add_argument("--no-delete", action="store_true", help="Keep removed songs in playlist folders")
    p.add_argument(
        "--prune-orphans", action="store_true", help="Delete songs no playlist references from Tracks/"
    )
    p.add_argument(
        "--playlist-numbering", action="store_true", help="Prefix playlist links with the number of the song"
    )
    p.add_argument("--no-m3u", action="store_true", help=argparse.SUPPRESS)
    add_no_refresh(p)


def overrides_from_args(args: argparse.Namespace) -> dict[str, dict[str, Any]]:
    """Translate CLI flags into config overrides."""
    out: dict[str, dict[str, Any]] = {"download": {}, "sync": {}}
    if args.format:
        out["download"]["format"] = args.format
    if args.bitrate:
        out["download"]["bitrate"] = args.bitrate
    if args.link_mode:
        out["sync"]["link_mode"] = args.link_mode
    if args.no_delete:
        out["sync"]["sync_delete"] = False
    if args.prune_orphans:
        out["sync"]["prune_orphans"] = True
    if args.playlist_numbering:
        out["sync"]["playlist_numbering"] = True
    return out


def print_status(ctx: Context) -> None:
    """Library summary, for people plus the state of the timer of the former `spotify-sync`."""
    cfg = ctx.cfg
    audio = (
        [p for p in cfg.tracks_dir.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]
        if cfg.tracks_dir.is_dir()
        else []
    )
    folders = [p for p in cfg.playlists_dir.iterdir() if p.is_dir()] if cfg.playlists_dir.is_dir() else []
    sync = cfg.section("sync")
    size = sum(p.stat().st_size for p in audio)
    data = {
        "tracks_dir": str(cfg.tracks_dir),
        "songs": len(audio),
        "bytes": size,
        "playlists_dir": str(cfg.playlists_dir),
        "folders": len(folders),
        "link_mode": cfg.link_mode,
        "sync_delete": sync.get("sync_delete", True),
        "prune_orphans": sync.get("prune_orphans", False),
    }
    lines = [
        f"Songs folder:  {cfg.tracks_dir} ({count(len(audio), 'file')}, {size / 1024**2:.1f} MiB)",
        f"Playlists dir: {cfg.playlists_dir} ({count(len(folders), 'folder')})",
        f"Link mode:     {cfg.link_mode}",
        f"Sync delete:   {data['sync_delete']}",
        f"Prune orphans: {data['prune_orphans']}",
    ]
    ctx.out.emit(data, "\n".join(lines))
    if not ctx.out.json_mode:
        print_old_timer()


def selected_sources(ctx: Context, cfg: MusicConfig) -> list[str]:
    """Sources named on the command line, else every configured one."""
    names: list[str] = ctx.args.sources or [n for n, s in SOURCES.items() if s.configured(cfg)]
    unknown = [n for n in names if n not in SOURCES.names()]
    if unknown:
        raise UsageError(f"Unknown source: {', '.join(unknown)} (known: {', '.join(SOURCES.names())})")
    if not ctx.args.sources and "ytmusic" not in names and auth_file(cfg).is_file():
        log.info(
            "YouTube Music is left out, since no playlists of it are chosen in the settings.",
            extra={"action": "edit_settings"},
        )
    if not names:
        raise UsageError(
            "No source configured. Add [spotify] queries to config.toml or name a source.",
            action="edit_settings",
        )
    return names


def log_report(report: SyncReport) -> None:
    """One summary line per source for the log file, in the format of the former spotify-sync."""
    log.debug(
        "Sync complete (%s): playlists=%d unique_tracks=%d downloaded=%d failed=%d "
        "links_created=%d links_removed=%d orphans_pruned=%d skipped_known_failures=%d",
        report.source,
        len(report.playlists),
        report.unique_tracks,
        report.downloaded,
        report.failed_downloads,
        report.links_created,
        report.links_removed,
        report.orphans_pruned,
        report.skipped_known_failures,
    )


def run(ctx: Context) -> int:
    """Execute `sync`. Returns 1 if a source returned nothing or a track failed for the first time."""
    args = ctx.args
    cfg = with_overrides(ctx.cfg, overrides_from_args(args))
    if args.status:
        print_status(ctx)
        return 0
    if args.auth:
        return run_auth(find_spotdl(), cfg)
    if args.no_m3u:
        log.warning("--no-m3u is ignored: the .m3u8 files are musicctl's playlist store.")

    with nullcontext() if ctx.dry_run else sync_log(cfg.state_dir):
        return _sync(ctx, cfg)


def _sync_sources(ctx: Context, cfg: MusicConfig, app: App) -> tuple[list[SyncReport], list[Planned], int]:
    """Sync each selected source; also returns what a dry run would change, and the exit code."""
    request = FetchRequest(queries=tuple(ctx.args.playlist), include_liked=ctx.args.include_liked)
    options = SyncOptions.from_config(cfg, dry_run=ctx.dry_run)
    reports: list[SyncReport] = []
    plan: list[Planned] = []
    code = 0
    for name in selected_sources(ctx, cfg):
        bar = ctx.steps()
        engine = SyncEngine(cfg, app.store, app.sinks, SOURCES.get(name), progress=bar, changing=ctx.changing)
        report = engine.run(request, options)
        plan += engine.plan
        bar.finish(f"{name}: downloads done")
        if report.fetched_nothing:
            log.warning(
                "No songs fetched from %s. Private and liked playlists need a login.",
                name,
                extra={"action": login(name)},
            )
            code = EXIT_PARTIAL
        elif report.new_failures or report.left:
            code = EXIT_PARTIAL
        log_report(report)
        tell_none_got(ctx.out, report.tried, report.lost)
        tell_left(report.left)
        reports.append(report)
    return reports, plan, code


def _fill_in(ctx: Context, cfg: MusicConfig, reports: list[SyncReport]) -> None:
    """Give the new songs genres and lyrics, as far as the config wants it."""
    if cfg.section("tagging").get("auto_genres") and not ctx.dry_run and any(r.downloaded for r in reports):
        bar = ctx.steps()
        tag_genres(cfg, max_genres=genres_per_song(cfg), progress=bar, changing=ctx.changing)
        bar.finish("Genres done")
    new_files = [cfg.tracks_dir / name for r in reports for name in r.new_files]
    if lyrics_after_sync(cfg) and new_files and not ctx.dry_run:
        bar = ctx.steps()
        lyrics_fix(cfg, new_files, FixOptions.from_config(cfg), progress=bar, changing=ctx.changing)
        bar.finish("Lyrics done")


def _sync(ctx: Context, cfg: MusicConfig) -> int:
    app = open_app(cfg)
    reports, plan, code = _sync_sources(ctx, cfg, app)
    _fill_in(ctx, cfg, reports)
    synced = [p for r in reports for p in r.playlists]
    rules = configured_rules(cfg)
    with ctx.changing():
        if rules and refreshes_after_sync(cfg):
            filled = refresh_rules(cfg, app.store, rules, dry_run=ctx.dry_run, progress=ctx.steps())
            synced += [r.name for r in filled]
            plan += planned(f"fill {count(len(filled), 'smart playlist')} again", [r.name for r in filled])
        refreshed = ctx.refresh(synced) if synced else app.no_refresh_result()
    ctx.out.result = count(sum(r.downloaded for r in reports), "new song")
    ctx.out.missing += sum(len(r.not_downloaded) for r in reports)
    ctx.out.only_missing = not any(r.fetched_nothing for r in reports)
    payload = {"reports": [asdict(r) for r in reports], "refreshed": refreshed}
    if ctx.dry_run:
        ctx.out.emit_plan(payload, plan)
        return code
    ctx.out.emit(
        payload,
        "\n".join(
            f"{r.source}: {count(len(r.playlists), 'playlist')}, {r.downloaded} downloaded, {r.failed_downloads} failed"
            for r in reports
        ),
    )
    return code


def title(args: argparse.Namespace) -> str:
    """What the activity log calls this run ("" when it only prints)."""
    if args.status:
        return ""
    names = ", ".join(NAMES.get(source, source) for source in args.sources)
    return "Log in to Spotify" if args.auth else f"Sync {names or 'every source'}"


COMMAND = register(
    CommandSpec(
        "sync",
        "Mirror remote playlists (Spotify...) into the library",
        configure,
        run,
        locks_itself=True,
        title=title,
        kind="task",
    )
)
